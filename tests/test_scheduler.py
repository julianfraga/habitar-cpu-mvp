from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app import scheduler
from app.models import Mensaje, MotivoEmail, ROL_COORDINACION
from app.services.parsing import ARGENTINA_TIMEZONE


def test_next_summary_close_uses_configured_hour_and_interval(monkeypatch):
    monkeypatch.setattr(scheduler.settings, "CONSULTAS_RESUMEN_INTERVALO_DIAS", 1)
    monkeypatch.setattr(scheduler.settings, "CONSULTAS_RESUMEN_HORA_CIERRE", 6)
    ahora = datetime(2026, 11, 26, 8, tzinfo=ARGENTINA_TIMEZONE)

    assert scheduler._proximo_cierre_resumen_consultas(ahora) == datetime(
        2026, 11, 27, 6, tzinfo=ARGENTINA_TIMEZONE
    )


def test_summary_emails_consultas_from_period_to_coordination(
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
    db_session.add_all([consulta, consulta_anterior])
    db_session.commit()

    monkeypatch.setattr(
        scheduler,
        "SessionLocal",
        lambda: Session(bind=db_session.get_bind(), expire_on_commit=False),
    )
    monkeypatch.setattr(scheduler.settings, "PUBLIC_BASE_URL", "https://habitar.example")
    correos = []

    def capturar_correo(destinatario, asunto, cuerpo, *, motivo):
        correos.append((destinatario, asunto, cuerpo, motivo))
        return True

    monkeypatch.setattr(scheduler, "send_email", capturar_correo)

    scheduler.enviar_resumen_consultas(fin_periodo)

    assert len(correos) == 1
    destinatario, asunto, cuerpo, motivo = correos[0]
    assert destinatario == coordinador.email
    assert asunto == "Resumen de consultas recibidas"
    assert "https://habitar.example/notificaciones?tab=mensajes" in cuerpo
    assert "Nombre: Nombre 2" in cuerpo
    assert "Apellido: Prueba" in cuerpo
    assert "Mail: estudiante@example.com" in cuerpo
    assert "Asunto: Inscripción" in cuerpo
    assert "¿Cómo me inscribo?" in cuerpo
    assert "Consulta anterior" not in cuerpo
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
