"""Suscripciones estudiantiles a avisos por cupo liberado."""
from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.models import (
    Actividad,
    ESTADO_PUBLICADA,
    INSCRIPCION_ALTA,
    Inscripcion,
    MotivoEmail,
    SuscripcionCupo,
    User,
)
from app.services import notifications
from app.services.mailing import send_email

logger = logging.getLogger("habitar.notificaciones_cupo")


class SuscripcionCupoError(ValueError):
    """Error esperado al actualizar una suscripción por cupo."""


class ActividadNoEncontradaError(SuscripcionCupoError):
    """La actividad solicitada no existe."""


def suscripciones_activas(
    db: Session, user_id: int, actividad_ids: list[int]
) -> set[int]:
    if not actividad_ids:
        return set()
    return {
        actividad_id
        for (actividad_id,) in db.query(SuscripcionCupo.actividad_id)
        .filter(
            SuscripcionCupo.user_id == user_id,
            SuscripcionCupo.actividad_id.in_(actividad_ids),
            SuscripcionCupo.activo.is_(True),
        )
        .all()
    }


def alternar_suscripcion(
    db: Session,
    user: User,
    actividad_id: int,
    activar: bool,
) -> tuple[bool, str]:
    actividad = db.execute(
        select(Actividad)
        .where(Actividad.id == actividad_id)
        .with_for_update()
    ).scalar_one_or_none()
    if actividad is None:
        raise ActividadNoEncontradaError("La actividad no existe.")

    suscripcion = (
        db.query(SuscripcionCupo)
        .filter(
            SuscripcionCupo.actividad_id == actividad_id,
            SuscripcionCupo.user_id == user.id,
        )
        .with_for_update()
        .one_or_none()
    )
    if not activar:
        if suscripcion is not None:
            suscripcion.activo = False
        db.commit()
        return False, actividad.titulo

    if actividad.estado != ESTADO_PUBLICADA or actividad.finalizada:
        raise SuscripcionCupoError("La actividad no está disponible.")
    if actividad.inscripcion_cerrada:
        raise SuscripcionCupoError(
            "La inscripción está cerrada; no se pueden activar avisos de cupo."
        )
    if not actividad_cupo_lleno(db, actividad):
        raise SuscripcionCupoError(
            "Ya hay cupos disponibles; podés inscribirte directamente."
        )
    if (
        db.query(Inscripcion.id)
        .filter(
            Inscripcion.actividad_id == actividad_id,
            Inscripcion.user_id == user.id,
            Inscripcion.estado == INSCRIPCION_ALTA,
        )
        .first()
    ):
        raise SuscripcionCupoError("Ya estás inscripto en esta actividad.")
    if not actividad.reprogramada_corto_plazo and (
        db.query(Inscripcion.id)
        .filter(
            Inscripcion.actividad_id == actividad_id,
            Inscripcion.user_id == user.id,
            Inscripcion.baja_penalizada.is_(True),
        )
        .first()
    ):
        raise SuscripcionCupoError(
            "No podés recibir avisos para reinscribirte después de una baja penalizada."
        )

    if suscripcion is None:
        db.add(
            SuscripcionCupo(
                actividad_id=actividad_id,
                user_id=user.id,
                activo=True,
            )
        )
    else:
        suscripcion.activo = True
    db.commit()
    return True, actividad.titulo


def actividad_cupo_lleno(db: Session, actividad: Actividad) -> bool:
    inscriptos = (
        db.query(Inscripcion.id)
        .filter(
            Inscripcion.actividad_id == actividad.id,
            Inscripcion.estado == INSCRIPCION_ALTA,
        )
        .count()
    )
    return inscriptos >= actividad.cupo_max


def notificar_cupo_liberado(db: Session, actividad_id: int) -> None:
    """Avisar una vez a suscriptores si queda cupo y sigue abierta inscripción."""
    try:
        from app.services.actividades import cupo_info
        from app.services.consultas_comunes import active_enrollment

        actividad = db.execute(
            select(Actividad)
            .where(Actividad.id == actividad_id)
            .with_for_update()
        ).scalar_one_or_none()
        if (
            actividad is None
            or actividad.estado != ESTADO_PUBLICADA
            or actividad.finalizada
            or actividad.inscripcion_cerrada
        ):
            db.rollback()
            return
        if cupo_info(db, actividad)["free"] <= 0:
            db.rollback()
            return

        suscripciones = (
            db.query(SuscripcionCupo)
            .options(joinedload(SuscripcionCupo.user))
            .filter(
                SuscripcionCupo.actividad_id == actividad_id,
                SuscripcionCupo.activo.is_(True),
            )
            .with_for_update()
            .all()
        )
        if not suscripciones:
            db.rollback()
            return

        link = f"/actividades/{actividad.id}"
        mensaje = (
            f"Se liberó un cupo en '{actividad.titulo}'. "
            "Ya podés inscribirte."
        )
        suscriptores_para_email: list[tuple[User, str]] = []
        for suscripcion in suscripciones:
            suscripcion.activo = False
            user = suscripcion.user
            if active_enrollment(db, actividad.id, user.id):
                continue
            notifications.notify(
                db,
                user,
                mensaje,
                enlace=link,
                texto_enlace="Ver actividad",
                motivo_correo=MotivoEmail.CUPO_LIBERADO,
            )
            _, enviar_correo = notifications.canales_habilitados(
                user, MotivoEmail.CUPO_LIBERADO
            )
            if enviar_correo and user.email:
                suscriptores_para_email.append((user, user.email))
        db.commit()
    except Exception:
        logger.exception(
            "No se pudieron guardar avisos de cupo para actividad_id=%s.",
            actividad_id,
        )
        db.rollback()
        return

    enlace_email = (
        f"{settings.PUBLIC_BASE_URL.rstrip('/')}{link}"
        if settings.PUBLIC_BASE_URL
        else link
    )
    cuerpo_email = f"{mensaje}\n{enlace_email}"
    for user, email in suscriptores_para_email:
        enviado = send_email(
            email,
            "Se liberó un cupo en una actividad",
            cuerpo_email,
            motivo=MotivoEmail.CUPO_LIBERADO,
        )
        if not enviado:
            logger.warning(
                "No se pudo enviar aviso de cupo a user_id=%s actividad_id=%s.",
                user.id,
                actividad_id,
            )
