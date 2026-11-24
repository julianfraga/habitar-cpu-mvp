"""Credits & progress service (E-07)."""
from __future__ import annotations

from decimal import Decimal

from sqlalchemy import func, update
from sqlalchemy.orm import Session

from app.models import (
    Actividad,
    Asistencia,
    ESTADO_CREDITOS_PENDIENTE_ENCUESTA,
    Estudiante,
)
from app.models.enums import ESTADO_CREDITOS_ACREDITADO, ESTADO_CREDITOS_LISTO_PARA_ACREDITAR
from app.services.exceptions import AsistenciaError, CreditosError, EncuestaPendienteError


def required_credits(db: Session, user_id: int) -> Decimal:
    estudiante = db.get(Estudiante, user_id)
    if estudiante is None:
        return Decimal("0")
    return estudiante.creditos_requeridos + estudiante.creditos_penalizacion


def accumulated_credits(db: Session, user_id: int) -> Decimal:
    estudiante = db.get(Estudiante, user_id)
    return estudiante.creditos_acreditados if estudiante else Decimal("0")


def completed_actividades(db: Session, user_id: int) -> list[tuple[Actividad, object]]:
    rows = (
        db.query(Actividad, Asistencia.validated_at)
        .join(Asistencia, Asistencia.actividad_id == Actividad.id)
        .filter(Asistencia.user_id == user_id)
        .order_by(Asistencia.validated_at.desc())
        .all()
    )
    return [(r[0], r[1]) for r in rows]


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
        db:Session, 
        actividad_id:int, 
        user_id:int, 
        encuesta_obligatoria:bool, 
        creditos:float, 
        estado_creditos:str
    ):
    '''Si no hay encuesta, acredita. Si hay encuesta, devuelve false'''
    # #checkear correcto registro de asistencia  
    # asistencia = (
    #     db.query(Asistencia)
    #     .filter(
    #         Asistencia.actividad_id == actividad_id,
    #         Asistencia.user_id == user_id,
    #     )
    #     .one_or_none()
    # )
    # if asistencia is None:
    #     raise AsistenciaError("No se encontró la asistencia para acreditar.")
    if estado_creditos == ESTADO_CREDITOS_ACREDITADO:
        raise CreditosError("Los créditos ya fueron computados")

    elif estado_creditos == ESTADO_CREDITOS_PENDIENTE_ENCUESTA:
        raise EncuestaPendienteError('Falta completar la encuesta')
    
    elif estado_creditos == ESTADO_CREDITOS_LISTO_PARA_ACREDITAR:
        _acreditar_creditos(db, actividad_id, user_id, cantidad=creditos)

def _acreditar_creditos(
    db: Session, actividad_id: int, user_id: int, cantidad: Decimal
) -> bool:
    marked = db.execute(
        update(Asistencia)
        .where(
            Asistencia.actividad_id == actividad_id,
            Asistencia.user_id == user_id,
            Asistencia.estado_creditos == ESTADO_CREDITOS_PENDIENTE_ENCUESTA,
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
        return asistencia.estado_creditos == ESTADO_CREDITOS_ACREDITADO
    
    # actualizar créditos del estudiante de forma segura
    result = db.execute(
        update(Estudiante)
        .where(Estudiante.user_id == user_id)
        .values(creditos_acreditados=Estudiante.creditos_acreditados + cantidad)
    )
    if result.rowcount != 1:
        raise AsistenciaError("No se pudo actualizar el registro de créditos del estudiante.")
        
    return True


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


def acreditar_creditos_pendientes(
    db: Session, actividad_id: int, user_id: int
) -> Decimal:
    '''Acredita los créditos pendientes de encuesta para un estudiante en una actividad.
    Devuelve la cantidad de créditos acreditados.
    '''
    actividad = db.get(Actividad, actividad_id)
    if actividad is None:
        return Decimal("0")
    pendientes = (
        db.query(Asistencia)
        .filter(
            Asistencia.actividad_id == actividad_id,
            Asistencia.user_id == user_id,
            Asistencia.estado_creditos == ESTADO_CREDITOS_PENDIENTE_ENCUESTA,
        )
        .all()
    )
    acreditados = Decimal("0")
    for _ in pendientes:
        cantidad = actividad.creditos
        if _acreditar_creditos(db, actividad_id, user_id, cantidad):
            acreditados += cantidad
    return acreditados