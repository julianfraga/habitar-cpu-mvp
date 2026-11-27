"""Envío de correos por Gmail API o registro en consola durante el desarrollo."""
from __future__ import annotations

import asyncio
import base64
import logging
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import parseaddr

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import services
from app.config import settings
from app.database import SessionLocal
from app.models import (
    Persona,
    CatalogoMotivoEmail,
    MotivoEmail,
    RegistroEmail,
    RemitenteEmail,
    User,
)

logger = logging.getLogger("habitar.email")


def _get_gmail_service():
    creds = Credentials(
        token=None,
        refresh_token=settings.GMAIL_REFRESH_TOKEN,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=settings.GMAIL_CLIENT_ID,
        client_secret=settings.GMAIL_CLIENT_SECRET,
        scopes=["https://www.googleapis.com/auth/gmail.send"],
    )
    creds.refresh(Request())
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def send_email(
    to: str,
    subject: str,
    body: str,
    *,
    motivo: MotivoEmail,
    attachments: list[tuple[str, bytes, str]] | None = None,
    html_body: str | None = None,
) -> bool:
    es_consola = settings.ENVIRONMENT == "development"
    if not es_consola and not all(
        (
            settings.GMAIL_CLIENT_ID,
            settings.GMAIL_CLIENT_SECRET,
            settings.GMAIL_REFRESH_TOKEN,
            settings.GMAIL_SENDER,
        )
    ):
        logger.warning(
            "No se envió el correo: falta configurar las credenciales de Gmail API."
        )
        return False

    remitente_direccion = (
        parseaddr(settings.GMAIL_SENDER.strip())[1].lower()
        or settings.GMAIL_SENDER.strip().lower()
        or "(consola-desarrollo)"
    )
    db = SessionLocal()
    try:
        remitente = _obtener_remitente_bloqueado(db, remitente_direccion)
        motivo_registrado = (
            db.query(CatalogoMotivoEmail)
            .filter(CatalogoMotivoEmail.codigo == motivo.value)
            .one_or_none()
        )
        if motivo_registrado is None:
            raise RuntimeError(f"Motivo de correo no registrado: {motivo.value}")

        fecha_actual = datetime.now(timezone.utc)
        filtros_contador = (
            RegistroEmail.remitente_id == remitente.id,
            RegistroEmail.estado.in_(("pendiente", "enviado")),
        )
        cantidad_ultima_hora = (
            db.query(func.count(RegistroEmail.id))
            .filter(
                *filtros_contador,
                RegistroEmail.fecha >= fecha_actual - timedelta(hours=1),
            )
            .scalar()
        )
        cantidad_ultimo_dia = (
            db.query(func.count(RegistroEmail.id))
            .filter(
                *filtros_contador,
                RegistroEmail.fecha >= fecha_actual - timedelta(days=1),
            )
            .scalar()
        )

        if cantidad_ultima_hora >= settings.SMTP_MAX_POR_HORA:
            logger.warning(
                "Límite horario de correos alcanzado para %s (máximo %s).",
                remitente_direccion,
                settings.SMTP_MAX_POR_HORA,
            )
            db.rollback()
            db.close()
            return False
        if cantidad_ultimo_dia >= settings.SMTP_MAX_DIARIO:
            logger.warning(
                "Límite diario de correos alcanzado para %s (máximo %s).",
                remitente_direccion,
                settings.SMTP_MAX_DIARIO,
            )
            db.rollback()
            db.close()
            return False

        destinatario_user_id = (
            db.query(User.id)
            .join(Persona, User.persona_id == Persona.id)
            .filter(func.lower(Persona.email) == to.strip().lower())
            .scalar()
        )
        registro = RegistroEmail(
            remitente_id=remitente.id,
            destinatario_email=to,
            destinatario_user_id=destinatario_user_id,
            motivo_id=motivo_registrado.id,
            fecha=fecha_actual,
            estado="pendiente",
        )
        db.add(registro)
        db.commit()
        registro_id = registro.id
    except Exception:
        db.rollback()
        db.close()
        logger.exception("No se pudo reservar el correo; no se envió.")
        return False

    if es_consola:
        logger.info("CORREO (consola) -> %s | %s | %s", to, subject, body)
    else:
        try:
            msg = EmailMessage()
            msg["From"] = settings.GMAIL_SENDER
            msg["To"] = to
            msg["Subject"] = subject
            msg.set_content(body)
            if html_body:
                msg.add_alternative(html_body, subtype="html")
            for filename, content, content_type in attachments or []:
                maintype, subtype = content_type.split("/", 1)
                msg.add_attachment(
                    content,
                    maintype=maintype,
                    subtype=subtype,
                    filename=filename,
                )

            raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")
            service = _get_gmail_service()
            service.users().messages().send(
                userId="me",
                body={"raw": raw},
            ).execute()
        except Exception as exc:  # noqa: BLE001 - email must never crash a request
            logger.warning("Falló el envío de correo a %s: %s", to, exc)
            _actualizar_estado_correo(db, registro_id, "fallido")
            return False

    if not _actualizar_estado_correo(db, registro_id, "enviado"):
        logger.error(
            "Correo aceptado por el servidor, pero no se pudo registrar su estado: %s.",
            to,
        )
    return True


