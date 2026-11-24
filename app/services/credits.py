"""Credits & progress service (E-07)."""
from __future__ import annotations

from decimal import Decimal

from sqlalchemy import func, update
from sqlalchemy.orm import Session

from app.models import (
    Actividad,
    Asistencia,
    ESTADO_CREDITOS_NO_ACREDITADO,
    ESTADO_CREDITOS_PENDIENTE_ENCUESTA,
    Estudiante,
)
from app.models.enums import ESTADO_CREDITOS_ACREDITADO
from app.services.exceptions import AsistenciaError, CreditosError


def required_credits(db: Session, user_id: int) -> Decimal:
    estudiante = db.get(Estudiante, user_id)
    if estudiante is None:
        return Decimal("0")
    return estudiante.creditos_requeridos + estudiante.creditos_penalizacion


def accumulated_credits(db: Session, user_id: int) -> Decimal:
    estudiante = db.get(Estudiante, user_id)
    return estudiante.creditos_acreditados if estudiante else Decimal("0")


def pending_survey_activities(db: Session, user_id: int) -> list[Actividad]:
    return (
        db.query(Actividad)
        .join(Asistencia, Asistencia.actividad_id == Actividad.id)
        .filter(
            Asistencia.user_id == user_id,
            Asistencia.estado_creditos == ESTADO_CREDITOS_PENDIENTE_ENCUESTA,
        )
        .order_by(Actividad.fecha_inicio.desc())
        .all()
    )


def progress(db: Session, user_id: int) -> dict:
    acc = accumulated_credits(db, user_id)
    req = required_credits(db, user_id)
    pct = min(round(acc / req * 100), 100) if req else 0
    pending = (
        db.query(func.coalesce(func.sum(Actividad.creditos), 0))
        .join(Asistencia, Asistencia.actividad_id == Actividad.id)
        .filter(
            Asistencia.user_id == user_id,
            Asistencia.estado_creditos == ESTADO_CREDITOS_PENDIENTE_ENCUESTA,
        )
        .scalar()
    )
    pending = pending or Decimal("0")
    pending_pct = min(round(pending / req * 100), 100 - pct) if req else 0
    return {
        "accumulated": acc,
        "required": req,
        "pct": pct,
        "pending": pending,
        "pending_pct": pending_pct,
        "complete": acc >= req,
    }
def resolver_creditos(
    db: Session, actividad_id: int, user_id: int
) -> Decimal:
    """Resolve attendance credit state and award eligible credits once."""
    actividad = db.get(Actividad, actividad_id)
    if actividad is None:
        raise AsistenciaError("No se encontró la actividad para acreditar.")
    asistencia = (
        db.query(Asistencia)
        .filter(
            Asistencia.actividad_id == actividad_id,
            Asistencia.user_id == user_id,
        )
        .one_or_none()
    )
    if asistencia is None:
        raise AsistenciaError("No se encontró la asistencia para acreditar.")
    if asistencia.estado_creditos == ESTADO_CREDITOS_ACREDITADO:
        return Decimal("0")
    if asistencia.estado_creditos not in {
        ESTADO_CREDITOS_NO_ACREDITADO,
        ESTADO_CREDITOS_PENDIENTE_ENCUESTA,
    }:
        raise CreditosError("La asistencia tiene un estado de créditos inválido.")

    from app.services.encuestas import estudiante_completo_encuesta

    if not estudiante_completo_encuesta(db, user_id, actividad_id):
        marked = db.execute(
            update(Asistencia)
            .where(
                Asistencia.actividad_id == actividad_id,
                Asistencia.user_id == user_id,
                Asistencia.estado_creditos.in_(
                    (
                        ESTADO_CREDITOS_NO_ACREDITADO,
                        ESTADO_CREDITOS_PENDIENTE_ENCUESTA,
                    )
                ),
            )
            .values(estado_creditos=ESTADO_CREDITOS_PENDIENTE_ENCUESTA)
        )
        if marked.rowcount != 1:
            current_state = (
                db.query(Asistencia.estado_creditos)
                .filter(
                    Asistencia.actividad_id == actividad_id,
                    Asistencia.user_id == user_id,
                )
                .scalar()
            )
            if current_state is None:
                raise AsistenciaError("No se encontró la asistencia para acreditar.")
            if current_state not in {
                ESTADO_CREDITOS_ACREDITADO,
                ESTADO_CREDITOS_NO_ACREDITADO,
                ESTADO_CREDITOS_PENDIENTE_ENCUESTA,
            }:
                raise CreditosError("La asistencia tiene un estado de créditos inválido.")
        return Decimal("0")

    return _acreditar_creditos(db, actividad_id, user_id, actividad.creditos)

def _acreditar_creditos(
    db: Session, actividad_id: int, user_id: int, cantidad: Decimal
) -> Decimal:
    marked = db.execute(
        update(Asistencia)
        .where(
            Asistencia.actividad_id == actividad_id,
            Asistencia.user_id == user_id,
            Asistencia.estado_creditos.in_(
                (
                    ESTADO_CREDITOS_NO_ACREDITADO,
                    ESTADO_CREDITOS_PENDIENTE_ENCUESTA,
                )
            ),
        )
        .values(estado_creditos=ESTADO_CREDITOS_ACREDITADO)
    )
    
    # si hubo un conflicto de concurrencia, re-verificar estado actual
    if marked.rowcount != 1:
        asistencia = (
            db.query(Asistencia)
            .filter(
                Asistencia.actividad_id == actividad_id,
                Asistencia.user_id == user_id,
            )
            .one_or_none()
        )
        if asistencia is None:
            raise AsistenciaError("No se encontró la asistencia para acreditar.")
        if asistencia.estado_creditos == ESTADO_CREDITOS_ACREDITADO:
            return Decimal("0")
        raise CreditosError("No se pudo actualizar el estado de los créditos.")
    
    # actualizar créditos del estudiante de forma segura
    result = db.execute(
        update(Estudiante)
        .where(Estudiante.user_id == user_id)
        .values(creditos_acreditados=Estudiante.creditos_acreditados + cantidad)
    )
    if result.rowcount != 1:
        raise AsistenciaError("No se pudo actualizar el registro de créditos del estudiante.")
        
    return cantidad


def creditos_pendientes_encuesta(db: Session, actividad_id: int, user_id: int) -> bool:
    return (
        db.query(Asistencia.id)
        .filter(
            Asistencia.actividad_id == actividad_id,
            Asistencia.user_id == user_id,
            Asistencia.estado_creditos == ESTADO_CREDITOS_PENDIENTE_ENCUESTA,
        )
        .first()
        is not None
    )


def resolver_pendientes_sin_encuesta(db: Session, actividad_id: int) -> int:
    actividad = db.get(Actividad, actividad_id)
    if actividad is None:
        raise AsistenciaError("No se encontró la actividad para resolver créditos.")
    if actividad.encuesta_obligatoria:
        return 0

    pendientes = (
        db.query(Asistencia.user_id)
        .filter(
            Asistencia.actividad_id == actividad_id,
            Asistencia.estado_creditos == ESTADO_CREDITOS_PENDIENTE_ENCUESTA,
        )
        .all()
    )
    for (user_id,) in pendientes:
        resolver_creditos(db, actividad_id, user_id)
    if pendientes:
        db.commit()
    return len(pendientes)
