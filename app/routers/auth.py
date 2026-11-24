"""E-01 Authentication & profile."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import User
from app.models.carrera import Carrera
from app.models.enums import ROL_ESTUDIANTE
from app.security import (
    current_user_required,
    current_user_required_base,
    hash_password,
    login_user,
    logout_user,
)
from app import services
from app.schemas.forms import SignupForm
from app.templating import redirect_to, render

router = APIRouter()
PASSWORD_RESET_INVALID_MESSAGE = "El código es inválido o venció. Solicitá uno nuevo."


def _render_password_reset(
    request: Request,
    *,
    email: str = "",
    message: str | None = None,
    error: str | None = None,
    show_code_form: bool = False,
):
    return render(
        request,
        "auth/password_reset.html",
        email=email,
        message=message,
        error=error,
        show_code_form=show_code_form,
    )


@router.get("/login")
def login_form(request: Request):
    return render(request, "auth/login.html")


@router.get("/recuperar-contrasena")
def password_reset_form(request: Request):
    return _render_password_reset(request)


@router.post("/recuperar-contrasena")
def password_reset_submit(
    request: Request,
    action: str = Form(...),
    email: str = Form(...),
    code: str = Form(""),
    password: str = Form(""),
    password_confirm: str = Form(""),
    db: Session = Depends(get_db),
):
    email_clean = email.strip().lower()

    if action == "request_code":
        result = services.identity.request_password_reset_code(
            db, email_clean, settings.SECRET_KEY
        )
        if result is not None:
            user, reset_code = result
            services.mailing.send_email(
                user.email or email_clean,
                "Restablecer contraseña - Módulo Habitar",
                (
                    f"Hola {user.nombre_completo},\n\n"
                    f"Tu código para restablecer la contraseña es: {reset_code}\n"
                    "El código vence en 15 minutos y se puede usar una sola vez."
                ),
            )
        return _render_password_reset(
            request,
            email=email_clean,
            message=(
                "Si existe una cuenta de estudiante con ese email, recibirás "
                "un código. Ingresalo abajo para elegir una contraseña nueva."
            ),
            show_code_form=True,
        )

    if action == "reset_password":
        reset = services.identity.get_valid_password_reset(
            db, email_clean, code.strip(), settings.SECRET_KEY
        )
    else:
        return _render_password_reset(
            request, email=email_clean, error="Solicitud inválida."
        )

    if reset is None:
        return _render_password_reset(
            request,
            email=email_clean,
            error=PASSWORD_RESET_INVALID_MESSAGE,
            show_code_form=True,
        )

    if len(password) < 8:
        return _render_password_reset(
            request,
            email=email_clean,
            error="La contraseña debe tener al menos 8 caracteres.",
            show_code_form=True,
        )
    if password != password_confirm:
        return _render_password_reset(
            request,
            email=email_clean,
            error="Las contraseñas no coinciden.",
            show_code_form=True,
        )

    if not services.identity.set_password_from_reset(db, reset, password):
        return _render_password_reset(
            request,
            email=email_clean,
            error=PASSWORD_RESET_INVALID_MESSAGE,
            show_code_form=True,
        )

    return redirect_to(
        request,
        "login_form",
        query_params={"msg": "Contraseña restablecida. Ya podés ingresar."},
    )


@router.post("/login")
def login_submit(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    user = services.identity.authenticate(db, email, password)
    if not user:
        return render(request, "auth/login.html", error="Email o contraseña incorrectos.", email=email)
    login_user(request, user)

    if user.rol == ROL_ESTUDIANTE and (
        user.carrera_id is None or user.debe_cambiar_pw
    ):
        return redirect_to(request, "seleccionar_carrera_form")

    return redirect_to(request, "root")


@router.get("/signup")
def signup_form(request: Request):
    return render(request, "auth/signup.html")


@router.post("/signup")
def signup_submit(
    request: Request,
    form: Annotated[SignupForm, Form()],
    db: Session = Depends(get_db),
):
    carrera_id = services.carreras.get_carreras_desde_dropdown(
        carreras_input=[form.carrera], db=db
    )[0].id
    try:
        user = services.identity.create_student(
            db,
            services.identity.SignupContext(
                email=form.email,
                password=form.password,
                nombre=form.nombre,
                apellido=form.apellido,
                carrera_id=carrera_id,
            ),
        )
    except services.identity.SignupError as exc:
        return render(
            request,
            "auth/signup.html",
            error=str(exc),
            email=form.email,
            nombre=form.nombre,
            apellido=form.apellido,
            carrera=form.carrera,
        )
    login_user(request, user)
    return redirect_to(
        request, "home",
        query_params={"msg": "¡Cuenta creada! Bienvenido/a al Módulo Habitar."},
    )


@router.get("/logout")
def logout(request: Request):
    logout_user(request)
    return redirect_to(request, "login_form")


@router.get("/perfil")
def perfil(request: Request, user: User = Depends(current_user_required), db: Session = Depends(get_db)):
    return render(request, "auth/perfil.html", user=user, db=db)


@router.post("/perfil")
def perfil_update(
    request: Request,
    nombre: str = Form(...),
    apellido: str = Form(...),
    user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
):

    user.nombre = nombre.strip()
    user.apellido = apellido.strip()
    db.commit()
    return redirect_to(
        request, "perfil",
        query_params={"msg": "Perfil actualizado."},
    )

@router.get("/seleccionar-carrera", name="seleccionar_carrera_form")
def seleccionar_carrera_form(
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(current_user_required_base),
):
    if user.carrera_id is not None and not user.debe_cambiar_pw:
        return redirect_to(request, "root")

    carreras = services.carreras.get_carreras(db)
    return render(
        request,
        "auth/seleccionar_carrera.html",
        user=user,
        db=db,
        carreras=carreras,
    )


@router.post("/seleccionar-carrera", name="seleccionar_carrera_submit")
def seleccionar_carrera_submit(
    request: Request,
    password: str = Form(...),
    password_confirm: str = Form(...),
    carrera_id: int = Form(...),
    db: Session = Depends(get_db),
    user: User = Depends(current_user_required_base),
):
    carreras = services.carreras.get_carreras(db)
    if len(password) < 8:
        return render(
            request,
            "auth/seleccionar_carrera.html",
            user=user,
            db=db,
            carreras=carreras,
            error="La contraseña debe tener al menos 8 caracteres.",
        )
    if password != password_confirm:
        return render(
            request,
            "auth/seleccionar_carrera.html",
            user=user,
            db=db,
            carreras=carreras,
            error="Las contraseñas no coinciden.",
        )

    carrera = db.get(Carrera, carrera_id)
    if not carrera:
        return render(
            request,
            "auth/seleccionar_carrera.html",
            user=user,
            db=db,
            carreras=carreras,
            error="Debes seleccionar una carrera válida.",
        )

    user.pw_hash = hash_password(password)
    user.debe_cambiar_pw = False
    user.carrera_id = carrera.id
    db.commit()

    return redirect_to(request, "root")