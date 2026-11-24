"""E-03 Inscription, E-04 'Mis próximas actividades', E-07 progress, in-app notifications."""
from __future__ import annotations

from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.services.notifications import notify
from app.security import current_user_required, requiere_roles
from app import services
from app.services.parsing import to_utc_datetime
from app.templating import redirect_to, render
from app.config import settings

router = APIRouter()


@router.post("/actividades/{actividad_id}/inscribir")
def inscribir(
    request: Request,
    actividad_id: int,
    user: User = Depends(requiere_roles("estudiante")),
    db: Session = Depends(get_db),
):
    try:
        actividad = services.inscripcion.inscribir(db, actividad_id, user.id)
    except services.inscripcion.EnrollError as exc:
        return redirect_to(
            request, "actividad_detail", actividad_id=actividad_id,
            query_params={"err": str(exc)},
        )
    # Inscripcion is already durably committed by inscribir(); the confirmation
    # notification is best-effort and must not fail the (successful) inscription.
    try:
        notify(
            db, user,
            f"Inscripción confirmada: '{actividad.titulo}' el {actividad.fecha_inicio.strftime('%d/%m/%Y %H:%M')} en {actividad.lugar or 'el campus'}.",
            email_subject="Confirmación de inscripción",
        )
        db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()
    return redirect_to(
        request, "actividad_detail", actividad_id=actividad_id,
        query_params={
            "msg": "¡Inscripción confirmada! Te enviamos un mail.",
            "notice": (
                f"Podés darte de baja sin penalización con al menos "
                f"{settings.MARGEN_BAJA_HORAS} horas de anticipación. "
                f"Con menos de {settings.MARGEN_BAJA_HORAS} horas se suma "
                "1 crédito requerido; si la actividad fue reprogramada, "
                "la baja no tiene penalización."
            ),
        },
    )


@router.post("/actividades/{actividad_id}/baja")
def baja(
    request: Request,
    actividad_id: int,
    user: User = Depends(requiere_roles("estudiante")),
    db: Session = Depends(get_db),
):
    try:
        penalizada = services.inscripcion.unenroll(db, actividad_id, user.id)
    except services.inscripcion.EnrollError as exc:
        return redirect_to(
            request, "actividad_detail", actividad_id=actividad_id,
            query_params={"err": str(exc)},
        )
    return redirect_to(
        request, "actividad_detail", actividad_id=actividad_id,
        query_params={
            "msg": (
                f"Te diste de baja. Se sumó 1 crédito requerido por cancelar "
                f"con menos de {settings.MARGEN_BAJA_HORAS} horas."
                if penalizada
                else "Te diste de baja. Liberaste tu cupo."
            )
        },
    )


@router.get("/home")
def home(
    request: Request,
    user: User = Depends(requiere_roles("estudiante")),
    db: Session = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    mine = services.inscripcion.my_actividades(db, user.id)
    proximas = [
        a
        for a in mine
        if to_utc_datetime(a.fecha_fin) >= now
    ]
    progreso = services.credits.progress(db, user.id)
    historial = services.consultas_comunes.completed_actividades(db, user.id)
    encuestas_pendientes = services.credits.pending_survey_activities(db, user.id)
    return render(
        request, "student/home.html", user=user, db=db,
        proximas=proximas, progreso=progreso, historial=historial,
        encuestas_pendientes=encuestas_pendientes,
    )
