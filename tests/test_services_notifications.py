from app.models import MotivoEmail, Notification
from app.services import notifications


def test_notify_creates_unread_in_app_notification(db_session, user_factory):
    user = user_factory()

    notifications.notify(db_session, user, "Actividad publicada")
    db_session.commit()

    notification = db_session.query(Notification).one()
    assert notification.user_id == user.id
    assert notification.mensaje == "Actividad publicada"
    assert notification.leido is False


def test_notify_many_sends_separate_notification_and_email_messages(
    db_session, user_factory, monkeypatch
):
    user = user_factory(email="ana@example.com")
    sent = []
    monkeypatch.setattr(
        notifications,
        "send_email",
        lambda to, subject, body, *, motivo: sent.append(
            (to, subject, body, motivo)
        ),
    )

    notifications.notify_many_best_effort(
        db_session,
        lambda: [(user, "Aviso corto", "Correo con más detalle")],
        email_subject="Actividad próxima",
        motivo_correo=MotivoEmail.RECORDATORIO_ACTIVIDAD,
        context="prueba de mensajes separados",
    )

    assert sent == [
        (
            "ana@example.com",
            "Actividad próxima",
            "Correo con más detalle",
            MotivoEmail.RECORDATORIO_ACTIVIDAD,
        )
    ]
    notification = db_session.query(Notification).one()
    assert notification.mensaje == "Aviso corto"


def test_notify_many_keeps_notification_when_email_fails(
    db_session, user_factory, monkeypatch
):
    user = user_factory(email="ana@example.com")

    def fail_email(*_args, **_kwargs):
        raise RuntimeError("email unavailable")

    monkeypatch.setattr(notifications, "send_email", fail_email)
    notifications.notify_many_best_effort(
        db_session,
        lambda: [(user, "Aviso corto", "Correo largo")],
        email_subject="Actividad próxima",
        motivo_correo=MotivoEmail.RECORDATORIO_ACTIVIDAD,
        context="prueba de fallo de correo",
    )

    notification = db_session.query(Notification).one()
    assert notification.mensaje == "Aviso corto"


def test_notify_respects_confirmation_notification_and_email_preferences(
    db_session, user_factory, monkeypatch
):
    email_only = user_factory(email="solo-email@example.com")
    email_only.recibir_notificaciones_confirmacion_inscripcion = False
    app_only = user_factory(email="solo-app@example.com")
    app_only.recibir_emails_confirmacion_inscripcion = False
    sent = []
    monkeypatch.setattr(
        notifications,
        "send_email",
        lambda to, subject, body, *, motivo: sent.append((to, subject, body, motivo)),
    )

    notifications.notify_many_best_effort(
        db_session,
        lambda: [
            (email_only, "Aviso corto", "Correo largo"),
            (app_only, "Aviso corto", "Correo largo"),
        ],
        email_subject="Confirmación de inscripción",
        motivo_correo=MotivoEmail.CONFIRMACION_INSCRIPCION,
        context="prueba de preferencias",
    )

    assert [
        notification.user_id
        for notification in db_session.query(Notification).all()
    ] == [app_only.id]
    assert [correo[0] for correo in sent] == ["solo-email@example.com"]
    assert db_session.query(Notification).one().mensaje == "Aviso corto"
    assert sent[0][2] == "Correo largo"


def test_unread_count_excludes_read_notifications(db_session, user_factory):
    user = user_factory()
    db_session.add_all(
        [
            Notification(user_id=user.id, mensaje="No leída"),
            Notification(user_id=user.id, mensaje="Leída", leido=True),
        ]
    )
    db_session.commit()

    assert notifications.unread_count(db_session, user.id) == 1


def test_notification_listing_and_read_transition_are_user_scoped(
    db_session, user_factory
):
    user = user_factory()
    other_user = user_factory()
    db_session.add_all(
        [
            Notification(user_id=user.id, mensaje="Primera"),
            Notification(user_id=user.id, mensaje="Segunda"),
            Notification(user_id=other_user.id, mensaje="Otra"),
        ]
    )
    db_session.commit()

    listed = notifications.list_for_user(db_session, user.id)
    assert {item.mensaje for item in listed} == {"Primera", "Segunda"}
    assert notifications.unread_notifications_count(db_session, user.id) == 2
    assert notifications.mark_notifications_read(db_session, user.id) == 2
    assert notifications.unread_notifications_count(db_session, user.id) == 0