from datetime import datetime, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app import services
from app.database import get_db
from app.main import app
from app.models import (
    Asistencia,
    AuditoriaCreditosRequeridos,
    ESTADO_CREDITOS_ACREDITADO,
    ESTADO_CREDITOS_NO_ACREDITADO,
    User,
)
from app.security import hash_password
from app.services.credit_history import update_required_credits


@pytest.fixture
def admin_client(db_session, user_factory):
    admin = user_factory(rol="coordinacion", email="admin@example.com")
    admin.pw_hash = hash_password("admin-password")
    db_session.commit()

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app, follow_redirects=False)
    login = client.post(
        "/login",
        data={"email": admin.email, "password": "admin-password"},
    )
    assert login.status_code == 303
    yield client, db_session
    client.close()
    app.dependency_overrides.pop(get_db, None)


def test_admin_can_update_student_required_credits_in_half_steps(
    admin_client, user_factory
):
    client, db_session = admin_client
    student = user_factory(email="student@example.com")

    response = client.patch(
        f"/admin/usuarios/{student.id}/creditos-requeridos",
        json={
            "creditos_requeridos": 12.5,
            "motivo": "  Actualización por plan curricular  ",
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "id": student.id,
        "email": "student@example.com",
        "nombre": student.nombre,
        "apellido": student.apellido,
        "carrera_id": None,
        "creditos_requeridos": 12.5,
    }
    assert db_session.get(User, student.id).estudiante.creditos_requeridos == 12.5
    audit = db_session.query(AuditoriaCreditosRequeridos).one()
    assert audit.actor_user_id == db_session.query(User).filter_by(
        rol="coordinacion"
    ).one().id
    assert audit.estudiante_id == student.id
    assert audit.creditos_anteriores == Decimal("10")
    assert audit.creditos_nuevos == Decimal("12.5")
    assert audit.motivo == "Actualización por plan curricular"

    response = client.put(
        f"/admin/usuarios/{student.id}/creditos-requeridos",
        json={
            "creditos_requeridos": 8,
            "motivo": "Rectificación administrativa",
        },
    )

    assert response.status_code == 200
    assert response.json()["creditos_requeridos"] == 8
    assert db_session.query(AuditoriaCreditosRequeridos).count() == 2

    unchanged = client.patch(
        f"/admin/usuarios/{student.id}/creditos-requeridos",
        json={"creditos_requeridos": 8, "motivo": "Valor sin cambios"},
    )
    assert unchanged.status_code == 200
    assert db_session.query(AuditoriaCreditosRequeridos).count() == 2


@pytest.mark.parametrize("value", [0, -0.5, 10.25, "not-a-number"])
def test_admin_rejects_invalid_required_credits(admin_client, user_factory, value):
    client, _ = admin_client
    student = user_factory()

    response = client.patch(
        f"/admin/usuarios/{student.id}/creditos-requeridos",
        json={
            "creditos_requeridos": value,
            "motivo": "Ajuste de prueba",
        },
    )

    assert response.status_code == 422
    assert student.estudiante.creditos_requeridos == 10


def test_admin_cannot_edit_non_student_or_missing_user(admin_client, user_factory):
    client, _ = admin_client
    coordinator = user_factory(rol="coordinacion")

    for user_id in (coordinator.id, 99999):
        response = client.patch(
            f"/admin/usuarios/{user_id}/creditos-requeridos",
            json={
                "creditos_requeridos": 12.5,
                "motivo": "Ajuste administrativo",
            },
        )
        assert response.status_code == 404


def test_non_admin_cannot_update_student_credits(
    admin_client, user_factory, carrera_factory
):
    admin_session, db_session = admin_client
    student = user_factory()
    student.carrera_id = carrera_factory().id
    student.debe_cambiar_pw = False
    student.pw_hash = hash_password("student-password")
    db_session.commit()

    admin_session.post("/logout")
    login = admin_session.post(
        "/login",
        data={"email": student.email, "password": "student-password"},
    )
    assert login.status_code == 303

    response = admin_session.patch(
        f"/admin/usuarios/{student.id}/creditos-requeridos",
        json={
            "creditos_requeridos": 12.5,
            "motivo": "Ajuste administrativo",
        },
    )

    assert response.status_code == 403
    assert student.estudiante.creditos_requeridos == 10
    assert db_session.query(AuditoriaCreditosRequeridos).count() == 0


@pytest.mark.parametrize("reason", ["", "    ", "cort"])
def test_admin_rejects_missing_or_short_credit_adjustment_reason(
    admin_client, user_factory, reason
):
    client, db_session = admin_client
    student = user_factory()

    response = client.patch(
        f"/admin/usuarios/{student.id}/creditos-requeridos",
        json={"creditos_requeridos": 12.5, "motivo": reason},
    )

    assert response.status_code == 422
    assert student.estudiante.creditos_requeridos == 10
    assert db_session.query(AuditoriaCreditosRequeridos).count() == 0


def test_credit_adjustment_rolls_back_when_commit_fails(
    admin_client, user_factory, monkeypatch
):
    _, db_session = admin_client
    admin = db_session.query(User).filter_by(rol="coordinacion").one()
    student = user_factory()
    original_commit = db_session.commit

    def fail_commit():
        db_session.flush()
        raise RuntimeError("commit failed")

    monkeypatch.setattr(db_session, "commit", fail_commit)

    with pytest.raises(RuntimeError, match="commit failed"):
        update_required_credits(
            db_session,
            student.id,
            admin.id,
            12.5,
            "Ajuste de prueba",
        )

    monkeypatch.setattr(db_session, "commit", original_commit)
    db_session.refresh(student.estudiante)
    assert student.estudiante.creditos_requeridos == 10
    assert db_session.query(AuditoriaCreditosRequeridos).count() == 0


def test_users_panel_search_and_profile_edit(
    admin_client, user_factory, carrera_factory
):
    client, db_session = admin_client
    student = user_factory(email="student@example.com")
    carrera = carrera_factory()

    response = client.get("/admin/usuarios", params={"q": "student@example.com"})
    assert response.status_code == 200
    assert student.email in response.text
    assert "Agregar usuarios" in response.text
    assert "Guardar créditos" in response.text
    assert "Ver historial de créditos" in response.text
    assert "data-credit-dialog" in response.text
    assert "data-credit-status" in response.text

    response = client.post(
        f"/admin/usuarios/{student.id}/actualizar",
        data={
            "nombre": "Nuevo nombre",
            "apellido": "Nuevo apellido",
            "carrera_id": str(carrera.id),
            "q": "student@example.com",
        },
    )

    assert response.status_code == 303
    assert student.nombre == "Nuevo nombre"
    assert student.apellido == "Nuevo apellido"
    assert student.carrera_id == carrera.id
    assert "q=student%40example.com" in response.headers["location"]
    db_session.refresh(student)
    assert student.estudiante.carrera_id == carrera.id


def test_admin_credential_resend_redirects_to_users_panel(
    admin_client, user_factory, monkeypatch
):
    client, _db_session = admin_client
    student = user_factory(email="student@example.com")
    queued_users = []

    async def record_resend(user_id):
        queued_users.append(user_id)

    monkeypatch.setattr(
        services.mailing,
        "reenviar_credenciales_async",
        record_resend,
    )

    response = client.post(
        f"/admin/usuarios/{student.id}/reenviar_credenciales"
    )

    assert response.status_code == 303
    assert response.headers["location"] == "/admin/usuarios"
    assert queued_users == [student.id]
    assert f"Se regeneró y puso en cola el reenvío de credenciales para {student.email}." in (
        client.get(response.headers["location"]).text
    )


def test_admin_credential_resend_missing_user_redirects_to_users_panel(
    admin_client,
):
    client, _db_session = admin_client

    response = client.post("/admin/usuarios/99999/reenviar_credenciales")

    assert response.status_code == 303
    assert response.headers["location"] == "/admin/usuarios"
    assert "No se encontró el usuario seleccionado." in (
        client.get(response.headers["location"]).text
    )


def test_credit_history_combines_adjustments_and_attendance_in_date_order(
    admin_client, user_factory, actividad_factory
):
    client, db_session = admin_client
    admin = db_session.query(User).filter_by(rol="coordinacion").one()
    student = user_factory(email="history-student@example.com")
    activity = actividad_factory(titulo="Actividad con créditos", creditos=3)
    student.estudiante.creditos_requeridos = Decimal("12")
    student.estudiante.creditos_penalizacion = Decimal("0.5")
    student.estudiante.creditos_acreditados = Decimal("3")
    db_session.add(
        Asistencia(
            actividad_id=activity.id,
            user_id=student.id,
            validated_by=admin.id,
            validated_at=datetime(2026, 1, 10, 12, tzinfo=timezone.utc),
            estado_creditos=ESTADO_CREDITOS_ACREDITADO,
        )
    )
    db_session.add(
        AuditoriaCreditosRequeridos(
            actor_user_id=admin.id,
            estudiante_id=student.id,
            timestamp=datetime(2026, 1, 20, 12, tzinfo=timezone.utc),
            creditos_anteriores=Decimal("10"),
            creditos_nuevos=Decimal("12"),
            motivo="Adecuación curricular",
        )
    )
    uncredited_activity = actividad_factory(
        titulo="Actividad sin créditos", creditos=2
    )
    db_session.add(
        Asistencia(
            actividad_id=uncredited_activity.id,
            user_id=student.id,
            validated_by=admin.id,
            validated_at=datetime(2026, 1, 5, 12, tzinfo=timezone.utc),
            estado_creditos=ESTADO_CREDITOS_NO_ACREDITADO,
        )
    )
    db_session.commit()

    response = client.get(
        f"/admin/usuarios/{student.id}/creditos/historial",
        params={"tipo": "all", "limite": 10},
    )

    assert response.status_code == 200
    assert response.text.index("Adecuación curricular") < response.text.index(
        "Actividad con créditos"
    )
    assert "Créditos requeridos" in response.text
    assert "12" in response.text
    assert "0.5" in response.text
    assert "12.5" in response.text
    assert "9.5" in response.text
    assert "24%" in response.text
    assert "Créditos acreditados" in response.text
    assert "Actividad sin créditos" in response.text
    assert "Sin créditos acreditados" in response.text

    adjustments = client.get(
        f"/admin/usuarios/{student.id}/creditos/historial",
        params={"tipo": "adjustments"},
    )
    assert "Adecuación curricular" in adjustments.text
    assert "Actividad con créditos" not in adjustments.text

    activities = client.get(
        f"/admin/usuarios/{student.id}/creditos/historial",
        params={"tipo": "activities"},
    )
    assert "Actividad con créditos" in activities.text
    assert "Actividad sin créditos" in activities.text
    assert "Adecuación curricular" not in activities.text

    limited = client.get(
        f"/admin/usuarios/{student.id}/creditos/historial",
        params={"limite": 1},
    )
    assert "Adecuación curricular" in limited.text
    assert "Actividad con créditos" not in limited.text

    assert client.get(
        f"/admin/usuarios/{student.id}/creditos/historial",
        params={"tipo": "invalid"},
    ).status_code == 422
    assert client.get(
        f"/admin/usuarios/{student.id}/creditos/historial",
        params={"limite": 0},
    ).status_code == 422
    assert client.get("/admin/usuarios/99999/creditos/historial").status_code == 404