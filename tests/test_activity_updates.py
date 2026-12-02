from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.models import (
    ESTADO_PUBLICADA,
    Inscripcion,
    MotivoEmail,
    SuscripcionCupo,
)
from app.services import activity_updates
from app.services.actividades import ActividadContext


def test_actualizar_actividad_notifica_campos_modificados_a_inscriptos(
    db_session, actividad_factory, carrera_factory, user_factory, monkeypatch
):
    ahora = datetime(2030, 1, 1, 12, 0, tzinfo=timezone.utc)
    actividad = actividad_factory(
        fecha_inicio=ahora + timedelta(days=180),
        estado=ESTADO_PUBLICADA,
        tipo="presencial",
        carreras=[carrera_factory()],
        creditos=2,
    )
    estudiante = user_factory(email="estudiante@example.com")
    db_session.add(
        Inscripcion(actividad_id=actividad.id, user_id=estudiante.id)
    )
    db_session.commit()

    inicio_nuevo = actividad.fecha_inicio + timedelta(days=1, hours=1)
    contexto = ActividadContext(
        titulo=actividad.titulo,
        descripcion=actividad.descripcion,
        tipo="virtual",
        fecha_inicio=inicio_nuevo,
        fecha_fin=inicio_nuevo + timedelta(hours=3),
        lugar="Virtual",
        docentes=list(actividad.docentes),
        creditos=Decimal("3.5"),
        cupo_max=actividad.cupo_max,
        encuesta_obligatoria=actividad.encuesta_obligatoria,
        preguntas=actividad.preguntas,
        carreras_asociadas=list(actividad.carreras_asociadas),
    )
    avisos = []

    def capturar_avisos(db, destinatarios, **opciones):
        avisos.extend(
            (usuario.email, mensaje_app, mensaje_email)
            for usuario, mensaje_app, mensaje_email in destinatarios()
        )
        avisos.append(opciones)

    monkeypatch.setattr(
        activity_updates.notifications, "notify_many_best_effort", capturar_avisos
    )

    activity_updates.actualizar_actividad(
        db_session, actividad, contexto, created_by=None, now=ahora
    )

    assert len(avisos) == 2
    correo, mensaje_app, mensaje_email = avisos[0]
    opciones = avisos[1]
    assert correo == "estudiante@example.com"
    assert mensaje_app == mensaje_email
    assert opciones["email_subject"] == "Cambios en una actividad inscripta"
    assert opciones["motivo_correo"] == MotivoEmail.ACTIVIDAD_ACTUALIZADA
    assert "Horario de inicio:" in mensaje_app
    assert "Horario de finalización:" in mensaje_app
    assert "Duración: 02:00 → 03:00" in mensaje_app
    assert "Lugar: Campus Miguelete → Virtual" in mensaje_app
    assert "Créditos otorgados: 2 → 3.5" in mensaje_app
    assert "Modalidad: Presencial → Virtual" in mensaje_app


def test_actualizar_actividad_no_notifica_cambios_no_relevantes(
    db_session, actividad_factory, carrera_factory, monkeypatch
):
    ahora = datetime(2030, 1, 1, 12, 0, tzinfo=timezone.utc)
    actividad = actividad_factory(
        fecha_inicio=ahora + timedelta(days=180),
        estado=ESTADO_PUBLICADA,
        carreras=[carrera_factory()],
    )
    contexto = ActividadContext(
        titulo="Título actualizado",
        descripcion=actividad.descripcion,
        tipo=actividad.tipo,
        fecha_inicio=actividad.fecha_inicio,
        fecha_fin=actividad.fecha_fin,
        lugar=actividad.lugar,
        docentes=list(actividad.docentes),
        creditos=actividad.creditos,
        cupo_max=actividad.cupo_max,
        encuesta_obligatoria=actividad.encuesta_obligatoria,
        preguntas=actividad.preguntas,
        carreras_asociadas=list(actividad.carreras_asociadas),
    )
    llamadas = []
    monkeypatch.setattr(
        activity_updates.notifications,
        "notify_many_best_effort",
        lambda *args, **kwargs: llamadas.append((args, kwargs)),
    )

    activity_updates.actualizar_actividad(
        db_session, actividad, contexto, created_by=None, now=ahora
    )

    assert llamadas == []


def test_aumento_de_cupo_notifica_si_actividad_estaba_llena(
    db_session, actividad_factory, user_factory, monkeypatch
):
    ahora = datetime.now(timezone.utc)
    actividad = actividad_factory(
        fecha_inicio=ahora
        + timedelta(
            hours=2
            * max(
                activity_updates.settings.MARGEN_BAJA_HORAS,
                activity_updates.settings.CIERRE_INSCRIPCIONES_HORAS,
            )
            + 24
        ),
        estado=ESTADO_PUBLICADA,
        cupo_max=1,
    )
    estudiante = user_factory()
    db_session.add_all(
        [
            Inscripcion(actividad_id=actividad.id, user_id=estudiante.id),
            SuscripcionCupo(actividad_id=actividad.id, user_id=user_factory().id),
        ]
    )
    db_session.commit()
    contexto = ActividadContext(
        titulo=actividad.titulo,
        descripcion=actividad.descripcion,
        tipo=actividad.tipo,
        fecha_inicio=actividad.fecha_inicio,
        fecha_fin=actividad.fecha_fin,
        lugar=actividad.lugar,
        docentes=list(actividad.docentes),
        creditos=actividad.creditos,
        cupo_max=2,
        encuesta_obligatoria=actividad.encuesta_obligatoria,
        preguntas=actividad.preguntas,
        carreras_asociadas=list(actividad.carreras_asociadas),
    )
    avisos = []
    monkeypatch.setattr(
        activity_updates.notificaciones_cupo,
        "notificar_cupo_liberado",
        lambda db, actividad_id: avisos.append((db, actividad_id)),
    )

    activity_updates.actualizar_actividad(
        db_session, actividad, contexto, created_by=estudiante.id, now=ahora
    )

    assert avisos == [(db_session, actividad.id)]
