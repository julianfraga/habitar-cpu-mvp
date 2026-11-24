from dataclasses import dataclass

from sqlalchemy import and_, or_
from sqlalchemy.orm import Session, aliased

from app.models import (
    Actividad,
    Carrera,
    Estudiante,
    Mensaje,
    MensajeLectura,
    Persona,
    Inscripcion,
    INSCRIPCION_ALTA,
    ROL_ESTUDIANTE,
    User,
)


class RecipientSelectionError(Exception):
    """Expected invalid or empty recipient selection."""


class RecipientSelectionRequiredError(RecipientSelectionError):
    pass


class InvalidRecipientError(RecipientSelectionError):
    pass


class NoRecipientsFoundError(RecipientSelectionError):
    pass


@dataclass(frozen=True)
class CoordinationComposeContext:
    estudiantes: list[User]
    carreras: list[Carrera]
    actividades: list[Actividad]
    enviados: list[Mensaje]
    recibidos: list[Mensaje]
    consultas_no_leidas: int
    respuestas_por_mensaje: dict[int, list[Mensaje]]


def coordination_compose_context(
    db: Session,
    user: User,
    *,
    lectura: str = "todas",
    respuesta: str = "todas",
    orden: str = "desc",
) -> CoordinationComposeContext:
    estudiantes = (
        db.query(User)
        .join(Estudiante, Estudiante.user_id == User.id)
        .join(User.persona)
        .filter(User.rol == ROL_ESTUDIANTE)
        .order_by(Persona.apellido, Persona.nombre)
        .all()
    )
    carreras = db.query(Carrera).order_by(Carrera.nombre).all()
    actividades = db.query(Actividad).order_by(Actividad.titulo).all()
    enviados = (
        db.query(Mensaje)
        .filter(Mensaje.remitente_id == user.id)
        .order_by(Mensaje.created_at.desc(), Mensaje.id.desc())
        .limit(50)
        .all()
    )
    recibidos, consultas_no_leidas, respuestas_por_mensaje = coordination_inbox(
        db, user, lectura=lectura, respuesta=respuesta, orden=orden
    )
    return CoordinationComposeContext(
        estudiantes=estudiantes,
        carreras=carreras,
        actividades=actividades,
        enviados=enviados,
        recibidos=recibidos,
        consultas_no_leidas=consultas_no_leidas,
        respuestas_por_mensaje=respuestas_por_mensaje,
    )


def enviar_mensaje_coordinacion(
    db: Session,
    remitente_id: int,
    asunto: str,
    cuerpo: str,
    *,
    enviar_a_todos: bool,
    destinatarios_seleccionados: list[str],
) -> str:
    if enviar_a_todos:
        db.add(
            Mensaje(
                remitente_id=remitente_id,
                destinatario_id=None,
                asunto=asunto,
                cuerpo=cuerpo,
            )
        )
        destino_texto = "todos los estudiantes"
    else:
        if not destinatarios_seleccionados:
            raise RecipientSelectionRequiredError(
                "Seleccioná al menos un estudiante, carrera o actividad."
            )

        try:
            recipient_ids = _resolver_destinatarios(
                db, destinatarios_seleccionados
            )
        except ValueError:
            raise InvalidRecipientError("Destinatario inválido.") from None

        if not recipient_ids:
            raise NoRecipientsFoundError(
                "La selección no tiene estudiantes destinatarios."
            )

        db.add_all(
            Mensaje(
                remitente_id=remitente_id,
                destinatario_id=recipient_id,
                asunto=asunto,
                cuerpo=cuerpo,
            )
            for recipient_id in sorted(recipient_ids)
        )
        destino_texto = f"{len(recipient_ids)} estudiante(s) seleccionados"

    db.commit()
    return destino_texto


def _resolver_destinatarios(db: Session, selections: list[str]) -> set[int]:
    recipient_ids: set[int] = set()
    for selection in selections:
        kind, raw_id = selection.split("_", 1)
        selected_id = int(raw_id)
        if kind == "user":
            student_id = (
                db.query(User.id)
                .join(Estudiante, Estudiante.user_id == User.id)
                .filter(User.id == selected_id, User.rol == ROL_ESTUDIANTE)
                .scalar()
            )
            if student_id is None:
                raise ValueError
            recipient_ids.add(student_id)
        elif kind == "carrera":
            carrera = db.get(Carrera, selected_id)
            if carrera is None:
                raise ValueError
            career_students = (
                db.query(User.id)
                .join(Estudiante, Estudiante.user_id == User.id)
                .filter(
                    User.rol == ROL_ESTUDIANTE,
                    Estudiante.carrera_id == selected_id,
                )
                .all()
            )
            recipient_ids.update(row[0] for row in career_students)
        elif kind == "act":
            actividad = db.get(Actividad, selected_id)
            if actividad is None:
                raise ValueError
            activity_students = (
                db.query(Inscripcion.user_id)
                .join(User, User.id == Inscripcion.user_id)
                .join(Estudiante, Estudiante.user_id == User.id)
                .filter(
                    Inscripcion.actividad_id == selected_id,
                    Inscripcion.estado == INSCRIPCION_ALTA,
                    User.rol == ROL_ESTUDIANTE,
                )
                .all()
            )
            recipient_ids.update(row[0] for row in activity_students)
        else:
            raise ValueError
    return recipient_ids


