"""Profile management and student notification preferences."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Form, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ROL_ESTUDIANTE, User
from app.security import current_user_required
from app.templating import redirect_to, render

router = APIRouter()


@router.get("/perfil")
def perfil(
    request: Request,
    user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
):
    return render(request, "shared/perfil.html", user=user, db=db)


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
        request,
        "perfil",
        query_params={"msg": "Perfil actualizado."},
    )


@router.post("/perfil/notificaciones", name="perfil_preferencias_update")
def perfil_preferencias_update(
    request: Request,
    recibir_notificaciones_recordatorio_actividad: bool = Form(False),
    recibir_emails_recordatorio_actividad: bool = Form(False),
    recibir_notificaciones_confirmacion_inscripcion: bool = Form(False),
    recibir_emails_confirmacion_inscripcion: bool = Form(False),
    recibir_emails_cupo_liberado: bool = Form(False),
    user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
):
    if user.rol != ROL_ESTUDIANTE:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo estudiantes pueden modificar estas preferencias.",
        )

    user.recibir_notificaciones_recordatorio_actividad = (
        recibir_notificaciones_recordatorio_actividad
    )
    user.recibir_emails_recordatorio_actividad = (
        recibir_emails_recordatorio_actividad
    )
    user.recibir_notificaciones_confirmacion_inscripcion = (
        recibir_notificaciones_confirmacion_inscripcion
    )
    user.recibir_emails_confirmacion_inscripcion = (
        recibir_emails_confirmacion_inscripcion
    )
    user.recibir_emails_cupo_liberado = recibir_emails_cupo_liberado
    db.commit()
    return redirect_to(
        request,
        "perfil",
        query_params={"msg": "Preferencias de notificación actualizadas."},
    )
