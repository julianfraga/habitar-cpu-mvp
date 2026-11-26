from __future__ import annotations
from datetime import datetime

from sqlalchemy import exists, select
from sqlalchemy.orm import Session, contains_eager

from app.models.actividad import Actividad
from app.models.asistencia import Asistencia
from app.models.auditoria_creditos_requeridos import AuditoriaCreditosRequeridos
from app.models.carrera import Carrera
from app.models.inscripcion import Inscripcion
from app.models.enums import INSCRIPCION_ALTA
from app.models.docente import Docente
from app.models.persona import Persona
from app.models.tipo_carrera import TipoCarrera
from app.models.user import User

#Tuve que hacer este módulo de consultas para romper una importación circular
# TODO: revisar arquitectura y ver bien cómo organizar los módulos
# capaz hacer funciones proxy en los módulos solo para organizar los contenidos?
def completed_actividades(
    db: Session, user_id: int
) -> list[tuple[Actividad, datetime]]:
    rows = (
        db.query(Actividad, Asistencia.validated_at)
        .join(Asistencia, Asistencia.actividad_id == Actividad.id)
        .filter(Asistencia.user_id == user_id)
        .order_by(Asistencia.validated_at.desc())
        .all()
    )
    return [(r[0], r[1]) for r in rows]

def asistencia_validada(db: Session, actividad_id: int, user_id: int)-> bool:
    stmt = select(
        exists().where(
            Asistencia.actividad_id == actividad_id,
            Asistencia.user_id == user_id
        )
    )
    asistencia_registrada = db.scalars(stmt).one() #en vez de db.scalar() para que pylance no chille
    return asistencia_registrada

def active_enrollment(db: Session, actividad_id: int, user_id: int) -> Inscripcion | None:
    return (
        db.query(Inscripcion)
        .filter(
            Inscripcion.actividad_id == actividad_id,
            Inscripcion.user_id == user_id,
            Inscripcion.estado == INSCRIPCION_ALTA,
        )
        .first()
    )

def get_carreras(db: Session) -> list[Carrera]:
    return (db.query(Carrera)
        .join(Carrera.tipo)
        .options(contains_eager(Carrera.tipo))
        .order_by(
            TipoCarrera.nombre.asc(),  
            Carrera.nombre.asc()
        )
        .all())

def is_enrolled(db: Session, actividad_id: int, user_id: int) -> bool:
    return active_enrollment(db, actividad_id, user_id) is not None

def get_docentes(db: Session) -> list[Docente]:
    return (
        db.query(Docente)
        .join(Docente.persona)
        .order_by(Persona.apellido, Persona.nombre)
        .all()
    )


def get_credit_requirement_audits(
    db: Session,
    estudiante_id: int,
    *,
    limit: int,
) -> list[tuple[AuditoriaCreditosRequeridos, User]]:
    return (
        db.query(AuditoriaCreditosRequeridos, User)
        .join(
            User,
            AuditoriaCreditosRequeridos.actor_user_id == User.id,
        )
        .filter(AuditoriaCreditosRequeridos.estudiante_id == estudiante_id)
        .order_by(
            AuditoriaCreditosRequeridos.timestamp.desc(),
            AuditoriaCreditosRequeridos.id.desc(),
        )
        .limit(limit)
        .all()
    )


def get_student_attendance_credit_events(
    db: Session,
    estudiante_id: int,
    *,
    limit: int,
) -> list[tuple[Asistencia, Actividad]]:
    return (
        db.query(Asistencia, Actividad)
        .join(Actividad, Asistencia.actividad_id == Actividad.id)
        .filter(Asistencia.user_id == estudiante_id)
        .order_by(Asistencia.validated_at.desc(), Asistencia.id.desc())
        .limit(limit)
        .all()
    )