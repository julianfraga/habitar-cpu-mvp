"""APScheduler job: email a reminder 24h before each actividad (E-04, US-14)."""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy.orm import joinedload

from app.config import settings
from app.database import SessionLocal
from app.services.mailing import send_email
from app.models import (
    Actividad,
    ESTADO_PUBLICADA,
    Inscripcion,
    INSCRIPCION_ALTA,
    Mensaje,
    MotivoEmail,
    Notification,
    Persona,
    ROL_COORDINACION,
    ROL_ESTUDIANTE,
    User,
)
from app.services.asistencia import procesar_mails_actividades_cerradas
from app.services.parsing import ARGENTINA_TIMEZONE, to_local_datetime

logger = logging.getLogger("habitar.scheduler")
scheduler = BackgroundScheduler(timezone="UTC")


def send_reminders() -> None:
    db = SessionLocal()
    try:
        now = datetime.now(timezone.utc)
        # Remind for any upcoming actividad within the next ~24h that has not been
        # reminded yet. Using `now` as the lower bound (instead of now+23h) makes the
        # job self-healing: if the free-tier instance hibernated through the exact 24h
        # mark, the reminder is still sent on the next run instead of being lost.
        window_end = now + timedelta(hours=24)
        actividades = (
            db.query(Actividad)
            .filter(
                Actividad.estado == ESTADO_PUBLICADA,
                Actividad.fecha_inicio >= now,
                Actividad.fecha_inicio <= window_end,
            )
            .all()
        )
        sent = 0
        for actividad in actividades:
            inscripciones = (
                db.query(Inscripcion)
                .filter(
                    Inscripcion.actividad_id == actividad.id,
                    Inscripcion.estado == INSCRIPCION_ALTA,
                    Inscripcion.reminded.is_(False),
                )
                .all()
            )
            for enr in inscripciones:
                msg = (
                    f"Recordatorio: '{actividad.titulo}' comienza el "
                    f"{actividad.fecha_inicio.strftime('%d/%m/%Y %H:%M')} en {actividad.lugar or 'el campus'}."
                )
                # Persist the reminded flag + notification BEFORE the email side
                # effect, and commit per-enrollment, so a later DB failure can never
                # un-send an already-delivered reminder (no double-send).
                enr.reminded = True
                db.add(Notification(user_id=enr.user_id, mensaje=msg))
                db.commit()
                if enr.user and enr.user.email:
                    send_email(
                        enr.user.email,
                        "Recordatorio de actividad",
                        msg,
                        motivo=MotivoEmail.RECORDATORIO_ACTIVIDAD,
                    )
                sent += 1
        if sent:
            logger.info("Sent %d actividad reminders", sent)
    except Exception:  # noqa: BLE001
        logger.exception("Reminder job failed.")
        db.rollback()
    finally:
        db.close()


def send_attendance_window_details() -> None:
    db = SessionLocal()
    try:
        sent = procesar_mails_actividades_cerradas(db)
        if sent:
            logger.info("Sent %d attendance-window emails", sent)
    except Exception:  # noqa: BLE001
        logger.exception("Attendance-window email job failed.")
        db.rollback()
    finally:
        db.close()


