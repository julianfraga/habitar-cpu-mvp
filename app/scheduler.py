"""APScheduler jobs for activity reminders and coordination summaries."""
from __future__ import annotations

import logging
import math
from datetime import date, datetime, time, timedelta, timezone
from html import escape

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy.orm import joinedload, selectinload

from app.config import settings
from app.database import SessionLocal
from app.services.mailing import send_email
from app.models import (
    Actividad,
    Docente,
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
from app.services.actividades import cupo_info, inscriptos_count
from app.services import notifications
from app.services.notifications import notify
from app.services.parsing import (
    ARGENTINA_TIMEZONE,
    to_local_datetime,
    to_utc_datetime,
)

logger = logging.getLogger("habitar.scheduler")
scheduler = BackgroundScheduler(timezone="UTC")


def send_reminders(ahora: datetime | None = None) -> None:
    db = SessionLocal()
    try:
        ahora = ahora or datetime.now(timezone.utc)
        if ahora.tzinfo is None:
            ahora = ahora.replace(tzinfo=timezone.utc)
        else:
            ahora = ahora.astimezone(timezone.utc)
        # Include already-nearby activities so delayed jobs still catch up.
        fin_ventana = ahora + timedelta(
            hours=settings.RECORDATORIO_ACTIVIDAD_HORAS
        )
        actividades = (
            db.query(Actividad)
            .filter(
                Actividad.estado == ESTADO_PUBLICADA,
                Actividad.fecha_inicio >= ahora,
                Actividad.fecha_inicio <= fin_ventana,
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
                recibir_notificacion, enviar_correo = (
                    notifications.canales_habilitados(
                        enr.user, MotivoEmail.RECORDATORIO_ACTIVIDAD
                    )
                )
                fecha_inicio = to_utc_datetime(actividad.fecha_inicio)
                horas_para_baja_sin_penalizacion = (
                    fecha_inicio
                    - ahora
                    - timedelta(hours=settings.MARGEN_BAJA_HORAS)
                )
                segundos_para_baja = (
                    horas_para_baja_sin_penalizacion.total_seconds()
                )
                if segundos_para_baja > 0:
                    horas_restantes = math.ceil(segundos_para_baja / 3600)
                    unidad_hora = "hora" if horas_restantes == 1 else "horas"
                    aviso_baja = (
                        f"Te quedan aproximadamente {horas_restantes} "
                        f"{unidad_hora} para darte de baja sin penalización."
                    )
                elif segundos_para_baja == 0:
                    aviso_baja = (
                        "El plazo para darte de baja sin penalización vence ahora."
                    )
                else:
                    aviso_baja = (
                        "El plazo para darte de baja sin penalización ya finalizó."
                    )
                msg = (
                    f"Recordatorio: '{actividad.titulo}' comienza el "
                    f"{to_local_datetime(fecha_inicio):%d/%m/%Y %H:%M} en "
                    f"{actividad.lugar or 'el campus'}. {aviso_baja}"
                )
                # Persist the reminded flag + notification BEFORE the email side
                # effect, and commit per-enrollment, so a later DB failure can never
                # un-send an already-delivered reminder (no double-send).
                enr.reminded = True
                if recibir_notificacion:
                    db.add(Notification(user_id=enr.user_id, mensaje=msg))
                db.commit()
                if enviar_correo and enr.user and enr.user.email:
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


def notificar_actividades_cerca_de_inicio(ahora: datetime | None = None) -> None:
    db = SessionLocal()
    try:
        ahora = ahora or datetime.now(timezone.utc)
        if ahora.tzinfo is None:
            ahora = ahora.replace(tzinfo=timezone.utc)
        else:
            ahora = ahora.astimezone(timezone.utc)
        coordinadores = db.query(User).filter(User.rol == ROL_COORDINACION).all()
        if not coordinadores:
            return

        margen = timedelta(hours=settings.MARGEN_BAJA_HORAS)
        actividades = (
            db.query(Actividad)
            .filter(
                Actividad.estado == ESTADO_PUBLICADA,
                Actividad.fecha_inicio > ahora - timedelta(minutes=5),
                Actividad.fecha_inicio <= ahora + margen,
                Actividad.aviso_margen_baja_enviado.is_(False),
            )
            .with_for_update(skip_locked=True)
            .all()
        )
        for actividad in actividades:
            cantidad_inscriptos = inscriptos_count(db, actividad.id)
            mensaje = (
                f"La actividad «{actividad.titulo}» alcanzó el margen de "
                f"{settings.MARGEN_BAJA_HORAS} horas antes del inicio. "
                f"Asistirán {cantidad_inscriptos} de {actividad.cupo_max} alumnos."
            )
            for coordinador in coordinadores:
                notify(
                    db,
                    coordinador,
                    mensaje,
                    enlace=f"/admin/actividades/{actividad.id}/preview",
                    texto_enlace="ver detalles de la actividad",
                )
            actividad.aviso_margen_baja_enviado = True
            db.commit()
    except Exception:  # noqa: BLE001
        logger.exception("Falló la notificación de actividades próximas.")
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
        fecha_dia = to_local_datetime(fin_periodo).date()
        inicio_dia = datetime.combine(
            fecha_dia, time.min, tzinfo=ARGENTINA_TIMEZONE
        ).astimezone(timezone.utc)
        fin_dia = datetime.combine(
            fecha_dia + timedelta(days=1),
            time.min,
            tzinfo=ARGENTINA_TIMEZONE,
        ).astimezone(timezone.utc)
        actividades_del_dia = (
            db.query(Actividad)
            .options(
                selectinload(Actividad.docentes).joinedload(Docente.persona)
            )
            .filter(
                Actividad.estado == ESTADO_PUBLICADA,
                Actividad.fecha_inicio >= inicio_dia,
                Actividad.fecha_inicio < fin_dia,
            )
            .order_by(Actividad.fecha_inicio, Actividad.id)
            .all()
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
            cuerpo_html = (
                "<!doctype html><html><body>"
                "<p>Consultas recibidas desde "
                f"{escape(to_local_datetime(consultas[0].created_at).strftime('%d/%m/%Y %H:%M'))} "
                "hasta el cierre de "
                f"{escape(to_local_datetime(fin_periodo).strftime('%d/%m/%Y %H:%M'))}.</p>"
                f'<p><a href="{escape(link_consultas, quote=True)}">Ver pestaña Consultas</a></p>'
                "<h2>Consultas recibidas</h2>"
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
                cuerpo_html += (
                    "<section>"
                    f"<p><strong>Nombre:</strong> {escape(remitente.nombre)}</p>"
                    f"<p><strong>Apellido:</strong> {escape(remitente.apellido)}</p>"
                    f"<p><strong>Mail:</strong> {escape(remitente.email or 'Sin email')}</p>"
                    f"<p><strong>Asunto:</strong> {escape(consulta.asunto)}</p>"
                    f"<p><strong>Consulta:</strong><br>{escape(consulta.cuerpo).replace(chr(10), '<br>')}</p>"
                    "</section><hr>"
                )

            cuerpo += "\n---- Actividades del día ----\n"
            cuerpo_html += "<h2>Actividades del día</h2>"
            for actividad in actividades_del_dia:
                fecha_inicio = to_local_datetime(actividad.fecha_inicio)
                fecha_fin = to_local_datetime(actividad.fecha_fin)
                fecha_cierre = (
                    actividad.fecha_inicio
                    if actividad.reprogramada_corto_plazo
                    else actividad.fecha_inicio
                    - timedelta(hours=settings.CIERRE_INSCRIPCIONES_HORAS)
                )
                fecha_cierre_local = to_local_datetime(fecha_cierre)
                docentes = ", ".join(
                    docente.nombre_completo for docente in actividad.docentes
                ) or "Sin docentes asignados"
                cantidad_inscriptos = cupo_info(db, actividad)["taken"]
                enlace_detalle = (
                    f"{settings.PUBLIC_BASE_URL}/admin/actividades/"
                    f"{actividad.id}/preview"
                    if settings.PUBLIC_BASE_URL
                    else f"/admin/actividades/{actividad.id}/preview"
                )
                docentes_html = escape(docentes)
                cuerpo += (
                    f"Título: {actividad.titulo}\n"
                    f"Lugar: {actividad.lugar or 'Sin lugar informado'}\n"
                    f"Cierre de inscripción: {fecha_cierre_local:%H:%M}\n"
                    f"Inicio: {fecha_inicio:%H:%M}\n"
                    f"Fin: {fecha_fin:%H:%M}\n"
                    f"Docentes a cargo: {docentes}\n"
                    f"Inscriptos: {cantidad_inscriptos}/{actividad.cupo_max}\n"
                    f"ver detalles de la actividad: {enlace_detalle}\n"
                    "------\n"
                )
                cuerpo_html += (
                    "<section>"
                    f"<h3>{escape(actividad.titulo)}</h3>"
                    "<ul>"
                    f"<li><strong>Lugar:</strong> {escape(actividad.lugar or 'Sin lugar informado')}</li>"
                    f"<li><strong>Cierre de inscripción:</strong> {escape(fecha_cierre_local.strftime('%H:%M'))}</li>"
                    f"<li><strong>Inicio:</strong> {escape(fecha_inicio.strftime('%H:%M'))}</li>"
                    f"<li><strong>Fin:</strong> {escape(fecha_fin.strftime('%H:%M'))}</li>"
                    f"<li><strong>Docentes a cargo:</strong> {docentes_html}</li>"
                    f"<li><strong>Inscriptos:</strong> {cantidad_inscriptos}/{actividad.cupo_max}</li>"
                    "</ul>"
                    f'<a href="{escape(enlace_detalle, quote=True)}">ver detalles de la actividad</a>'
                    "</section><hr>"
                )
            cuerpo_html += "</body></html>"

            if send_email(
                correo_coordinacion,
                "Resumen de consultas recibidas",
                cuerpo,
                motivo=MotivoEmail.RESUMEN_CONSULTAS,
                html_body=cuerpo_html,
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
        notificar_actividades_cerca_de_inicio,
        "interval",
        minutes=1,
        id="notificaciones-margen-baja",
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
