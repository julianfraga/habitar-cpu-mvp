"""Survey completion checks used by post-activity credit awards."""
from __future__ import annotations

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Actividad, RespuestaEncuesta
from app.models.asistencia import Asistencia

from app.services.exceptions import (
    ActividadNoEncontradaError,
    AsistenciaError,
    EncuestaNoRequeridaError,
)


def preparar_respuestas(
    actividad: Actividad,
    respuestas: list[str],
) -> dict[str, str]:
    preguntas = actividad.preguntas or {}
    claves = sorted(preguntas, key=lambda clave: int(clave[1:]))
    if not claves or len(respuestas) != len(claves):
        raise ValueError("Respondé todas las preguntas de la encuesta.")

    respuestas_limpias = [respuesta.strip() for respuesta in respuestas]
    if any(not respuesta for respuesta in respuestas_limpias):
        raise ValueError("Todas las respuestas son obligatorias.")
    return dict(zip(claves, respuestas_limpias))


def estudiante_completo_encuesta(
    db: Session, estudiante_id: int, actividad_id: int
) -> bool:
    actividad = db.get(Actividad, actividad_id)
    if actividad is None:
        return False
    if not actividad.encuesta_obligatoria:
        return True
    return (
        db.query(RespuestaEncuesta.id)
        .filter(
            RespuestaEncuesta.estudiante_id == estudiante_id,
            RespuestaEncuesta.actividad_id == actividad_id,
        )
        .first()
        is not None
    )


def formulario_estudiante(
    db: Session, actividad_id: int, user_id: int
) -> tuple[Actividad, RespuestaEncuesta | None] | None:
    actividad = db.get(Actividad, actividad_id)
    if actividad is None:
        raise ActividadNoEncontradaError("La actividad no existe.")
    if not actividad.encuesta_obligatoria:
        return None

    asistio = (
        db.query(Asistencia.id)
        .filter(
            Asistencia.actividad_id == actividad_id,
            Asistencia.user_id == user_id,
        )
        .first()
        is not None
    )
    if not asistio:
        raise AsistenciaError("No podés responder esta encuesta.")

    respuesta = (
        db.query(RespuestaEncuesta)
        .filter(
            RespuestaEncuesta.actividad_id == actividad_id,
            RespuestaEncuesta.estudiante_id == user_id,
        )
        .first()
    )
    return actividad, respuesta


def procesar_envio_encuesta(
        db:Session,
        actividad_id: int,
        user_id:int,
        form_respuestas:list[str],
        form_rating:int,
    ):
    from app.services.credits import resolver_creditos
    actividad = db.get(Actividad, actividad_id)
    if actividad is None:
        raise ActividadNoEncontradaError("La actividad no existe.")
    if not actividad.encuesta_obligatoria:
        raise EncuestaNoRequeridaError()
    
    usuario_asistio = (
        db.query(Asistencia)
        .filter(Asistencia.actividad_id == actividad_id, Asistencia.user_id == user_id)
        .first()
    )
    if not usuario_asistio:
        raise AsistenciaError("No podés responder esta encuesta.")
    
    respuestas = preparar_respuestas(actividad, form_respuestas)
    rating = max(1, min(5, form_rating))
    db.add(
        RespuestaEncuesta(
            actividad_id=actividad_id,
            estudiante_id=user_id,
            rating=rating,
            respuestas=respuestas,
        )
    )
    try:
        db.flush()
    except IntegrityError:
        # Concurrent double-submit: a row was inserted between our check and commit.
        db.rollback()
        row = (
            db.query(RespuestaEncuesta)
            .filter(
                RespuestaEncuesta.actividad_id == actividad_id,
                RespuestaEncuesta.estudiante_id == user_id,
            )
            .first()
        )
        if row is None:
            raise
        row.rating = rating
        row.respuestas = respuestas
    
    puntos_acreditados = resolver_creditos(db, actividad_id, user_id)
    db.commit()
    return puntos_acreditados