"""FAQ queries and use cases."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import Faq, FaqCategoria, Mensaje, ROL_COORDINACION, User


class FaqError(Exception):
    """Expected FAQ operation failure with a user-facing message."""


def listar_faqs(db: Session) -> tuple[list[Faq], list[FaqCategoria]]:
    items = db.query(Faq).order_by(Faq.id).all()
    categories = db.query(FaqCategoria).order_by(FaqCategoria.id).all()
    return items, categories


def agregar_faq(
    db: Session,
    pregunta: str,
    respuesta: str,
    categoria_nombre: str,
    tags: str,
) -> None:
    categoria_nombre = categoria_nombre.strip()
    if not categoria_nombre or len(categoria_nombre) > 100:
        raise FaqError("La categoría debe tener entre 1 y 100 caracteres.")

    categoria = (
        db.query(FaqCategoria)
        .filter(FaqCategoria.nombre == categoria_nombre)
        .first()
    )
    if categoria is None:
        categoria = FaqCategoria(nombre=categoria_nombre)
        db.add(categoria)
        db.flush()

    db.add(
        Faq(
            pregunta=pregunta.strip(),
            respuesta=respuesta.strip(),
            categoria_id=categoria.id,
            tags=_normalizar_tags(tags),
        )
    )
    db.commit()


def actualizar_faq(
    db: Session,
    faq_id: int,
    pregunta: str,
    respuesta: str,
    categoria_id: str,
    tags: str,
) -> None:
    item = db.get(Faq, faq_id)
    if item is None:
        raise FaqError("Pregunta frecuente no encontrada.")

    pregunta = pregunta.strip()
    respuesta = respuesta.strip()
    if not pregunta or not respuesta:
        raise FaqError("Pregunta y respuesta son obligatorias.")

    categoria_id = categoria_id.strip()
    categoria = None
    if categoria_id:
        if not categoria_id.isdecimal():
            raise FaqError("Seleccioná una categoría válida.")
        categoria = db.get(FaqCategoria, int(categoria_id))
        if categoria is None:
            raise FaqError("Seleccioná una categoría válida.")

    item.pregunta = pregunta
    item.respuesta = respuesta
    item.categoria_id = categoria.id if categoria else None
    item.tags = _normalizar_tags(tags)
    db.commit()


def eliminar_categoria(db: Session, categoria_id: int) -> None:
    categoria = db.get(FaqCategoria, categoria_id)
    if categoria is None:
        raise FaqError("Categoría no encontrada.")

    db.query(Faq).filter(Faq.categoria_id == categoria.id).update(
        {Faq.categoria_id: None},
        synchronize_session=False,
    )
    db.delete(categoria)
    db.commit()


def actualizar_categoria(db: Session, categoria_id: int, nombre: str) -> None:
    categoria = db.get(FaqCategoria, categoria_id)
    if categoria is None:
        raise FaqError("Categoría no encontrada.")

    nombre = nombre.strip()
    if not nombre or len(nombre) > 100:
        raise FaqError("La categoría debe tener entre 1 y 100 caracteres.")

    duplicate = (
        db.query(FaqCategoria)
        .filter(FaqCategoria.nombre == nombre, FaqCategoria.id != categoria.id)
        .first()
    )
    if duplicate:
        raise FaqError("Esa categoría ya existe.")

    categoria.nombre = nombre
    db.commit()


def enviar_contacto(
    db: Session,
    estudiante_id: int,
    categoria_id: int,
    cuerpo: str,
    busqueda: str,
) -> None:
    cuerpo = cuerpo.strip()
    busqueda = busqueda.strip()
    categoria = db.get(FaqCategoria, categoria_id)
    if not busqueda or categoria is None or not cuerpo:
        raise FaqError(
            "Buscá primero en las preguntas frecuentes, elegí un tema e ingresá un mensaje."
        )

    coordinadores = (
        db.query(User)
        .filter(User.rol == ROL_COORDINACION)
        .order_by(User.id)
        .all()
    )
    if not coordinadores:
        raise FaqError(
            "No hay cuentas de coordinación disponibles para recibir mensajes."
        )

    db.add_all(
        Mensaje(
            remitente_id=estudiante_id,
            destinatario_id=coordinador.id,
            asunto=categoria.nombre,
            cuerpo=cuerpo,
        )
        for coordinador in coordinadores
    )
    db.commit()


def eliminar_faq(db: Session, faq_id: int) -> None:
    item = db.get(Faq, faq_id)
    if item:
        db.delete(item)
        db.commit()


def _normalizar_tags(tags: str) -> str:
    return ", ".join(
        dict.fromkeys(tag.strip() for tag in tags.split(",") if tag.strip())
    )
