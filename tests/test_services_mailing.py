from email.message import EmailMessage
import asyncio
from datetime import datetime, timedelta, timezone
from threading import get_ident
from unittest.mock import MagicMock, call, patch

import pytest
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    CatalogoMotivoEmail,
    MotivoEmail,
    RegistroEmail,
    RemitenteEmail,
)
from app.services import mailing


@pytest.fixture(autouse=True)
def usar_base_de_prueba(db_session, monkeypatch):
    enlace = db_session.get_bind()
    monkeypatch.setattr(
        mailing,
        "SessionLocal",
        lambda: Session(enlace, expire_on_commit=False),
    )
    monkeypatch.setattr(settings, "SMTP_FROM", "no-reply@example.com")


def test_send_email_logs_to_console_when_smtp_is_not_configured(caplog, monkeypatch):
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    caplog.set_level("INFO", logger="habitar.email")

    enviado = mailing.send_email(
        "alumno@example.com",
        "Alta de usuario",
        "Hola Alumno",
        motivo=MotivoEmail.ALTA_INICIAL,
    )

    assert enviado is True
    assert "CORREO (consola) -> alumno@example.com" in caplog.text
    assert "Alta de usuario" in caplog.text
    assert "Hola Alumno" in caplog.text


def test_send_email_does_not_log_content_outside_development(caplog, monkeypatch):
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    caplog.set_level("INFO", logger="habitar.email")

    mailing.send_email(
        "alumno@example.com",
        "Reset",
        "secret code 123456",
        motivo=MotivoEmail.RESTABLECIMIENTO_CONTRASENA,
    )

    assert "No se envió el correo: falta configurar SMTP_HOST." in caplog.text
    assert "123456" not in caplog.text
    assert "alumno@example.com" not in caplog.text


@pytest.mark.parametrize("smtp_user", ["", "smtp-user"])
def test_send_email_sends_message_over_tls(smtp_user, monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.example.com")
    monkeypatch.setattr(settings, "SMTP_PORT", 2525)
    monkeypatch.setattr(settings, "SMTP_FROM", "Habitar <no-reply@example.com>")
    monkeypatch.setattr(settings, "SMTP_USER", smtp_user)
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "smtp-password")
    smtp_server = MagicMock()
    smtp_server.__enter__.return_value = smtp_server

    with patch.object(mailing.smtplib, "SMTP", return_value=smtp_server) as smtp:
        sent = mailing.send_email(
            "alumno@example.com",
            "Alta de usuario",
            "Hola Alumno",
            motivo=MotivoEmail.ALTA_INICIAL,
            attachments=[("asistencia.png", b"qr-image", "image/png")],
        )

    assert sent is True
    smtp.assert_called_once_with("smtp.example.com", 2525, timeout=15)
    smtp_server.starttls.assert_called_once_with()
    if smtp_user:
        smtp_server.login.assert_called_once_with(smtp_user, "smtp-password")
    else:
        smtp_server.login.assert_not_called()

    sent_message = smtp_server.send_message.call_args.args[0]
    assert isinstance(sent_message, EmailMessage)
    assert sent_message["From"] == "Habitar <no-reply@example.com>"
    assert sent_message["To"] == "alumno@example.com"
    assert sent_message["Subject"] == "Alta de usuario"
    assert sent_message.get_body().get_content().strip() == "Hola Alumno"
    parts = list(sent_message.iter_attachments())
    assert len(parts) == 1
    assert parts[0].get_filename() == "asistencia.png"
    assert parts[0].get_content_type() == "image/png"


