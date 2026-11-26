"""Email delivery through SMTP or development-mode logging."""
from __future__ import annotations

import asyncio
import logging
import smtplib
from email.message import EmailMessage

from app import services
from app.config import settings
from app.database import SessionLocal

logger = logging.getLogger("habitar.email")


def send_email(
    to: str,
    subject: str,
    body: str,
    *,
    attachments: list[tuple[str, bytes, str]] | None = None,
) -> bool:
    if settings.ENVIRONMENT == "development":
        logger.info("EMAIL (console backend) -> %s | %s", to, subject, body)
        return True

    if not settings.SMTP_HOST:
        logger.warning("Email not sent because SMTP_HOST is not configured.")
        return False

    msg = EmailMessage()
    msg["From"] = settings.SMTP_FROM
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    for filename, content, content_type in attachments or []:
        maintype, subtype = content_type.split("/", 1)
        msg.add_attachment(
            content,
            maintype=maintype,
            subtype=subtype,
            filename=filename,
        )

    try:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as server:
            server.starttls()
            if settings.SMTP_USER:
                server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            server.send_message(msg)
        return True
    except Exception as exc:  # noqa: BLE001 - email must never crash a request
        logger.warning("Failed to send email to %s: %s", to, exc)
        return False

def enviar_mails_verificacion(contenido:list[dict]) -> None:
    for usuario in contenido:
        acceso = (
            f"ingresá a {settings.PUBLIC_BASE_URL.rstrip('/')}"
            if settings.PUBLIC_BASE_URL
            else "ingresá al sistema"
        )
        cuerpo = (
            f"Hola {usuario['nombre']} {usuario['apellido']},\n{acceso} "
            f"con tu dirección de correo {usuario['email']} y contraseña "
            f"{usuario['password_temporal']}"
        )
        send_email(
            to=usuario["email"],
            subject="HABITAR DIGITAL - Alta de usuario",
            body=cuerpo,
        )


def _reenviar_credenciales(user_id: int) -> None:
    with SessionLocal() as db:
        payload = services.identity.regenerar_credenciales_usuario(db, user_id)
    enviar_mails_verificacion([payload])
    logger.info("Credenciales regeneradas y enviadas para user_id=%s", user_id)


async def reenviar_credenciales_async(user_id: int) -> None:
    """Regenera y reenvía credenciales sin reutilizar sesiones entre hilos."""
    try:
        await asyncio.to_thread(_reenviar_credenciales, user_id)
    except Exception:
        logger.exception("Error al regenerar o reenviar credenciales para user_id=%s", user_id)