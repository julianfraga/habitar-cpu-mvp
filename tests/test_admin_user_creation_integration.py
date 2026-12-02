from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from app import services
from app.database import get_db
from app.main import app
from app.models import Persona, ROL_ESTUDIANTE, User
from app.security import hash_password, verify_password


@pytest.fixture
def admin_client(db_session, user_factory):
    admin = user_factory(
        rol="coordinacion",
        email="coordinacion@unsam.edu.ar",
    )
    admin.pw_hash = hash_password("admin-password")
    admin.debe_cambiar_pw = False
    db_session.commit()

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(
        app,
        base_url="https://testserver",
        follow_redirects=False,
    )
    login_response = client.post(
        "/login",
        data={"email": admin.email, "password": "admin-password"},
    )
    assert login_response.status_code == 303
    yield client, db_session
    client.close()
    app.dependency_overrides.pop(get_db, None)


def test_user_import_creates_account_and_sends_its_temporary_password(
    admin_client, monkeypatch
):
    client, db_session = admin_client
    sent_emails = []

    def registrar_correo(to, subject, body, *, motivo):
        sent_emails.append((to, subject, body, motivo))
        return True

    monkeypatch.setattr(
        services.mailing,
        "send_email",
        registrar_correo,
    )

    response = client.post(
        "/admin/usuarios/import",
        files={
            "archivo": (
                "usuarios.csv",
                "email,nombre,apellido\nana@example.com,Ana,Pérez\n",
                "text/csv",
            )
        },
    )

    assert response.status_code == 303
    assert urlsplit(response.headers["location"]).path == "/admin/usuarios"
    query = parse_qs(urlsplit(response.headers["location"]).query)
    assert "msg" not in query and "err" not in query
    result_page = client.get(response.headers["location"])
    assert "Creados 1 usuarios nuevos." in result_page.text

    student = (
        db_session.query(User)
        .join(User.persona)
        .filter(Persona.email == "ana@example.com")
        .one()
    )
    assert student.rol == ROL_ESTUDIANTE
    assert student.nombre == "Ana"
    assert student.apellido == "Pérez"
    assert len(sent_emails) == 1

    to, subject, body, motivo = sent_emails[0]
    assert to == student.email
    assert subject == "HABITAR DIGITAL - Alta de usuario"
    assert "Hola Ana Pérez" in body
    assert motivo == services.mailing.MotivoEmail.ALTA_INICIAL
    assert "ana@example.com" in body
    temporary_password = body.rsplit("contraseña ", maxsplit=1)[1]
    assert len(temporary_password) == 6
    assert temporary_password.isdigit()
    assert verify_password(temporary_password, student.pw_hash)


def test_admin_can_create_user_manually_and_send_temporary_credentials(
    admin_client, monkeypatch
):
    client, db_session = admin_client
    sent_emails = []

    def registrar_correo(to, subject, body, *, motivo):
        sent_emails.append((to, subject, body, motivo))
        return True

    monkeypatch.setattr(services.mailing, "send_email", registrar_correo)

    response = client.post(
        "/admin/usuarios/crear",
        data={
            "nombre": "  Ana ",
            "apellido": "Pérez  ",
            "email": " ANA@example.com ",
        },
    )

    assert response.status_code == 303
    assert response.headers["location"] == "/admin/usuarios"
    assert "Usuario ana@example.com creado." in client.get(
        response.headers["location"]
    ).text

    student = (
        db_session.query(User)
        .join(User.persona)
        .filter(Persona.email == "ana@example.com")
        .one()
    )
    assert student.rol == ROL_ESTUDIANTE
    assert student.nombre == "Ana"
    assert student.apellido == "Pérez"
    assert len(sent_emails) == 1

    to, subject, body, motivo = sent_emails[0]
    assert to == student.email
    assert subject == "HABITAR DIGITAL - Alta de usuario"
    assert motivo == services.mailing.MotivoEmail.ALTA_INICIAL
    temporary_password = body.rsplit("contraseña ", maxsplit=1)[1]
    assert verify_password(temporary_password, student.pw_hash)


def test_manual_user_creation_rejects_normalized_duplicate_email(admin_client):
    client, db_session = admin_client
    existing = User(
        persona=Persona(
            email="ana@example.com",
            nombre="Ana",
            apellido="Pérez",
        ),
        pw_hash=hash_password("temporary"),
        rol=ROL_ESTUDIANTE,
    )
    db_session.add(existing)
    db_session.commit()

    response = client.post(
        "/admin/usuarios/crear",
        data={
            "nombre": "Ana",
            "apellido": "Pérez",
            "email": " ANA@example.com ",
        },
    )

    assert response.status_code == 400
    assert "El email ya está registrado." in response.text
    assert 'value=" ANA@example.com "' in response.text
    assert (
        db_session.query(User)
        .join(User.persona)
        .filter(Persona.email == "ana@example.com")
        .count()
        == 1
    )


def test_user_import_with_invalid_columns_does_not_create_accounts_or_send_email(
    admin_client, monkeypatch
):
    client, db_session = admin_client
    monkeypatch.setattr(
        services.mailing, "send_email", lambda *_args, **_kwargs: pytest.fail(
            "No debería enviarse correo si falla la validación del archivo."
        )
    )

    response = client.post(
        "/admin/usuarios/import",
        files={
            "archivo": (
                "usuarios.csv",
                "email,nombre\nana@example.com,Ana\n",
                "text/csv",
            )
        },
    )

    assert response.status_code == 400
    assert (
        db_session.query(User)
        .join(User.persona)
        .filter(Persona.email == "ana@example.com")
        .count()
        == 0
    )