def test_send_email_includes_html_alternative(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.example.com")
    smtp_server = MagicMock()
    smtp_server.__enter__.return_value = smtp_server

    with patch.object(mailing.smtplib, "SMTP", return_value=smtp_server):
        sent = mailing.send_email(
            "coordinacion@example.com",
            "Resumen",
            "Ver detalles: https://example.com/actividad",
            motivo=MotivoEmail.RESUMEN_CONSULTAS,
            html_body=(
                '<a href="https://example.com/actividad">'
                "ver detalles de la actividad</a>"
            ),
        )

    assert sent is True
    mensaje = smtp_server.send_message.call_args.args[0]
    assert (
        mensaje.get_body(preferencelist=("html",)).get_content().strip()
        == '<a href="https://example.com/actividad">ver detalles de la actividad</a>'
    )


def test_send_email_logs_smtp_failure_without_raising(caplog, monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.example.com")

    with patch.object(mailing.smtplib, "SMTP", side_effect=OSError("connection refused")):
        mailing.send_email(
            "alumno@example.com",
            "Alta",
            "Hola",
            motivo=MotivoEmail.ALTA_INICIAL,
        )

    assert "Falló el envío de correo a alumno@example.com" in caplog.text
    assert "connection refused" in caplog.text


def test_envio_fallido_no_consume_cupo_horario(monkeypatch, db_session):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.example.com")
    monkeypatch.setattr(settings, "SMTP_MAX_POR_HORA", 1)
    servidor = MagicMock()
    servidor.__enter__.return_value = servidor

    with patch.object(
        mailing.smtplib,
        "SMTP",
        side_effect=[OSError("connection refused"), servidor],
    ):
        assert not mailing.send_email(
            "alumno@example.com",
            "Primer correo",
            "Mensaje",
            motivo=MotivoEmail.ALTA_INICIAL,
        )
        assert mailing.send_email(
            "alumno@example.com",
            "Segundo correo",
            "Mensaje",
            motivo=MotivoEmail.ALTA_INICIAL,
        )

    assert {
        registro.estado for registro in db_session.query(RegistroEmail).all()
    } == {"fallido", "enviado"}


def test_enviar_mails_verificacion_sends_one_email_per_account(monkeypatch):
    send_email = MagicMock()
    monkeypatch.setattr(mailing, "send_email", send_email)
    monkeypatch.setattr(settings, "PUBLIC_BASE_URL", "habitardigital.com")
    contenido = [
        {
            "email": "ana@example.com",
            "nombre": "Ana",
            "apellido": "Pérez",
            "password_temporal": "123456",
        },
        {
            "email": "juan@example.com",
            "nombre": "Juan",
            "apellido": "Gómez",
            "password_temporal": "654321",
        },
    ]

    cantidad_fallidos = mailing.enviar_mails_verificacion(
        contenido, motivo=MotivoEmail.ALTA_INICIAL
    )

    assert send_email.call_args_list == [
        call(
            to="ana@example.com",
            subject="HABITAR DIGITAL - Alta de usuario",
            body=(
                "Hola Ana Pérez,\ningresá a habitardigital.com con tu dirección "
                "de correo ana@example.com y contraseña 123456"
            ),
            motivo=MotivoEmail.ALTA_INICIAL,
        ),
        call(
            to="juan@example.com",
            subject="HABITAR DIGITAL - Alta de usuario",
            body=(
                "Hola Juan Gómez,\ningresá a habitardigital.com con tu dirección "
                "de correo juan@example.com y contraseña 654321"
            ),
            motivo=MotivoEmail.ALTA_INICIAL,
        ),
    ]
    assert cantidad_fallidos == 0


def test_send_email_aplica_limite_horario_y_asocia_destinatario(
    db_session, user_factory, monkeypatch, caplog
):
    user = user_factory(email="ana@example.com")
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "SMTP_MAX_POR_HORA", 1)
    caplog.set_level("WARNING", logger="habitar.email")

    assert mailing.send_email(
        user.email,
        "Primer correo",
        "Mensaje",
        motivo=MotivoEmail.RECORDATORIO_ACTIVIDAD,
    )
    assert not mailing.send_email(
        user.email,
        "Segundo correo",
        "Mensaje",
        motivo=MotivoEmail.RECORDATORIO_ACTIVIDAD,
    )

    registro = db_session.query(RegistroEmail).one()
    assert registro.estado == "enviado"
    assert registro.destinatario_user_id == user.id
    assert registro.destinatario_email == user.email
    assert "Límite horario" in caplog.text


def test_send_email_aplica_limite_diario_movil(db_session, monkeypatch, caplog):
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "SMTP_MAX_POR_HORA", 10)
    monkeypatch.setattr(settings, "SMTP_MAX_DIARIO", 1)
    remitente = RemitenteEmail(direccion="no-reply@example.com")
    motivo = (
        db_session.query(CatalogoMotivoEmail)
        .filter_by(codigo=MotivoEmail.RECORDATORIO_ACTIVIDAD.value)
        .one()
    )
    db_session.add(remitente)
    db_session.flush()
    db_session.add(
        RegistroEmail(
            remitente_id=remitente.id,
            destinatario_email="ana@example.com",
            motivo_id=motivo.id,
            fecha=datetime.now(timezone.utc) - timedelta(hours=2),
            estado="enviado",
        )
    )
    db_session.commit()
    caplog.set_level("WARNING", logger="habitar.email")

    assert not mailing.send_email(
        "juan@example.com",
        "Recordatorio",
        "Mensaje",
        motivo=MotivoEmail.RECORDATORIO_ACTIVIDAD,
    )

    assert db_session.query(RegistroEmail).count() == 1
    assert "Límite diario" in caplog.text


def test_credential_background_task_uses_session_in_worker_thread(monkeypatch):
    main_thread_id = get_ident()
    worker_thread_ids = []
    session = MagicMock()
    session.__enter__.return_value = session

    def create_session():
        worker_thread_ids.append(get_ident())
        return session

    def regenerate_credentials(db, user_id):
        assert db is session
        assert user_id == 42
        worker_thread_ids.append(get_ident())
        return {
            "email": "alumno@example.com",
            "nombre": "Ana",
            "apellido": "Pérez",
            "password_temporal": "123456",
        }

    sent_payloads = []

    def send_credentials(payload, *, motivo):
        sent_payloads.append(payload)
        worker_thread_ids.append(get_ident())

    monkeypatch.setattr(mailing, "SessionLocal", create_session)
    monkeypatch.setattr(
        mailing.services.identity,
        "regenerar_credenciales_usuario",
        regenerate_credentials,
    )
    monkeypatch.setattr(mailing, "enviar_mails_verificacion", send_credentials)

    asyncio.run(mailing.reenviar_credenciales_async(42))

    assert worker_thread_ids
    assert len(set(worker_thread_ids)) == 1
    assert worker_thread_ids[0] != main_thread_id
    session.__exit__.assert_called_once()
    assert sent_payloads == [
        [
            {
                "email": "alumno@example.com",
                "nombre": "Ana",
                "apellido": "Pérez",
                "password_temporal": "123456",
            }
        ]
    ]
