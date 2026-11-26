from datetime import datetime, timedelta, timezone
from typing import Callable

from pytest import MonkeyPatch
from sqlalchemy.orm import Session

from app import scheduler
from app.models import (
    Actividad,
    ESTADO_PUBLICADA,
    Inscripcion,
    Mensaje,
    MotivoEmail,
    Notification,
    ROL_COORDINACION,
)
from app.services.parsing import ARGENTINA_TIMEZONE
from tests.conftest import create_actividad, create_user


def test_notification_is_sent_at_baja_margin_with_preview_link(
    db_session: Session, user_factory: Callable[..., User], actividad_factory: Callable[..., Actividad], monkeypatch: MonkeyPatch
) -> None:
    coordinador = user_factory(rol=ROL_COORDINACION)
    estudiantes = [user_factory(), user_factory()]
    ahora = datetime(2026, 11, 26, 9, tzinfo=timezone.utc)
    actividad = actividad_factory(
        titulo="Encuentro de prueba",
        fecha_inicio=ahora + timedelta(hours=24),
        estado=ESTADO_PUBLICADA,
        cupo_max=10,
    )
    db_session.add_all(
        Inscripcion(actividad_id=actividad.id, user_id=estudiante.id)
        for estudiante in estudiantes
    )
    db_session.commit()
    monkeypatch.setattr(scheduler.settings, "MARGEN_BAJA_HORAS", 24)
    monkeypatch.setattr(
        scheduler,
        "SessionLocal",
        lambda: Session(bind=db_session.get_bind(), expire_on_commit=False),
    )

    scheduler.notificar_actividades_cerca_de_inicio(ahora)
    scheduler.notificar_actividades_cerca_de_inicio(ahora + timedelta(minutes=5))

    db_session.expire_all()
    notificacion = db_session.query(Notification).one()
    actividad_actualizada = db_session.get(Actividad, actividad.id)
    assert "Asistirán 2 de 10 alumnos" in notificacion.mensaje
    assert notificacion.enlace == f"/admin/actividades/{actividad.id}/preview"
    assert notificacion.texto_enlace == "ver detalles de la actividad"
    assert actividad_actualizada.aviso_margen_baja_enviado is True


def test_reminder_sends_notification_and_email_at_configured_horizon(
    db_session, user_factory, actividad_factory, monkeypatch
):
    estudiantes = [user_factory(), user_factory()]
    ahora = datetime(2026, 11, 26, 9, tzinfo=timezone.utc)
    actividad = actividad_factory(
        titulo="Encuentro de prueba",
        fecha_inicio=ahora + timedelta(hours=49),
        estado=ESTADO_PUBLICADA,
    )
    db_session.add_all(
        Inscripcion(actividad_id=actividad.id, user_id=estudiante.id)
        for estudiante in estudiantes
    )
    db_session.commit()
    monkeypatch.setattr(scheduler.settings, "RECORDATORIO_ACTIVIDAD_HORAS", 48)
    monkeypatch.setattr(scheduler.settings, "MARGEN_BAJA_HORAS", 24)
    monkeypatch.setattr(
        scheduler,
        "SessionLocal",
        lambda: Session(bind=db_session.get_bind(), expire_on_commit=False),
    )
    correos = []
    monkeypatch.setattr(
        scheduler,
        "send_email",
        lambda destinatario, asunto, cuerpo, *, motivo: correos.append(
            (destinatario, asunto, cuerpo, motivo)
        )
        or True,
    )

    scheduler.send_reminders(ahora)
    assert correos == []

    scheduler.send_reminders(ahora + timedelta(hours=1))
    scheduler.send_reminders(ahora + timedelta(hours=2))

    db_session.expire_all()
    notificaciones = db_session.query(Notification).all()
    assert len(notificaciones) == 2
    assert len(correos) == 2
    assert {correo[0] for correo in correos} == {
        estudiante.email for estudiante in estudiantes
    }
    assert all(
        "Te quedan aproximadamente 24 horas para darte de baja sin penalización."
        in notificacion.mensaje
        for notificacion in notificaciones
    )
    assert all(
        correo[1] == "Recordatorio de actividad"
        and "Te quedan aproximadamente 24 horas para darte de baja sin penalización."
        in correo[2]
        and correo[3] == MotivoEmail.RECORDATORIO_ACTIVIDAD
        for correo in correos
    )
    assert all(
        db_session.get(Inscripcion, inscripcion.id).reminded
        for inscripcion in db_session.query(Inscripcion).all()
    )


