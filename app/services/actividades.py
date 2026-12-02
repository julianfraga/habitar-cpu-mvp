"""Actividad catalogue service (E-02 discovery, E-08 admin CRUD)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.schemas.forms import ActividadForm
from app.config import settings
from app.models import (
    Actividad,
    Docente,
    ESTADO_CANCELADA,
    ESTADO_BORRADOR,
    ESTADO_PUBLICADA,
    Inscripcion,
    INSCRIPCION_ALTA,
    INSCRIPCION_BAJA,
    Carrera,
    Persona,
    RespuestaEncuesta,
)
from app.models.enums import TODAS_LAS_CARRERAS_STRING
from app.services.parsing import (
    formatear_duracion,
    parse_intervalo_tiempo,
    to_local_datetime,
    to_utc_datetime,
)
from .carreras import get_carreras_desde_dropdown


@dataclass(frozen=True)
class DocentesInput:
    ids: list[int]
    nombres: list[str]
    apellidos: list[str]
    emails: list[str]


@dataclass(frozen=True)
class ActividadContext:
    titulo: str
    descripcion: str
    tipo: str
    fecha_inicio: datetime
    fecha_fin: datetime
    lugar: str
    docentes: list[Docente]
    creditos: Decimal
    cupo_max: int
    encuesta_obligatoria: bool
    preguntas: dict[str, str]
    carreras_asociadas: list[Carrera]


def clasificar_cambio_fecha(
    actividad: Actividad,
    fecha_nueva: datetime,
    *,
    fecha_modificacion: datetime | None = None,
) -> str:
    fecha_vieja = to_utc_datetime(actividad.fecha_inicio)
    fecha_nueva_utc = to_utc_datetime(fecha_nueva)
    modificada = fecha_modificacion or datetime.now(timezone.utc)
    if modificada.tzinfo is None:
        modificada = modificada.replace(tzinfo=timezone.utc)
    else:
        modificada = modificada.astimezone(timezone.utc)

    if fecha_nueva_utc == fecha_vieja:
        return "sin_cambio"
    if modificada <= fecha_vieja - timedelta(
        days=settings.UMBRAL_ANTICIPACION_REPROGRAMACION_DIAS
    ):
        return "edicion_estandar"
    if fecha_nueva_utc >= fecha_vieja + timedelta(
        hours=settings.UMBRAL_REPROGRAMACION_HORAS
    ):
        return "cancelar_republicar"
    return "reprogramacion"


def actividad_form_data(form: ActividadForm) -> dict[str, object]:
    data = form.model_dump()
    data["docentes_ids"] = [str(docente_id) for docente_id in form.docentes_ids]
    return data


def actividad_edit_form_data(actividad: Actividad) -> dict[str, object]:
    return {
        "titulo": actividad.titulo,
        "descripcion": actividad.descripcion,
        "tipo": actividad.tipo,
        "fecha_inicio": to_local_datetime(actividad.fecha_inicio).strftime(
            "%Y-%m-%dT%H:%M"
        ),
        "fecha_fin": to_local_datetime(actividad.fecha_fin).strftime(
            "%Y-%m-%dT%H:%M"
        ),
        "duracion": formatear_duracion(
            actividad.fecha_inicio, actividad.fecha_fin
        ),
        "modo_finalizacion": "fecha_fin",
        "lugar": actividad.lugar,
        "docentes_ids": [str(docente.id) for docente in actividad.docentes],
        "docentes_nombres": [],
        "docentes_apellidos": [],
        "docentes_emails": [],
        "creditos": str(actividad.creditos),
        "cupo_max": actividad.cupo_max,
        "encuesta_obligatoria": actividad.encuesta_obligatoria,
        "preguntas": [
            actividad.preguntas[key]
            for key in sorted(actividad.preguntas, key=lambda value: int(value[1:]))
        ],
        "carreras_asociadas": [
            str(carrera.id) for carrera in actividad.carreras_asociadas
        ],
    }


def crear_contexto_actividad(
    form: ActividadForm,
    db: Session,
    actividad: Actividad | None = None,
) -> ActividadContext:
    if form.cupo_max < 1:
        raise ValueError("El cupo máximo debe ser al menos 1.")
    if form.tipo not in {"presencial", "virtual"}:
        raise ValueError("El tipo de actividad no es válido.")
    lugar = form.lugar.strip()
    if form.tipo == "virtual":
        lugar = "Virtual"
    elif not lugar:
        raise ValueError("El lugar es obligatorio para actividades presenciales.")

    try:
        inicio, fin = parse_intervalo_tiempo(
            form.fecha_inicio,
            form.fecha_fin,
            form.duracion,
            form.modo_finalizacion,
        )
    except ValueError:
        raise ValueError("Fechas inválidas: revisá inicio y fin.") from None

    creditos = validar_creditos(form.creditos)
    if len(form.preguntas) > 5:
        raise ValueError("La encuesta admite como máximo cinco preguntas.")
    preguntas_limpias = [pregunta.strip() for pregunta in form.preguntas]
    preguntas_validas = [
        pregunta for pregunta in preguntas_limpias if pregunta
    ]
    if form.encuesta_obligatoria and not preguntas_validas:
        raise ValueError("La encuesta debe incluir al menos una pregunta.")
    preguntas = {
        f"q{index}": pregunta
        for index, pregunta in enumerate(preguntas_validas, start=1)
    }
    if actividad is not None and not form.encuesta_obligatoria and not preguntas:
        preguntas = actividad.preguntas
    if (
        actividad is not None
        and actividad.preguntas != preguntas
        and db.query(RespuestaEncuesta.id)
        .filter(RespuestaEncuesta.actividad_id == actividad.id)
        .first()
        is not None
    ):
        raise ValueError(
            "No se pueden modificar las preguntas después de recibir respuestas."
        )
    docentes = resolver_docentes(
        db,
        DocentesInput(
            ids=form.docentes_ids,
            nombres=form.docentes_nombres,
            apellidos=form.docentes_apellidos,
            emails=form.docentes_emails,
        ),
    )
    carreras = get_carreras_desde_dropdown(form.carreras_asociadas, db)
    if not carreras:
        raise ValueError("No se puede crear una actividad sin carreras asociadas.")

    return ActividadContext(
        titulo=form.titulo.strip(),
        descripcion=form.descripcion.strip(),
        tipo=form.tipo,
        fecha_inicio=inicio,
        fecha_fin=fin,
        lugar=lugar,
        docentes=docentes,
        creditos=creditos,
        cupo_max=form.cupo_max,
        encuesta_obligatoria=form.encuesta_obligatoria,
        preguntas=preguntas,
        carreras_asociadas=carreras,
    )


def validar_creditos(valor: object) -> Decimal:
    '''Valida que el valor de créditos sea un número positivo y múltiplo de 0,5.'''
    try:
        creditos = Decimal(str(valor))
    except (InvalidOperation, ValueError):
        raise ValueError("Los créditos deben ser un número válido.") from None
    if not creditos.is_finite() or creditos <= 0 or creditos * 2 != (creditos * 2).to_integral_value():
        raise ValueError("Los créditos deben ser mayores a 0 y múltiplo de 0,5.")
    return creditos


def normalizar_email_docente(email: str) -> str:
    return email.strip().lower()


def buscar_docentes(
    db: Session,
    consulta: str,
    *,
    limite: int = 10,
) -> list[Docente]:
    consulta_limpia = " ".join(consulta.split())
    if len(consulta_limpia) < 2:
        return []

    consulta_escapada = (
        consulta_limpia.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")
    )
    termino = f"%{consulta_escapada}%"
    return (
        db.query(Docente)
        .join(Docente.persona)
        .filter(
            or_(
                Persona.nombre.ilike(termino, escape="\\"),
                Persona.apellido.ilike(termino, escape="\\"),
                Persona.email.ilike(termino, escape="\\"),
            )
        )
        .order_by(Persona.apellido, Persona.nombre, Persona.email)
        .limit(limite)
        .all()
    )


def resolver_docentes(
    db: Session,
    datos: DocentesInput,
) -> list[Docente]:
    docentes_ids = datos.ids
    nombres = datos.nombres
    apellidos = datos.apellidos
    emails = datos.emails

    if len(nombres) != len(apellidos) or len(nombres) != len(emails) or len(apellidos) != len(emails):
        raise ValueError("Cada docente nuevo debe tener nombre, apellido y mail.")

    nombres_limpios = [" ".join(nombre.split()) for nombre in nombres]
    apellidos_limpios = [" ".join(apellido.split()) for apellido in apellidos]
    emails_limpios = [normalizar_email_docente(email) for email in emails]
    for nombre, apellido, email in zip(nombres_limpios, apellidos_limpios, emails_limpios):
        if bool(nombre) != bool(apellido) or bool(nombre) != bool(email) or bool(apellido) != bool(email):
            raise ValueError("Ingresá nombre, apellido y email para cada docente nuevo.")
        if nombre and (
            len(nombre) > 120
            or len(apellido) > 120
            or len(email) > 120
            or re.fullmatch(r"[^@\s]+@[^@\s]+", email) is None
        ):
            raise ValueError("Ingresá datos válidos para cada docente nuevo.")

    docentes = []
    docentes_por_email: dict[str, Docente] = {}
    if docentes_ids:
        encontrados = db.query(Docente).filter(Docente.id.in_(set(docentes_ids))).all()
        if len(encontrados) != len(set(docentes_ids)):
            raise ValueError("Uno o más docentes seleccionados no existen.")
        docentes.extend(encontrados)
        for docente in encontrados:
            email_existente = normalizar_email_docente(docente.persona.email or "")
            if email_existente:
                docentes_por_email[email_existente] = docente

    por_nombre = {
        (" ".join(d.persona.nombre.split()).casefold(), " ".join(d.persona.apellido.split()).casefold()): d
        for d in db.query(Docente).all()
        if d.persona is not None
    }
    for nombre, apellido, email in zip(nombres_limpios, apellidos_limpios, emails_limpios):
        if not nombre and not apellido:
            continue
        clave = (nombre.casefold(), apellido.casefold())
        docente_por_email = docentes_por_email.get(email)
        if docente_por_email is not None:
            nombre_existente = " ".join(docente_por_email.persona.nombre.split()).casefold()
            apellido_existente = " ".join(docente_por_email.persona.apellido.split()).casefold()
            if (nombre_existente, apellido_existente) != clave:
                raise ValueError("El email ya está asociado a otra persona.")
            docentes.append(docente_por_email)
            continue

        personas = (
            db.query(Persona)
            .filter(func.lower(func.trim(Persona.email)) == email)
            .all()
        )
        if len(personas) > 1:
            raise ValueError("El email está asociado a más de una persona.")

        persona = personas[0] if personas else None
        docente = por_nombre.get(clave)
        if persona is not None:
            nombre_persona = " ".join(persona.nombre.split()).casefold()
            apellido_persona = " ".join(persona.apellido.split()).casefold()
            if (nombre_persona, apellido_persona) != clave:
                raise ValueError("El email ya está asociado a otra persona.")
            if persona.usuario is not None and persona.docente is None:
                raise ValueError("El email ya está asociado a una cuenta de usuario.")
            docente = persona.docente or Docente(persona=persona)
            db.add(persona)
            db.add(docente)
        elif docente is not None:
            if docente.persona.email:
                email_existente = normalizar_email_docente(docente.persona.email)
                if email_existente != email:
                    raise ValueError(
                        "El docente ya tiene otro email asociado; seleccioná el docente existente."
                    )
            else:
                docente.persona.email = email
        else:
            persona = Persona(nombre=nombre, apellido=apellido, email=email)
            db.add(persona)
            docente = Docente(persona=persona)
            db.add(docente)

        por_nombre[clave] = docente
        docentes_por_email[email] = docente
        docentes.append(docente)
    return list({docente.id if docente.id is not None else id(docente): docente for docente in docentes}.values())


def get(db: Session, actividad_id: int) -> Actividad | None:
    return db.get(Actividad, actividad_id)


def inscriptos_count(db: Session, actividad_id: int) -> int:
    return (
        db.query(Inscripcion)
        .filter(Inscripcion.actividad_id == actividad_id, Inscripcion.estado == INSCRIPCION_ALTA)
        .count()
    )


def cupo_info(db: Session, actividad: Actividad) -> dict:
    taken = inscriptos_count(db, actividad.id)
    return {
        "taken": taken,
        "free": max(actividad.cupo_max - taken, 0),
        "full": taken >= actividad.cupo_max,
    }


def ordenar_actividades(
    db: Session,
    actividades: list[Actividad],
    *,
    orden: str | None,
    direccion: str | None,
) -> list[Actividad]:
    if orden not in {"nombre", "fecha", "cupo", "estado"}:
        return actividades

    sentido = direccion if direccion in {"asc", "desc"} else {
        "nombre": "asc",
        "fecha": "desc",
        "cupo": "desc",
        "estado": "asc",
    }[orden]
    datos = {actividad.id: cupo_info(db, actividad) for actividad in actividades}

    if orden == "estado":
        actividades.sort(key=lambda actividad: actividad.titulo.casefold())
        actividades.sort(key=lambda actividad: actividad.fecha_inicio, reverse=True)
        actividades.sort(
            key=_clave_estado_actividad, reverse=sentido == "desc"
        )
        return actividades

    if orden == "cupo":
        actividades.sort(key=lambda actividad: actividad.titulo.casefold())
        actividades.sort(key=lambda actividad: actividad.fecha_inicio, reverse=True)
        actividades.sort(
            key=lambda actividad: datos[actividad.id]["free"],
            reverse=sentido == "desc",
        )
        actividades.sort(key=_clave_estado_actividad)
        return actividades

    # Keep date and name ordering stable with status and capacity tie-breakers.
    actividades.sort(key=lambda actividad: -datos[actividad.id]["free"])
    actividades.sort(key=_clave_estado_actividad)
    actividades.sort(key=lambda actividad: actividad.fecha_inicio, reverse=True)
    actividades.sort(key=lambda actividad: actividad.titulo.casefold())

    primary_key = {
        "nombre": lambda actividad: actividad.titulo.casefold(),
        "fecha": lambda actividad: actividad.fecha_inicio,
    }[orden]
    actividades.sort(key=primary_key, reverse=sentido == "desc")
    return actividades


def _clave_estado_actividad(actividad: Actividad) -> int:
    if actividad.estado == ESTADO_PUBLICADA:
        return 1 if actividad.finalizada else 0
    if actividad.finalizada:
        return 3
    if actividad.estado == ESTADO_CANCELADA:
        return 2
    return 4


def listar_disponibles(
    db: Session,
    *,
    carrera_id: int | list[int] | None = None,
    tipo: str | None = None,
    fecha: str | None = None,
    min_creditos: Decimal | None = None,
    solo_con_cupo: bool = False,
    orden: str | None = None,
    direccion: str | None = None,
) -> list[Actividad]:
    '''Lista las actividades disponibles para inscripción, filtrando por carrera, tipo, fecha y créditos mínimos.'''
    #si es estudiante, habrá una lista de ids (puede ser vacía)
    #si no es estudiante, carreras_ids es None
    #caso estudiante no tiene asignada ninguna carrera, early return
    carrera_ids = (
        [carrera_id] if isinstance(carrera_id, int) else carrera_id
    )
    if not carrera_ids:
        return []

    stmt = select(Actividad).where(Actividad.estado == ESTADO_PUBLICADA)
    stmt = stmt.where(
        Actividad.carreras_asociadas.any(Carrera.id.in_(carrera_ids))
    )
    if tipo:
        stmt = stmt.where(Actividad.tipo == tipo)
    if min_creditos:
        stmt = stmt.where(Actividad.creditos >= min_creditos)
    if fecha:
        try:
            day = datetime.fromisoformat(fecha).date()
            stmt = stmt.where(func.date(Actividad.fecha_inicio) == day)
        except ValueError:
            pass
    actividades = list(db.execute(stmt).scalars().all())
    if solo_con_cupo:
        actividades = [a for a in actividades if not cupo_info(db, a)["full"]]
    if orden:
        return ordenar_actividades(
            db, actividades, orden=orden, direccion=direccion
        )
    return sorted(actividades, key=lambda actividad: actividad.fecha_inicio)


def list_all(
    db: Session,
    carreras_ids: list[str] | None = None,
    *,
    orden: str | None = None,
    direccion: str | None = None,
) -> list[Actividad]:
    stmt = select(Actividad)
    if carreras_ids and TODAS_LAS_CARRERAS_STRING not in carreras_ids:
        ids = [int(cid) for cid in carreras_ids if cid.isdigit()]
        if ids:
            stmt = stmt.filter(Actividad.carreras_asociadas.any(Carrera.id.in_(ids)))

    actividades = list(db.execute(stmt).scalars().all())
    if orden:
        return ordenar_actividades(
            db, actividades, orden=orden, direccion=direccion
        )
    return sorted(actividades, key=lambda actividad: actividad.fecha_inicio, reverse=True)


def create(
    db: Session,
    contexto: ActividadContext,
    *,
    created_by: int | None = None,
) -> Actividad:
    '''Crea una nueva actividad en la base de datos a partir del contexto proporcionado.'''
    actividad = _actividad_desde_contexto(contexto, created_by=created_by)
    db.add(actividad)
    db.commit()
    db.refresh(actividad)
    return actividad


def cancelar_y_republicar(
    db: Session,
    actividad: Actividad,
    contexto: ActividadContext,
    *,
    created_by: int | None,
) -> tuple[Actividad, list[Inscripcion]]:
    inscriptos_activos = (
        db.query(Inscripcion)
        .filter(
            Inscripcion.actividad_id == actividad.id,
            Inscripcion.estado == INSCRIPCION_ALTA,
        )
        .all()
    )
    for inscripcion in inscriptos_activos:
        inscripcion.estado = INSCRIPCION_BAJA
    actividad.estado = ESTADO_CANCELADA
    nueva_actividad = _actividad_desde_contexto(
        contexto, created_by=created_by
    )
    db.add(nueva_actividad)
    db.commit()
    db.refresh(nueva_actividad)
    return nueva_actividad, inscriptos_activos


def _actividad_desde_contexto(
    contexto: ActividadContext,
    *,
    created_by: int | None,
) -> Actividad:
    estado = (
        ESTADO_BORRADOR
        if not contexto.carreras_asociadas
        else ESTADO_PUBLICADA
    )
    return Actividad(
        titulo=contexto.titulo,
        descripcion=contexto.descripcion,
        tipo=contexto.tipo,
        fecha_inicio=contexto.fecha_inicio,
        fecha_fin=contexto.fecha_fin,
        lugar=contexto.lugar,
        docentes=contexto.docentes,
        creditos=validar_creditos(contexto.creditos),
        cupo_max=contexto.cupo_max,
        encuesta_obligatoria=contexto.encuesta_obligatoria,
        preguntas=contexto.preguntas,
        carreras_asociadas=contexto.carreras_asociadas,
        estado=estado,
        created_by=created_by,
    )


def update(
    db: Session,
    actividad: Actividad,
    contexto: ActividadContext,
) -> Actividad:
    '''Actualiza los campos de la actividad con los valores del contexto.'''
    if actividad.preguntas != contexto.preguntas and db.query(
        RespuestaEncuesta.id
    ).filter(RespuestaEncuesta.actividad_id == actividad.id).first():
        raise ValueError(
            "No se pueden modificar las preguntas después de recibir respuestas."
        )
    if to_utc_datetime(actividad.fecha_inicio) != to_utc_datetime(
        contexto.fecha_inicio
    ):
        actividad.aviso_margen_baja_enviado = False
    actividad.titulo = contexto.titulo
    actividad.descripcion = contexto.descripcion
    actividad.tipo = contexto.tipo
    actividad.fecha_inicio = contexto.fecha_inicio
    actividad.fecha_fin = contexto.fecha_fin
    actividad.lugar = contexto.lugar
    actividad.docentes = contexto.docentes
    actividad.creditos = validar_creditos(contexto.creditos)
    actividad.cupo_max = contexto.cupo_max
    actividad.encuesta_obligatoria = contexto.encuesta_obligatoria
    actividad.preguntas = contexto.preguntas
    actividad.carreras_asociadas = contexto.carreras_asociadas
    if not contexto.carreras_asociadas:
        actividad.estado = ESTADO_BORRADOR

    db.commit()
    db.refresh(actividad)
    return actividad


def update_estado(db: Session, actividad: Actividad, estado: str) -> Actividad:
    actividad.estado = estado
    db.commit()
    db.refresh(actividad)
    return actividad
