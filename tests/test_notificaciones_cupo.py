from datetime import datetime, timedelta, timezone

from app.config import settings
from app.models import (
    ESTADO_PUBLICADA,
    INSCRIPCION_ALTA,
    Inscripcion,
    Notification,
    SuscripcionCupo,
)
from app.services import notificaciones_cupo
from app.services.inscripcion import unenroll


def test_unenroll_notifies_all_subscribers_and_respects_email_preference(
    db_session, actividad_factory, user_factory, monkeypatch
):
    monkeypatch.setattr(settings, "CIERRE_INSCRIPCIONES_HORAS", 1)
    now = datetime.now(timezone.utc)
    actividad = actividad_factory(
        estado=ESTADO_PUBLICADA,
        cupo_max=1,
        fecha_inicio=now + timedelta(days=5),
    )
    estudiante_baja = user_factory(email="baja@example.com")
    estudiante_email = user_factory(email="correo@example.com")
    estudiante_solo_app = user_factory(email="solo-app@example.com")
    estudiante_solo_app.recibir_emails_cupo_liberado = False
    db_session.add_all(
        [
            Inscripcion(
                actividad_id=actividad.id,
                user_id=estudiante_baja.id,
                estado=INSCRIPCION_ALTA,
            ),
            SuscripcionCupo(
                actividad_id=actividad.id,
                user_id=estudiante_email.id,
            ),
            SuscripcionCupo(
                actividad_id=actividad.id,
                user_id=estudiante_solo_app.id,
            ),
        ]
    )
    db_session.commit()
    enviados = []
    monkeypatch.setattr(
        notificaciones_cupo,
        "send_email",
        lambda to, subject, body, *, motivo: enviados.append(
            (to, subject, body, motivo)
        )
        or True,
    )

    unenroll(db_session, actividad.id, estudiante_baja.id, now=now)

    avisos = db_session.query(Notification).order_by(Notification.user_id).all()
    suscripciones = (
        db_session.query(SuscripcionCupo)
        .order_by(SuscripcionCupo.user_id)
        .all()
    )
    assert {aviso.user_id for aviso in avisos} == {
        estudiante_email.id,
        estudiante_solo_app.id,
    }
    assert all(not suscripcion.activo for suscripcion in suscripciones)
    assert len(enviados) == 1
    assert enviados[0][0] == estudiante_email.email
    assert "Ya podés inscribirte" in enviados[0][2]


def test_unenroll_does_not_notify_when_registration_is_closed(
    db_session, actividad_factory, user_factory, monkeypatch
):
    monkeypatch.setattr(settings, "MARGEN_BAJA_HORAS", 0)
    monkeypatch.setattr(settings, "CIERRE_INSCRIPCIONES_HORAS", 2)
    now = datetime.now(timezone.utc)
    actividad = actividad_factory(
        estado=ESTADO_PUBLICADA,
        cupo_max=1,
        fecha_inicio=now + timedelta(hours=1),
    )
    estudiante_baja = user_factory()
    suscripto = user_factory()
    db_session.add_all(
        [
            Inscripcion(
                actividad_id=actividad.id,
                user_id=estudiante_baja.id,
                estado=INSCRIPCION_ALTA,
            ),
            SuscripcionCupo(
                actividad_id=actividad.id,
                user_id=suscripto.id,
            ),
        ]
    )
    db_session.commit()
    enviados = []
    monkeypatch.setattr(
        notificaciones_cupo,
        "send_email",
        lambda *args, **kwargs: enviados.append((args, kwargs)),
    )

    unenroll(db_session, actividad.id, estudiante_baja.id, now=now)

    suscripcion = db_session.query(SuscripcionCupo).one()
    assert suscripcion.activo is True
    assert db_session.query(Notification).count() == 0
    assert enviados == []
