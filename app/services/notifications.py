"""Notification service: in-app record plus optional email delivery."""
from __future__ import annotations

import logging
from collections.abc import Callable, Iterable

from sqlalchemy.orm import Session

from app.services.mailing import send_email
from app.models import MotivoEmail, Notification, User
from app.services.mensajes import unread_count as unread_messages_count

logger = logging.getLogger("habitar.notifications")


def canales_habilitados(
    user: User, motivo_correo: MotivoEmail | None
) -> tuple[bool, bool]:
    if motivo_correo == MotivoEmail.RECORDATORIO_ACTIVIDAD:
        return (
            user.recibir_notificaciones_recordatorio_actividad,
            user.recibir_emails_recordatorio_actividad,
        )
    if motivo_correo == MotivoEmail.CONFIRMACION_INSCRIPCION:
        return (
            user.recibir_notificaciones_confirmacion_inscripcion,
            user.recibir_emails_confirmacion_inscripcion,
        )
    if motivo_correo == MotivoEmail.CUPO_LIBERADO:
        return True, user.recibir_emails_cupo_liberado
    return True, True


def notify(
    db: Session,
    user: User,
    mensaje: str,
    *,
    enlace: str | None = None,
    texto_enlace: str | None = None,
    email_subject: str | None = None,
    motivo_correo: MotivoEmail | None = None,
) -> None:
    """Create an in-app notification and optionally email the user."""
    recibir_notificacion, enviar_correo = canales_habilitados(
        user, motivo_correo
    )
    if recibir_notificacion:
        db.add(
            Notification(
                user_id=user.id,
                mensaje=mensaje,
                enlace=enlace,
                texto_enlace=texto_enlace,
            )
        )
    if email_subject and enviar_correo and user.email:
        if motivo_correo is None:
            raise ValueError("motivo_correo es obligatorio al enviar un email.")
        send_email(user.email, email_subject, mensaje, motivo=motivo_correo)


def notify_many_best_effort(
    db: Session,
    notifications: Callable[[], Iterable[tuple[User, str]]],
    *,
    email_subject: str,
    motivo_correo: MotivoEmail,
    context: str,
) -> None:
    try:
        for user, message in notifications():
            notify(
                db,
                user,
                message,
                email_subject=email_subject,
                motivo_correo=motivo_correo,
            )
        db.commit()
    except Exception:
        logger.exception("Could not save or send notifications: %s", context)
        db.rollback()


def list_for_user(db: Session, user_id: int, *, limit: int = 100) -> list[Notification]:
    return (
        db.query(Notification)
        .filter(Notification.user_id == user_id)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(limit)
        .all()
    )


def unread_notifications_count(db: Session, user_id: int) -> int:
    return (
        db.query(Notification.id)
        .filter(
            Notification.user_id == user_id,
            Notification.leido.is_(False),
        )
        .count()
    )


def mark_notifications_read(db: Session, user_id: int) -> int:
    updated = (
        db.query(Notification)
        .filter(
            Notification.user_id == user_id,
            Notification.leido.is_(False),
        )
        .update({Notification.leido: True}, synchronize_session=False)
    )
    db.commit()
    return updated


def unread_count(db: Session, user_id: int) -> int:
    notifications = unread_notifications_count(db, user_id)
    user = db.get(User, user_id)
    return notifications + unread_messages_count(db, user) if user else notifications