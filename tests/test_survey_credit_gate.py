from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from fastapi.testclient import TestClient
from starlette.requests import Request

from app.database import get_db
from app.main import app
from app.models import (
    Asistencia,
    ESTADO_CREDITOS_ACREDITADO,
    ESTADO_CREDITOS_PENDIENTE_ENCUESTA,
    ESTADO_PUBLICADA,
    RespuestaEncuesta,
)
from app.routers.asistencia import checkin_submit
from app.security import hash_password
from app.services import asistencia as services_asistencia
from app.services.credits import accumulated_credits
from app.services.inscripcion import inscribir


def test_checkin_post_redirects_to_survey_when_credits_are_pending(
    db_session, user_factory, actividad_factory
):
    student = user_factory()
    activity = actividad_factory(
        estado=ESTADO_PUBLICADA,
        creditos=3,
        fecha_inicio=datetime.now(timezone.utc) + timedelta(days=2),
    )
    inscribir(db_session, activity.id, student.id)
    activity.fecha_inicio = datetime.now(timezone.utc) + timedelta(minutes=20)
    activity.fecha_fin = activity.fecha_inicio + timedelta(hours=2)
    db_session.commit()
    window = services_asistencia.asegurar_ventana_asistencia(
        db_session, activity.id
    )
    request = Request(
        {
            "type": "http",
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/checkin",
            "raw_path": b"/checkin",
            "query_string": b"",
            "root_path": "",
            "headers": [],
            "client": ("testclient", 50000),
            "server": ("testserver", 80),
            "app": app,
            "session": {},
        }
    )

    response = checkin_submit(
        request, codigo=window.codigo, user=student, db=db_session
    )

    assert response.status_code == 303
    assert urlsplit(response.headers["location"]).path == (
        f"/actividades/{activity.id}/encuesta"
    )
    attendance = db_session.query(Asistencia).one()
    assert attendance.estado_creditos == ESTADO_CREDITOS_PENDIENTE_ENCUESTA
    assert accumulated_credits(db_session, student.id) == 0


def test_manual_attendance_stays_valid_and_survey_submission_awards_credits(
    db_session, user_factory, carrera_factory, actividad_factory
):
    student = user_factory(email="student@example.com")
    student.pw_hash = hash_password("student-password")
    student.carrera_id = carrera_factory().id
    student.debe_cambiar_pw = False
    teacher = user_factory(rol="docente", email="teacher@example.com")
    teacher.pw_hash = hash_password("teacher-password")
    activity = actividad_factory(
        estado=ESTADO_PUBLICADA,
        creditos=4,
        fecha_inicio=datetime.now(timezone.utc) + timedelta(days=2),
    )
    activity.preguntas = {
        "q1": "¿Qué te pareció la actividad?",
        "q2": "¿Qué mejorarías?",
    }
    activity.docentes.append(teacher.docente)
    db_session.commit()
    inscribir(db_session, activity.id, student.id)

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app, follow_redirects=False) as client:
            teacher_login = client.post(
                "/login",
                data={
                    "email": teacher.email,
                    "password": "teacher-password",
                },
            )
            assert teacher_login.status_code == 303
            attendance_response = client.post(
                f"/docente/actividades/{activity.id}/marcar/{student.id}"
            )
            assert attendance_response.status_code == 303
            attendance_page = client.get(attendance_response.headers["location"])
            assert "debe responder la encuesta" in attendance_page.text

            attendance = db_session.query(Asistencia).one()
            assert attendance.estado_creditos == ESTADO_CREDITOS_PENDIENTE_ENCUESTA
            assert accumulated_credits(db_session, student.id) == 0

            client.post("/logout")
            student_login = client.post(
                "/login",
                data={
                    "email": student.email,
                    "password": "student-password",
                },
            )
            assert student_login.status_code == 303
            home_response = client.get("/home")
            assert f"Responder encuesta: {activity.titulo} (4 créditos)" in home_response.text
            assert f'href="/actividades/{activity.id}/encuesta"' in home_response.text
            survey_response = client.post(
                f"/actividades/{activity.id}/encuesta",
                data={
                    "rating": "5",
                    "respuestas": ["Completada", "Nada"],
                },
            )
            answered_form = client.get(
                f"/actividades/{activity.id}/encuesta"
            )
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert survey_response.status_code == 303
    db_session.refresh(attendance)
    saved_response = db_session.query(RespuestaEncuesta).one()
    assert saved_response.rating == 5
    assert saved_response.respuestas == {
        "q1": "Completada",
        "q2": "Nada",
    }
    assert answered_form.status_code == 200
    assert "Completada" in answered_form.text
    assert "Nada" in answered_form.text
    assert attendance.estado_creditos == ESTADO_CREDITOS_ACREDITADO
    assert db_session.query(Asistencia).count() == 1
    assert accumulated_credits(db_session, student.id) == activity.creditos


