import smtplib
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.services import mailing
from app.models import (
    Actividad,
    Carrera,
    MOTIVOS_EMAIL,
    ESTADO_BORRADOR,
    Docente,
    CatalogoMotivoEmail,
    Estudiante,
    Persona,
    TipoCarrera,
    User,
)


@pytest.fixture(autouse=True)
def bloquear_smtp_real(monkeypatch):
    def rechazar_conexion(*args, **kwargs):
        pytest.fail(
            "El test intentó abrir una conexión SMTP real; simulá el envío."
        )

    monkeypatch.setattr(smtplib, "SMTP", rechazar_conexion)
    monkeypatch.setattr(smtplib, "SMTP_SSL", rechazar_conexion)
    monkeypatch.setattr(
        mailing,
        "_get_gmail_service",
        lambda: pytest.fail(
            "El test intentó usar Gmail API real; simulá el envío."
        ),
    )


@pytest.fixture
def db_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        session.add_all(
            [
                TipoCarrera(id=1, nombre="Grado"),
                TipoCarrera(id=2, nombre="Posgrado"),
                *[
                    CatalogoMotivoEmail(codigo=code.value, descripcion=label)
                    for code, label in MOTIVOS_EMAIL.items()
                ],
            ]
        )
        session.commit()
        yield session

    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def user_factory(db_session):
    counter = 0

    def create_user(*, rol="estudiante", email=None):
        nonlocal counter
        counter += 1
        persona = Persona(
            email=email or f"user-{counter}@example.com",
            nombre=f"Nombre {counter}",
            apellido="Prueba",
        )
        user = User(
            persona=persona,
            pw_hash="test-hash",
            rol=rol,
            estudiante=Estudiante() if rol == "estudiante" else None,
        )
        if rol == "docente":
            persona.docente = Docente()
        db_session.add(user)
        db_session.commit()
        db_session.refresh(user)
        return user

    return create_user


@pytest.fixture
def carrera_factory(db_session):
    def create_carrera(nombre="Arquitectura", tipo_id=1, creditos_requeridos=10):
        carrera = Carrera(
            nombre=nombre,
            tipo_id=tipo_id,
            creditos_requeridos=creditos_requeridos,
        )
        db_session.add(carrera)
        db_session.commit()
        db_session.refresh(carrera)
        return carrera

    return create_carrera


@pytest.fixture
def actividad_factory(db_session):
    counter = 0

    def create_actividad(
        *,
        titulo=None,
        fecha_inicio=None,
        estado=ESTADO_BORRADOR,
        creditos=2,
        cupo_max=30,
        tipo="presencial",
        carreras=None,
        encuesta_obligatoria=True,
        preguntas=None,
    ):
        nonlocal counter
        counter += 1
        fecha_inicio = fecha_inicio or datetime.now(timezone.utc) + timedelta(days=counter)
        actividad = Actividad(
            titulo=titulo or f"Actividad {counter}",
            descripcion="Descripción de prueba",
            tipo=tipo,
            fecha_inicio=fecha_inicio,
            fecha_fin=fecha_inicio + timedelta(hours=2),
            lugar="Campus Miguelete",
            creditos=creditos,
            cupo_max=cupo_max,
            estado=estado,
            encuesta_obligatoria=encuesta_obligatoria,
            preguntas=preguntas
            if preguntas is not None
            else {"q1": "¿Qué te pareció la actividad?"},
        )
        if carreras:
            actividad.carreras_asociadas.extend(carreras)
        db_session.add(actividad)
        db_session.commit()
        db_session.refresh(actividad)
        return actividad

    return create_actividad