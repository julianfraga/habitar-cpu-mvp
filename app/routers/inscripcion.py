"""E-03 Inscription, E-04 'Mis próximas actividades', E-07 progress, in-app notifications."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.security import requiere_roles
from app import services
from app.services.parsing import to_local_datetime, to_utc_datetime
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
    except services.inscripcion.ActividadNoEncontradaError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except services.inscripcion.EnrollError as exc:
        return redirect_to(
            request, "list_actividades",
            query_params={"err": str(exc)},
        )
    # Inscripcion is already durably committed by inscribir(); the confirmation
    # notification is best-effort and must not fail the (successful) inscription.
    fecha_limite_baja = to_local_datetime(
    actividad.fecha_inicio
    - timedelta(hours=settings.MARGEN_BAJA_HORAS)
    )
    lugar =  f'en {actividad.lugar }' if actividad.lugar.lower() != 'virtual' else 'de forma virtual'
    mensaje_corto = f"Inscripción confirmada: '{actividad.titulo}' el {actividad.fecha_inicio.strftime('%d/%m/%Y %H:%M')} {lugar}\n"
    mensaje_largo = (
        f"Inscripción confirmada: '{actividad.titulo}' el {actividad.fecha_inicio.strftime('%d/%m/%Y %H:%M')} {lugar}\n"
        f"Podés darte de baja sin penalización con al menos {settings.MARGEN_BAJA_HORAS} horas de anticipación (hasta {fecha_limite_baja:%H:%M} hs del día {fecha_limite_baja:%d/%m}). "
        f"Con menos de {settings.MARGEN_BAJA_HORAS} horas se suma 1 crédito requerido para completar la cursada."
        )

    services.notifications.notify_many_best_effort(
        db,
        lambda: [
            (
                user,
                mensaje_corto,
                mensaje_largo,
            )
        ],
        email_subject="Confirmación de inscripción",
        motivo_correo=services.mailing.MotivoEmail.CONFIRMACION_INSCRIPCION,
        context=f"confirmación de inscripción user={user.id} actividad={actividad.id}",
    )

    return redirect_to(
        request, "list_actividades",
        query_params={
            "msg": "¡Inscripción confirmada! Te enviamos un mail.",
            "notice": (
                f"Podés darte de baja sin penalización con al menos "
                f"{settings.MARGEN_BAJA_HORAS} horas de anticipación "
                f"(hasta {fecha_limite_baja:%H:%M} hs del día "
                f"{fecha_limite_baja:%d/%m}). "
                f"Con menos de {settings.MARGEN_BAJA_HORAS} horas se suma "
                "1 crédito requerido para completar la cursada"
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
    except services.inscripcion.ActividadNoEncontradaError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except services.inscripcion.EnrollError as exc:
        return redirect_to(
            request, "list_actividades",
            query_params={"err": str(exc)},
        )
    return redirect_to(
        request, "list_actividades",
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