def test_reminder_respects_individual_notification_channel_preferences(
    db_session, user_factory, actividad_factory, monkeypatch
):
    solo_email = user_factory(email="solo-email@example.com")
    solo_email.recibir_notificaciones_recordatorio_actividad = False
    solo_app = user_factory(email="solo-app@example.com")
    solo_app.recibir_emails_recordatorio_actividad = False
    ahora = datetime(2026, 11, 26, 9, tzinfo=timezone.utc)
    actividad = actividad_factory(
        fecha_inicio=ahora + timedelta(hours=48),
        estado=ESTADO_PUBLICADA,
    )
    db_session.add_all(
        [
            Inscripcion(actividad_id=actividad.id, user_id=solo_email.id),
            Inscripcion(actividad_id=actividad.id, user_id=solo_app.id),
        ]
    )
    db_session.commit()
    monkeypatch.setattr(scheduler.settings, "RECORDATORIO_ACTIVIDAD_HORAS", 48)
    monkeypatch.setattr(scheduler.settings, "MARGEN_BAJA_HORAS", 24)
    monkeypatch.setattr(
        scheduler,
        "SessionLocal",
        lambda: Session(bind=db_session.get_bind(), expire_on_commit=False),
    )
    correos = []
    monkeypatch.setattr(
        scheduler,
        "send_email",
        lambda destinatario, asunto, cuerpo, *, motivo: correos.append(destinatario)
        or True,
    )

    scheduler.send_reminders(ahora)

    db_session.expire_all()
    notificacion = db_session.query(Notification).one()
    assert notificacion.user_id == solo_app.id
    assert correos == ["solo-email@example.com"]


def test_next_summary_close_uses_configured_hour_and_interval(monkeypatch):
    monkeypatch.setattr(scheduler.settings, "CONSULTAS_RESUMEN_INTERVALO_DIAS", 1)
    monkeypatch.setattr(scheduler.settings, "CONSULTAS_RESUMEN_HORA_CIERRE", 6)
    ahora = datetime(2026, 11, 26, 8, tzinfo=ARGENTINA_TIMEZONE)

    assert scheduler._proximo_cierre_resumen_consultas(ahora) == datetime(
        2026, 11, 27, 6, tzinfo=ARGENTINA_TIMEZONE
    )


