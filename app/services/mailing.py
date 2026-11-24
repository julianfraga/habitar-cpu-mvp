"""Email backend: real SMTP when configured, otherwise log to stdout (MVP-safe)."""
from __future__ import annotations

import asyncio
import logging
import smtplib
from email.message import EmailMessage

from fastapi import Depends
from sqlalchemy.orm import Session

from app import services
from app.config import settings
from app.database import SessionLocal, get_db

logger = logging.getLogger("habitar.email")


def send_email(
    to: str,
    subject: str,
    body: str,
    *,
    attachments: list[tuple[str, bytes, str]] | None = None,
) -> bool:
    print(settings.ENVIRONMENT)
    if settings.ENVIRONMENT == "development":
        print(
            f"[DEV EMAIL]\nTo: {to}\nSubject: {subject}\n"
            f"Attachments: {len(attachments or [])}\n---\n{body}\n---",
            flush=True,
        )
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
        cuerpo = f"Hola {usuario['nombre']} {usuario['apellido']},\ningresá a {settings.DOMINIO} con tu dirección de correo {usuario['email']} y contraseña {usuario['password_temporal']}"
        send_email(
            to = usuario['email'],
            subject = 'HABITAR DIGITAL - Alta de usuario',
            body = cuerpo
        )
        
async def reenviar_credenciales_async(user_id: int) -> None:
    """Regenera la contraseña de un usuario y reenvía sus credenciales de forma asíncrona."""
    db = SessionLocal()
    try:
        payload = await asyncio.to_thread(
            services.identity.regenerar_credenciales_usuario,
            db,
            user_id,
        )
        await asyncio.to_thread(
            enviar_mails_verificacion,
            [payload],
        )
        logger.info("Credenciales regeneradas y enviadas para user_id=%s", user_id)
    except Exception:
        logger.exception("Error al regenerar o reenviar credenciales para user_id=%s", user_id)
        db.rollback()
    finally:
        db.close()