def enviar_resumen_consultas(fin_periodo: datetime | None = None) -> None:
    db = SessionLocal()
    try:
        fin_periodo = fin_periodo or _ultimo_cierre_resumen_consultas().astimezone(
            timezone.utc
        )
        if fin_periodo.tzinfo is None:
            fin_periodo = fin_periodo.replace(tzinfo=timezone.utc)
        else:
            fin_periodo = fin_periodo.astimezone(timezone.utc)
        coordinadores = (
            db.query(User)
            .join(User.persona)
            .filter(
                User.rol == ROL_COORDINACION,
                Persona.email.is_not(None),
                Persona.email != "",
            )
            .all()
        )
        if not coordinadores:
            logger.warning(
                "No se envió resumen de consultas: no hay coordinación con email."
            )
            return

        link_consultas = (
            f"{settings.PUBLIC_BASE_URL}/notificaciones?tab=mensajes"
            if settings.PUBLIC_BASE_URL
            else "/notificaciones?tab=mensajes"
        )
        enviados = 0
        for coordinador in coordinadores:
            correo_coordinacion = coordinador.email
            if not correo_coordinacion:
                continue
            consultas = (
                db.query(Mensaje)
                .join(User, User.id == Mensaje.remitente_id)
                .options(joinedload(Mensaje.remitente).joinedload(User.persona))
                .filter(
                    Mensaje.destinatario_id == coordinador.id,
                    Mensaje.reply_to_id.is_(None),
                    Mensaje.created_at < fin_periodo,
                    Mensaje.resumen_enviado.is_(False),
                    User.rol == ROL_ESTUDIANTE,
                )
                .order_by(Mensaje.created_at, Mensaje.id)
                .all()
            )
            if not consultas:
                continue

            cuerpo = (
                f"Consultas recibidas desde "
                f"{to_local_datetime(consultas[0].created_at):%d/%m/%Y %H:%M} "
                f"hasta el cierre de "
                f"{to_local_datetime(fin_periodo):%d/%m/%Y %H:%M}.\n\n"
                f"Ver pestaña Consultas: {link_consultas}\n\n"
                "---- Consultas recibidas ----\n"
            )
            for consulta in consultas:
                remitente = consulta.remitente
                cuerpo += (
                    f"Nombre: {remitente.nombre}\n"
                    f"Apellido: {remitente.apellido}\n"
                    f"Mail: {remitente.email or 'Sin email'}\n"
                    f"Asunto: {consulta.asunto}\n"
                    f"Consulta:\n{consulta.cuerpo}\n"
                    "------\n"
                )

            if send_email(
                correo_coordinacion,
                "Resumen de consultas recibidas",
                cuerpo,
                motivo=MotivoEmail.RESUMEN_CONSULTAS,
            ):
                for consulta in consultas:
                    consulta.resumen_enviado = True
                db.commit()
                enviados += 1
            else:
                logger.warning(
                    "No se pudo enviar resumen de consultas a %s.",
                    correo_coordinacion,
                )

        if enviados:
            logger.info("Se enviaron %d resúmenes de consultas.", enviados)
    except Exception:  # noqa: BLE001
        logger.exception("Falló el envío del resumen de consultas.")
        db.rollback()
    finally:
        db.close()


def _ultimo_cierre_resumen_consultas(ahora: datetime | None = None) -> datetime:
    ahora = ahora or datetime.now(ARGENTINA_TIMEZONE)
    if ahora.tzinfo is None:
        ahora_local = ahora.replace(tzinfo=ARGENTINA_TIMEZONE)
    else:
        ahora_local = ahora.astimezone(ARGENTINA_TIMEZONE)
    cierre = ahora_local.replace(
        hour=settings.CONSULTAS_RESUMEN_HORA_CIERRE,
        minute=0,
        second=0,
        microsecond=0,
    )
    # Anchor periods to a fixed date so application restarts do not shift cadence.
    dias_desde_origen = (cierre.date() - date(1970, 1, 1)).days
    dias_desde_cierre = (
        dias_desde_origen % settings.CONSULTAS_RESUMEN_INTERVALO_DIAS
    )
    cierre -= timedelta(days=dias_desde_cierre)
    if cierre > ahora_local:
        cierre -= timedelta(days=settings.CONSULTAS_RESUMEN_INTERVALO_DIAS)
    return cierre


def _proximo_cierre_resumen_consultas(ahora: datetime | None = None) -> datetime:
    return _ultimo_cierre_resumen_consultas(ahora) + timedelta(
        days=settings.CONSULTAS_RESUMEN_INTERVALO_DIAS
    )


def start_scheduler() -> None:
    if scheduler.running:
        return
    scheduler.add_job(
        send_reminders,
        "interval",
        hours=1,
        id="reminders",
        replace_existing=True,
        coalesce=True,            # collapse missed runs (after hibernation) into one
        misfire_grace_time=3600,  # still run a tick that fired late instead of skipping
    )
    scheduler.add_job(
        send_attendance_window_details,
        "interval",
        minutes=5,
        id="attendance-window-details",
        replace_existing=True,
        coalesce=True,
        misfire_grace_time=3600,
    )
    scheduler.add_job(
        enviar_resumen_consultas,
        "interval",
        days=settings.CONSULTAS_RESUMEN_INTERVALO_DIAS,
        start_date=_proximo_cierre_resumen_consultas(),
        timezone=ARGENTINA_TIMEZONE,
        id="resumen-consultas",
        replace_existing=True,
        coalesce=True,
        misfire_grace_time=3600,
    )
    scheduler.start()
    logger.info("Reminder scheduler started")