def test_admin_marks_pending_attendance_revoke_without_redirect_and_student_sees_survey_prompt(
    db_session, user_factory, carrera_factory, actividad_factory
):
    student = user_factory(email="student-admin-attendance@example.com")
    student.pw_hash = hash_password("student-password")
    student.carrera_id = carrera_factory().id
    student.debe_cambiar_pw = False
    admin = user_factory(
        rol="coordinacion", email="admin-attendance@example.com"
    )
    admin.pw_hash = hash_password("admin-password")
    activity = actividad_factory(
        estado=ESTADO_PUBLICADA,
        creditos=3,
        fecha_inicio=datetime.now(timezone.utc) + timedelta(days=2),
    )
    db_session.commit()
    inscribir(db_session, activity.id, student.id)

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app, follow_redirects=False) as client:
            admin_login = client.post(
                "/login",
                data={"email": admin.email, "password": "admin-password"},
            )
            assert admin_login.status_code == 303
            attendance_page = client.get(
                f"/admin/actividades/{activity.id}/asistencia"
            )
            assert attendance_page.status_code == 200
            assert attendance_page.text.count("window.confirm(") == 2
            marked = client.post(
                f"/admin/actividades/{activity.id}/asistencia/{student.id}/marcar"
            )
            assert marked.status_code == 200
            assert "El estudiante debe responder la encuesta" in marked.text
            assert "Presente" in marked.text

            attendance = db_session.query(Asistencia).one()
            assert attendance.estado_creditos == ESTADO_CREDITOS_PENDIENTE_ENCUESTA
            assert accumulated_credits(db_session, student.id) == 0

            client.post("/logout")
            student_login = client.post(
                "/login",
                data={"email": student.email, "password": "student-password"},
            )
            assert student_login.status_code == 303
            home = client.get("/home")
            assert f"Responder encuesta: {activity.titulo} (3 créditos)" in home.text

            client.post("/logout")
            client.post(
                "/login",
                data={"email": admin.email, "password": "admin-password"},
            )
            revoked = client.post(
                f"/admin/actividades/{activity.id}/asistencia/{student.id}/revocar"
            )
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert revoked.status_code == 200
    assert "location" not in revoked.headers
    assert "Asistencia revocada." in revoked.text
    assert "Sin registrar" in revoked.text
    assert db_session.query(Asistencia).count() == 0


def test_revoking_credited_attendance_reverses_credits(
    db_session, actividad_factory, user_factory
):
    student = user_factory()
    activity = actividad_factory(
        estado=ESTADO_PUBLICADA,
        creditos=3,
        encuesta_obligatoria=True,
        fecha_inicio=datetime.now(timezone.utc) + timedelta(days=2),
    )
    db_session.add(
        Asistencia(
            actividad_id=activity.id,
            user_id=student.id,
            validated_by=student.id,
            estado_creditos=ESTADO_CREDITOS_ACREDITADO,
        )
    )
    db_session.add(
        RespuestaEncuesta(
            actividad_id=activity.id,
            estudiante_id=student.id,
            respuestas={"q1": "Completada"},
            rating=5,
        )
    )
    student.estudiante.creditos_acreditados = activity.creditos
    db_session.commit()

    assert services_asistencia.revoke_present(
        db_session, activity.id, student.id
    )

    assert db_session.query(Asistencia).count() == 0
    assert accumulated_credits(db_session, student.id) == 0


def test_teacher_close_link_closes_window_without_login(
    db_session, actividad_factory, monkeypatch
):
    activity = actividad_factory(
        estado=ESTADO_PUBLICADA,
        fecha_inicio=datetime.now(timezone.utc) + timedelta(days=2),
    )
    window = services_asistencia.asegurar_ventana_asistencia(
        db_session, activity.id
    )

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app, follow_redirects=False) as client:
            link = f"/docente/asistencia/cerrar/{window.codigo_cierre}"
            page = client.get(link)
            assert page.status_code == 200
            assert "solo se puede cerrar desde el inicio" in page.text
            assert "CERRAR PERÍODO DE ASISTENCIA" not in page.text

            early_response = client.post(link)
            assert early_response.status_code == 200
            assert "solo se puede cerrar desde el inicio" in early_response.text
            db_session.refresh(window)
            assert not window.cerrada_manualmente

            start = activity.fecha_inicio
            if start.tzinfo is None:
                start = start.replace(tzinfo=timezone.utc)
            monkeypatch.setattr(
                services_asistencia,
                "_now",
                lambda: start,
            )
            page = client.get(link)
            assert "CERRAR PERÍODO DE ASISTENCIA" in page.text
            response = client.post(link)
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 200
    assert "location" not in response.headers
    assert "Período de asistencia cerrado." in response.text
    db_session.refresh(window)
    assert window.cerrada_manualmente