def inbox(db: Session, user: User) -> list[Mensaje]:
    query = db.query(Mensaje).filter(
        or_(
            Mensaje.destinatario_id == user.id,
            and_(Mensaje.destinatario_id.is_(None), user.rol == ROL_ESTUDIANTE),
        )
    )
    return query.order_by(Mensaje.created_at.desc(), Mensaje.id.desc()).limit(100).all()


def is_read(db: Session, mensaje: Mensaje, user_id: int) -> bool:
    if mensaje.destinatario_id is not None:
        return mensaje.leido
    return (
        db.query(MensajeLectura.mensaje_id)
        .filter(
            MensajeLectura.mensaje_id == mensaje.id,
            MensajeLectura.user_id == user_id,
            MensajeLectura.leido.is_(True),
        )
        .first()
        is not None
    )


def mark_read(db: Session, mensaje: Mensaje, user_id: int) -> None:
    if mensaje.destinatario_id is not None:
        mensaje.leido = True
        return
    receipt = db.get(MensajeLectura, (mensaje.id, user_id))
    if receipt is None:
        db.add(MensajeLectura(mensaje_id=mensaje.id, user_id=user_id))
    else:
        receipt.leido = True


def unread_count(db: Session, user: User) -> int:
    direct_unread = (
        db.query(Mensaje.id)
        .filter(
            Mensaje.destinatario_id == user.id,
            Mensaje.leido.is_(False),
        )
        .count()
    )
    if user.rol != ROL_ESTUDIANTE:
        return direct_unread
    broadcast_unread = (
        db.query(Mensaje.id)
        .filter(
            Mensaje.destinatario_id.is_(None),
            ~Mensaje.lecturas.any(
                and_(
                    MensajeLectura.user_id == user.id,
                    MensajeLectura.leido.is_(True),
                )
            ),
        )
        .count()
    )
    return direct_unread + broadcast_unread


def coordination_inbox(
    db: Session,
    user: User,
    *,
    lectura: str = "todas",
    respuesta: str = "todas",
    orden: str = "desc",
) -> tuple[list[Mensaje], int, dict[int, list[Mensaje]]]:
    reply = aliased(Mensaje)
    query = (
        db.query(Mensaje)
        .join(User, User.id == Mensaje.remitente_id)
        .filter(
            Mensaje.destinatario_id == user.id,
            Mensaje.reply_to_id.is_(None),
            User.rol == ROL_ESTUDIANTE,
        )
    )
    unread_count = query.filter(Mensaje.leido.is_(False)).count()
    if lectura == "no_leidos":
        query = query.filter(Mensaje.leido.is_(False))
    elif lectura == "leidos":
        query = query.filter(Mensaje.leido.is_(True))
    if respuesta == "no_respondidos":
        query = query.filter(
            ~db.query(reply.id).filter(reply.reply_to_id == Mensaje.id).exists()
        )
    elif respuesta == "respondidos":
        query = query.filter(
            db.query(reply.id).filter(reply.reply_to_id == Mensaje.id).exists()
        )

    date_order = Mensaje.created_at.asc() if orden == "asc" else Mensaje.created_at.desc()
    id_order = Mensaje.id.asc() if orden == "asc" else Mensaje.id.desc()
    messages = query.order_by(date_order, id_order).limit(100).all()
    message_ids = [message.id for message in messages]
    replies = (
        db.query(Mensaje)
        .filter(Mensaje.reply_to_id.in_(message_ids))
        .order_by(Mensaje.created_at, Mensaje.id)
        .all()
        if message_ids
        else []
    )
    replies_by_message: dict[int, list[Mensaje]] = {}
    for message in replies:
        replies_by_message.setdefault(message.reply_to_id, []).append(message)
    return messages, unread_count, replies_by_message
