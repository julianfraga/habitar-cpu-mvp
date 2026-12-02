"""Coordinated activity-update use case."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.config import settings
from app.models import Actividad, ESTADO_PUBLICADA
from app.services import (
    actividades,
    asistencia,
    credits,
    inscripcion,
    notifications,
    notificaciones_cupo,
)
from app.services.actividades import ActividadContext
from app.services.parsing import formatear_duracion, to_local_datetime, to_utc_datetime


class ActivityUpdateError(ValueError):
    """Expected validation failure while applying an activity update."""


@dataclass(frozen=True)
class ActivityUpdateResult:
    nueva_actividad: Actividad | None
    accesos_docente_renovados: bool
    correos_docentes_enviados: int = 0
    correos_docentes_fallidos: int = 0


def _detalles_cambios_actividad(
    actividad: Actividad, contexto: ActividadContext
) -> list[str]:
    cambios = []
    inicio_anterior = to_utc_datetime(actividad.fecha_inicio)
    inicio_nuevo = to_utc_datetime(contexto.fecha_inicio)
    fin_anterior = to_utc_datetime(actividad.fecha_fin)
    fin_nuevo = to_utc_datetime(contexto.fecha_fin)

    if inicio_anterior != inicio_nuevo:
        cambios.append(
            "Horario de inicio: "
            f"{to_local_datetime(inicio_anterior):%d/%m/%Y %H:%M} → "
            f"{to_local_datetime(inicio_nuevo):%d/%m/%Y %H:%M}"
        )
    if fin_anterior != fin_nuevo:
        cambios.append(
            "Horario de finalización: "
            f"{to_local_datetime(fin_anterior):%d/%m/%Y %H:%M} → "
            f"{to_local_datetime(fin_nuevo):%d/%m/%Y %H:%M}"
        )
    if fin_anterior - inicio_anterior != fin_nuevo - inicio_nuevo:
        cambios.append(
            "Duración: "
            f"{formatear_duracion(inicio_anterior, fin_anterior)} → "
            f"{formatear_duracion(inicio_nuevo, fin_nuevo)}"
        )
    if actividad.lugar != contexto.lugar:
        cambios.append(f"Lugar: {actividad.lugar} → {contexto.lugar}")
    if actividad.creditos != contexto.creditos:
        cambios.append(
            "Créditos otorgados: "
            f"{format(actividad.creditos.normalize(), 'f')} → "
            f"{format(contexto.creditos.normalize(), 'f')}"
        )
    if actividad.tipo != contexto.tipo:
        cambios.append(
            f"Modalidad: {actividad.tipo.capitalize()} → {contexto.tipo.capitalize()}"
        )
    return cambios


def actualizar_actividad(
    db: Session,
    actividad: Actividad,
    contexto: ActividadContext,
    *,
    created_by: int,
    now: datetime | None = None,
) -> ActivityUpdateResult:
    estaba_publicada = actividad.estado == ESTADO_PUBLICADA
    cupo_anterior = actividad.cupo_max
    cupo_estaba_lleno = actividades.cupo_info(db, actividad)["full"]
    detalles_cambio = _detalles_cambios_actividad(actividad, contexto)
    current_time = to_utc_datetime(now or datetime.now(timezone.utc))
    inicio_original = to_utc_datetime(actividad.fecha_inicio)
    cambia_fecha_inicio = (
        inicio_original != to_utc_datetime(contexto.fecha_inicio)
    )
    cierre_ya_ocurrio = (
        cambia_fecha_inicio
        and current_time < inicio_original
        and current_time
        >= inicio_original - timedelta(hours=settings.CIERRE_INSCRIPCIONES_HORAS)
    )
    tipo_cambio = actividades.clasificar_cambio_fecha(
        actividad, contexto.fecha_inicio, fecha_modificacion=current_time
    )

    if estaba_publicada and tipo_cambio == "cancelar_republicar":
        try:
            nueva_actividad, inscriptos_anteriores = (
                actividades.cancelar_y_republicar(
                    db, actividad, contexto, created_by=created_by
                )
            )
        except ValueError as exc:
            raise ActivityUpdateError(str(exc)) from exc

        asistencia.invalidar_accesos_docente(db, actividad.id)
        detalle_campos = (
            f" Cambios: {'; '.join(detalles_cambio)}."
            if detalles_cambio
            else ""
        )

        def generar_notificaciones_cancelacion():
            for inscripcion_anterior in inscriptos_anteriores:
                mensaje = (
                    f"La actividad '{actividad.titulo}' fue cancelada y republicada "
                    f"para el {to_local_datetime(nueva_actividad.fecha_inicio):%d/%m/%Y %H:%M}."
                    f"{detalle_campos} "
                    f"Si querés participar, inscribite en la nueva actividad "
                    f"(#{nueva_actividad.id}); tu baja no tuvo penalización."
                )
                yield inscripcion_anterior.user, mensaje, mensaje

        notifications.notify_many_best_effort(
            db,
            generar_notificaciones_cancelacion,
            email_subject="Actividad cancelada y republicada",
            motivo_correo=notifications.MotivoEmail.ACTIVIDAD_CANCELADA_REPUBLICADA,
            context=f"cancelación y republicación de actividad {actividad.id}",
        )
        enviados, fallidos = (
            asistencia.renovar_accesos_docente(db, nueva_actividad)
            if cierre_ya_ocurrio
            else (0, 0)
        )
        return ActivityUpdateResult(
            nueva_actividad=nueva_actividad,
            accesos_docente_renovados=cierre_ya_ocurrio,
            correos_docentes_enviados=enviados,
            correos_docentes_fallidos=fallidos,
        )

    try:
        actividades.update(db, actividad, contexto)
    except ValueError as exc:
        raise ActivityUpdateError(str(exc)) from exc

    if (
        estaba_publicada
        and cupo_estaba_lleno
        and contexto.cupo_max > cupo_anterior
    ):
        notificaciones_cupo.notificar_cupo_liberado(db, actividad.id)

    if estaba_publicada and tipo_cambio == "reprogramacion":
        actividad.reprogramada_corto_plazo = True
        db.commit()
        inscripcion.revocar_penalizaciones_reprogramacion(db, actividad)

    if not contexto.encuesta_obligatoria:
        credits.resolver_pendientes_sin_encuesta(db, actividad.id)

    if cambia_fecha_inicio:
        inscripcion.rearmar_recordatorios(db, actividad.id)

    if estaba_publicada and detalles_cambio:
        if tipo_cambio == "reprogramacion":
            detalle_cambio = (
                " fue reprogramada; podés darte de baja sin penalización."
            )
        elif tipo_cambio == "edicion_estandar":
            detalle_cambio = (
                " cambió con anticipación; se conservan las inscripciones y reglas."
            )
        else:
            detalle_cambio = " fue actualizada."
        detalle_campos = (
            f" Cambios: {'; '.join(detalles_cambio)}."
            if detalles_cambio
            else ""
        )
        mensaje = (
            f"La actividad '{actividad.titulo}'{detalle_cambio}{detalle_campos} "
            f"Revisá los nuevos datos (fecha "
            f"{to_local_datetime(actividad.fecha_inicio):%d/%m/%Y %H:%M})."
        )
        notifications.notify_many_best_effort(
            db,
            lambda: (
                (enr.user, mensaje, mensaje)
                for enr in inscripcion.inscriptos(db, actividad.id)
            ),
            email_subject="Cambios en una actividad inscripta",
            motivo_correo=notifications.MotivoEmail.ACTIVIDAD_ACTUALIZADA,
            context=f"actualización de actividad {actividad.id}",
        )

    enviados, fallidos = (
        asistencia.renovar_accesos_docente(db, actividad)
        if cierre_ya_ocurrio
        else (0, 0)
    )
    return ActivityUpdateResult(
        nueva_actividad=None,
        accesos_docente_renovados=cierre_ya_ocurrio,
        correos_docentes_enviados=enviados,
        correos_docentes_fallidos=fallidos,
    )
