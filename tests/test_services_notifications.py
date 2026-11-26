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


def test_notify_sends_email_only_when_subject_is_provided(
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

    notifications.notify(
        db_session,
        user,
        "Recordatorio",
        email_subject="Actividad próxima",
        motivo_correo=MotivoEmail.RECORDATORIO_ACTIVIDAD,
    )
    db_session.commit()

    assert sent == [
        (
            "ana@example.com",
            "Actividad próxima",
            "Recordatorio",
            MotivoEmail.RECORDATORIO_ACTIVIDAD,
        )
    ]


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