def test_summary_emails_consultas_from_period_to_coordination(
    db_session, user_factory, actividad_factory, monkeypatch
):
    coordinador = user_factory(
        rol=ROL_COORDINACION,
        email="coordinacion@example.com",
    )
    estudiante = user_factory(email="estudiante@example.com")
    fin_periodo = datetime(2026, 11, 26, 9, tzinfo=timezone.utc)
    consulta = Mensaje(
        remitente_id=estudiante.id,
        destinatario_id=coordinador.id,
        asunto="Inscripción",
        cuerpo="¿Cómo me inscribo?",
        created_at=fin_periodo - timedelta(hours=2),
    )
    consulta_anterior = Mensaje(
        remitente_id=estudiante.id,
        destinatario_id=coordinador.id,
        asunto="Consulta anterior",
        cuerpo="Fuera del período",
        created_at=fin_periodo - timedelta(days=2),
        resumen_enviado=True,
    )
    docente = user_factory(rol="docente", email="docente@example.com")
    actividad = actividad_factory(
        titulo="Taller diario",
        fecha_inicio=fin_periodo + timedelta(hours=4),
        estado=ESTADO_PUBLICADA,
        cupo_max=20,
    )
    actividad.lugar = "Campus Miguelete"
    actividad.docentes.append(docente.docente)
    estudiantes = [user_factory(), user_factory()]
    db_session.add_all(
        [
            consulta,
            consulta_anterior,
            *[
                Inscripcion(actividad_id=actividad.id, user_id=alumno.id)
                for alumno in estudiantes
            ],
        ]
    )
    db_session.commit()

    monkeypatch.setattr(
        scheduler,
        "SessionLocal",
        lambda: Session(bind=db_session.get_bind(), expire_on_commit=False),
    )
    monkeypatch.setattr(scheduler.settings, "PUBLIC_BASE_URL", "https://habitar.example")
    correos = []

    def capturar_correo(destinatario, asunto, cuerpo, *, motivo, html_body=None):
        correos.append((destinatario, asunto, cuerpo, motivo, html_body))
        return True

    monkeypatch.setattr(scheduler, "send_email", capturar_correo)

    scheduler.enviar_resumen_consultas(fin_periodo)

    assert len(correos) == 1
    destinatario, asunto, cuerpo, motivo, html_body = correos[0]
    assert destinatario == coordinador.email
    assert asunto == "Resumen de consultas recibidas"
    assert "https://habitar.example/notificaciones?tab=mensajes" in cuerpo
    assert "Nombre: Nombre 2" in cuerpo
    assert "Apellido: Prueba" in cuerpo
    assert "Mail: estudiante@example.com" in cuerpo
    assert "Asunto: Inscripción" in cuerpo
    assert "¿Cómo me inscribo?" in cuerpo
    assert "Consulta anterior" not in cuerpo
    assert "---- Actividades del día ----" in cuerpo
    assert "Taller diario" in cuerpo
    assert "Cierre de inscripción: 09:00" in cuerpo
    assert "Inicio: 10:00" in cuerpo
    assert "Fin: 12:00" in cuerpo
    assert "Docentes a cargo: Nombre 3 Prueba" in cuerpo
    assert "Inscriptos: 2/20" in cuerpo
    assert (
        f"ver detalles de la actividad: https://habitar.example/admin/actividades/"
        f"{actividad.id}/preview"
    ) in cuerpo
    assert f">ver detalles de la actividad</a>" in html_body
    assert motivo == MotivoEmail.RESUMEN_CONSULTAS
    db_session.expire_all()
    assert db_session.get(Mensaje, consulta.id).resumen_enviado is True


def test_summary_does_not_send_email_without_consultas(
    db_session, user_factory, monkeypatch
):
    user_factory(rol=ROL_COORDINACION, email="coordinacion@example.com")
    monkeypatch.setattr(
        scheduler,
        "SessionLocal",
        lambda: Session(bind=db_session.get_bind(), expire_on_commit=False),
    )
    correos = []
    monkeypatch.setattr(
        scheduler,
        "send_email",
        lambda *args, **kwargs: correos.append((args, kwargs)) or True,
    )

    scheduler.enviar_resumen_consultas(
        datetime(2026, 11, 26, 9, tzinfo=timezone.utc)
    )

    assert correos == []


def test_summary_retries_consultas_after_email_failure(
    db_session, user_factory, monkeypatch
):
    coordinador = user_factory(
        rol=ROL_COORDINACION,
        email="coordinacion@example.com",
    )
    estudiante = user_factory(email="estudiante@example.com")
    fin_periodo = datetime(2026, 11, 26, 9, tzinfo=timezone.utc)
    consulta = Mensaje(
        remitente_id=estudiante.id,
        destinatario_id=coordinador.id,
        asunto="Inscripción",
        cuerpo="¿Cómo me inscribo?",
        created_at=fin_periodo - timedelta(days=2),
    )
    db_session.add(consulta)
    db_session.commit()
    monkeypatch.setattr(
        scheduler,
        "SessionLocal",
        lambda: Session(bind=db_session.get_bind(), expire_on_commit=False),
    )
    correos = []
    monkeypatch.setattr(
        scheduler,
        "send_email",
        lambda *args, **kwargs: correos.append((args, kwargs)) or False,
    )

    scheduler.enviar_resumen_consultas(fin_periodo)

    db_session.expire_all()
    assert db_session.get(Mensaje, consulta.id).resumen_enviado is False
    monkeypatch.setattr(
        scheduler,
        "send_email",
        lambda *args, **kwargs: correos.append((args, kwargs)) or True,
    )

    scheduler.enviar_resumen_consultas(fin_periodo + timedelta(days=1))

    db_session.expire_all()
    assert db_session.get(Mensaje, consulta.id).resumen_enviado is True
    assert len(correos) == 2
