"""Identity / SIU-mock service. Single swap point for real SIU Guaraní integration."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets

import pandas as pd
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.models import (
    Estudiante,
    MotivoEmail,
    PasswordReset,
    Persona,
    ROL_ESTUDIANTE,
    User,
)

from app.security import hash_password, verify_password
from app.services.mailing import send_email
from app.services.parsing import to_utc_datetime
from app.services.exceptions import UsuarioNoEncontradoError

class SignupError(Exception):
    pass


PASSWORD_RESET_TTL = timedelta(minutes=15)
PASSWORD_RESET_COOLDOWN = timedelta(seconds=60)
PASSWORD_RESET_MAX_ATTEMPTS = 5


def password_reset_digest(email: str, code: str, secret_key: str) -> str:
    value = f"{email}:{code}".encode()
    return hmac.new(secret_key.encode(), value, hashlib.sha256).hexdigest()


def request_password_reset_code(
    db: Session, email: str, secret_key: str
) -> tuple[User, str] | None:
    '''Entrega el código de restablecimiento de contraseña para un usuario y lo devuelve en texto plano.'''
    user = (
        db.query(User)
        .join(User.persona)
        .filter(Persona.email == email)
        .first()
    )
    if user is None:
        raise UsuarioNoEncontradoError

    now = datetime.now(timezone.utc)
    reset = db.get(PasswordReset, user.id)
    if (
        reset is not None
        and to_utc_datetime(reset.created_at) > now - PASSWORD_RESET_COOLDOWN
    ):
        return None

    if reset is None:
        reset = PasswordReset(
            user_id=user.id,
            code_digest="",
            expires_at=now + PASSWORD_RESET_TTL,
            attempts=0,
        )
        db.add(reset)

    reset_code = f"{secrets.randbelow(1_000_000):06d}"
    reset.code_digest = password_reset_digest(email, reset_code, secret_key)
    reset.expires_at = now + PASSWORD_RESET_TTL
    reset.attempts = 0
    db.commit()
    return user, reset_code

def enviar_codigo_restablecer_pw(db:Session, email:str, secret_key:str):
    result = request_password_reset_code(
        db, email,  secret_key
    )
    if result is not None:
        user, reset_code = result
        send_email(
            user.email or email,
            "Restablecer contraseña - Módulo Habitar",
            (
                f"Hola {user.nombre_completo},\n\n"
                f"Tu código para restablecer la contraseña es: {reset_code}\n"
                "El código vence en 15 minutos y se puede usar una sola vez."
            ),
            motivo=MotivoEmail.RESTABLECIMIENTO_CONTRASENA,
        )
    mensaje=(
            "Si existe una cuenta de estudiante con ese email, recibirás "
            "un código. Ingresalo abajo para elegir una contraseña nueva."
        )
    return mensaje

def get_valid_password_reset(
    db: Session,
    email: str,
    code: str,
    secret_key: str,
) -> PasswordReset | None:
    '''Valida el código de restablecimiento de contraseña y devuelve el objeto PasswordReset si es válido.'''
    reset = (
        db.query(PasswordReset)
        .join(User, User.id == PasswordReset.user_id)
        .join(User.persona)
        .filter(Persona.email == email, User.rol == ROL_ESTUDIANTE)
        .first()
    )
    if reset is None:
        return None

    now = datetime.now(timezone.utc)
    if (
        to_utc_datetime(reset.expires_at) <= now
        or reset.attempts >= PASSWORD_RESET_MAX_ATTEMPTS
    ):
        db.delete(reset)
        db.commit()
        return None

    expected_digest = password_reset_digest(email, code, secret_key)
    if hmac.compare_digest(reset.code_digest, expected_digest):
        return reset

    reset.attempts += 1
    if reset.attempts >= PASSWORD_RESET_MAX_ATTEMPTS:
        db.delete(reset)
    db.commit()
    return None


def set_password_from_reset(
    db: Session,
    reset: PasswordReset,
    password: str,
) -> bool:
    '''Establece la nueva contraseña para el usuario asociado al objeto PasswordReset y elimina el registro de restablecimiento. Devuelve True si se actualizó correctamente, False si el usuario no existe.'''
    user = db.get(User, reset.user_id)
    if user is None:
        db.delete(reset)
        db.commit()
        return False

    user.pw_hash = hash_password(password)
    db.delete(reset)
    db.commit()
    return True


def get_emails_registrados(db: Session, emails: set[str]) -> set[str]:
    if not emails :
        return set()
    results = db.query(Persona.email).filter(Persona.email.in_(emails)).all()
    emails_existentes: set[str] = {email.lower() for (email,) in results if email}
    return emails_existentes

def email_taken(db: Session, email: str) -> bool:
    return (
        db.query(Persona.id)
        .filter(func.lower(func.trim(Persona.email)) == email.lower().strip())
        .first()
        is not None
    )


def search_students(db: Session, query: str, *, limit: int = 50) -> list[User]:
    term = f"%{query.strip()}%"
    return (
        db.query(User)
        .join(Estudiante, Estudiante.user_id == User.id)
        .join(User.persona)
        .options(selectinload(User.estudiante).selectinload(Estudiante.carrera))
        .filter(
            User.rol == ROL_ESTUDIANTE,
            or_(
                Persona.email.ilike(term),
                Persona.nombre.ilike(term),
                Persona.apellido.ilike(term),
            ),
        )
        .order_by(Persona.apellido, Persona.nombre, Persona.email)
        .limit(limit)
        .all()
    )


def authenticate(db: Session, email: str, password: str) -> User | None:
    user = (
        db.query(User)
        .join(User.persona)
        .filter(Persona.email == email.lower().strip())
        .first()
        )
    if user and verify_password(password, user.pw_hash):
        return user
    return None

def validar_email(email, existentes, seen_emails_in_file):
    if not email or email == 'nan':
        return "Email requerido"
    elif email in existentes:
        return "El email ya existe en la base de datos"
    elif email in seen_emails_in_file:
        return "El email está duplicado dentro del mismo archivo"
    return None

def _generar_contrasena_temporal() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def crear_usuario_manual(
    db: Session,
    nombre: str,
    apellido: str,
    email: str,
) -> tuple[User, dict[str, str]]:
    nombre = nombre.strip()
    apellido = apellido.strip()
    email = email.strip().lower()

    if not nombre or not apellido or len(nombre) > 120 or len(apellido) > 120:
        raise ValueError(
            "Nombre y apellido son obligatorios y deben tener hasta 120 caracteres."
        )
    if (
        not email
        or len(email) > 120
        or email.count("@") != 1
        or "." not in email.rsplit("@", maxsplit=1)[1]
    ):
        raise ValueError("Ingresá un email válido de hasta 120 caracteres.")
    if email_taken(db, email):
        raise ValueError("El email ya está registrado.")

    contrasena_temporal = _generar_contrasena_temporal()
    usuario = User(
        persona=Persona(email=email, nombre=nombre, apellido=apellido),
        pw_hash=hash_password(contrasena_temporal),
        rol=ROL_ESTUDIANTE,
        estudiante=Estudiante(),
    )
    db.add(usuario)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if email_taken(db, email):
            raise ValueError("El email ya está registrado.") from exc
        raise

    return usuario, {
        "email": email,
        "nombre": nombre,
        "apellido": apellido,
        "password_temporal": contrasena_temporal,
    }


def procesar_carga_masiva(
    db: Session,
    df: pd.DataFrame,
) -> dict[str, list]:
    """Procesa una carga masiva de usuarios desde un DataFrame.

    Normaliza y valida los emails de cada fila, evita duplicados dentro del
    archivo y contra la base de datos, y crea los usuarios nuevos con una
    contraseña temporal autogenerada. La función devuelve la lista de usuarios
    creados, los datos para notificar por email y los errores detectados.

    Args:
        db: Sesión activa de SQLAlchemy para persistir los usuarios.
        df: DataFrame con al menos las columnas ``email``, ``nombre`` y
            ``apellido`` para cada estudiante a registrar.

    Returns:
        Un diccionario con las claves:
        - ``usuarios_creados``: lista de instancias ``User`` creadas.
        - ``notificaciones_mail``: datos de cada usuario para enviar credenciales.
        - ``errores``: registros con fila y errores de validación.
    """

    df['email_clean'] = df['email'].astype(str).str.lower().str.strip()
    archivo_emails = set(df['email_clean'].dropna())
    existentes = get_emails_registrados(db, emails=archivo_emails)

    usuarios_a_crear: list[User] = []
    notificaciones_mail: list[dict] = []
    errores: list[dict] = []


    seen_emails_in_file = set()

    for idx, row in df.iterrows():
        email = row['email_clean']
        nombre = str(row.get('nombre', '')).strip()
        apellido = str(row.get('apellido', '')).strip()
        carrera_id = None
        row_errors = []

        errores_email = validar_email(email, existentes, seen_emails_in_file)
        if errores_email is not None:
            row_errors.append(errores_email)

        if row_errors:
            errores.append({"fila": idx, "email": email, "errores": row_errors})
            continue

        seen_emails_in_file.add(email)
        contrasena_temporal = _generar_contrasena_temporal() 

        user = User(
            persona=Persona(email=email, nombre=nombre, apellido=apellido),
            pw_hash=hash_password(contrasena_temporal),
            rol=ROL_ESTUDIANTE,
            estudiante=Estudiante(carrera_id=carrera_id),
        )
        usuarios_a_crear.append(user)

        notificaciones_mail.append({
            "email": email,
            "nombre": nombre,
            "apellido": apellido,
            "password_temporal": contrasena_temporal
        })

    if usuarios_a_crear and not errores:
        db.add_all(usuarios_a_crear)
        db.commit()

    return {
        "usuarios_creados": usuarios_a_crear,
        "notificaciones_mail": notificaciones_mail,
        "errores": errores,
    }

def regenerar_credenciales_usuario(db: Session, user_id: int) -> dict[str, str]:
    """Busca al usuario, regenera su clave temporal en DB y devuelve datos para el mail."""
    usuario = db.query(User).filter(User.id == user_id).first()
    if usuario is None:
        raise ValueError(f"No se encontró el usuario con id={user_id}.")

    nueva_password = _generar_contrasena_temporal()
    usuario.pw_hash = hash_password(nueva_password)
    if hasattr(usuario, "debe_cambiar_pw"):
        usuario.debe_cambiar_pw = True

    db.add(usuario)
    db.commit()
    db.refresh(usuario)

    return {
        "nombre": usuario.nombre,
        "apellido": usuario.apellido,
        "email": usuario.email,
        "password_temporal": nueva_password,
    }