def _obtener_remitente_bloqueado(
    db: Session, direccion: str
) -> RemitenteEmail:
    remitente = (
        db.query(RemitenteEmail)
        .filter(RemitenteEmail.direccion == direccion)
        .with_for_update()
        .one_or_none()
    )
    if remitente is not None:
        return remitente

    remitente = RemitenteEmail(direccion=direccion)
    db.add(remitente)
    try:
        db.flush()
        return remitente
    except IntegrityError:
        db.rollback()
        return (
            db.query(RemitenteEmail)
            .filter(RemitenteEmail.direccion == direccion)
            .with_for_update()
            .one()
        )


def _actualizar_estado_correo(
    db: Session, registro_id: int, estado: str
) -> bool:
    try:
        registro = db.get(RegistroEmail, registro_id)
        if registro is None:
            raise RuntimeError(f"No existe el registro de correo {registro_id}.")
        registro.estado = estado
        if estado == "enviado":
            registro.fecha = datetime.now(timezone.utc)
        db.commit()
        return True
    except Exception:
        db.rollback()
        logger.exception(
            "No se pudo registrar el correo %s con estado %s.",
            registro_id,
            estado,
        )
        return False
    finally:
        db.close()


def enviar_mails_verificacion(
    contenido: list[dict], *, motivo: MotivoEmail
) -> int:
    cantidad_fallidos = 0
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
        enviado = send_email(
            to=usuario["email"],
            subject="HABITAR DIGITAL - Alta de usuario",
            body=cuerpo,
            motivo=motivo,
        )
        if not enviado:
            cantidad_fallidos += 1
    return cantidad_fallidos


def _reenviar_credenciales(user_id: int) -> None:
    with SessionLocal() as db:
        payload = services.identity.regenerar_credenciales_usuario(db, user_id)
    cantidad_fallidos = enviar_mails_verificacion(
        [payload], motivo=MotivoEmail.REENVIO_CREDENCIALES
    )
    if cantidad_fallidos:
        logger.warning(
            "No se pudieron reenviar las credenciales de user_id=%s.",
            user_id,
        )
    else:
        logger.info("Credenciales reenviadas para user_id=%s.", user_id)


async def reenviar_credenciales_async(user_id: int) -> None:
    """Regenera y reenvía credenciales sin reutilizar sesiones entre hilos."""
    try:
        await asyncio.to_thread(_reenviar_credenciales, user_id)
    except Exception:
        logger.exception(
            "Error al regenerar o reenviar credenciales para user_id=%s",
            user_id,
        )