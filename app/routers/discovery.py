"""E-02 Discovery & exploration of actividades (student-facing)."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Depends, Form, HTTPException, Request, status
from sqlalchemy.orm import Session
from starlette.templating import _TemplateResponse

from app.database import get_db
from app.models import TIPO_PRESENCIAL, TIPO_VIRTUAL, User
from app.security import current_user_required, requiere_roles
from app import services
from app.templating import build_sort_links, redirect_to, render

router = APIRouter()


@router.get("/actividades")
def list_actividades(
    request: Request,
    tipo: str = "",
    fecha: str = "",
    min_creditos: str = "",
    solo_con_cupo: str = "",
    sort: str = "",
    direction: str = "",
    user: User = Depends(current_user_required),
    db: Session = Depends(get_db)
) -> _TemplateResponse:
    sort = sort if sort in {"nombre", "fecha", "cupo"} else ""
    defaults = {"nombre": "asc", "fecha": "desc", "cupo": "desc"}
    direction = direction if direction in {"asc", "desc"} else defaults.get(sort, "")
    try:
        min_cred = Decimal(min_creditos) if min_creditos else None
    except InvalidOperation:
        min_cred = None
    if min_cred is not None and (not min_cred.is_finite() or min_cred < 0.5):
        min_cred = None
    items = services.actividades.listar_disponibles(
        db,
        carrera_id=user.carrera_id,
        tipo=tipo or None,
        fecha=fecha or None,
        min_creditos=min_cred,
        solo_con_cupo=bool(solo_con_cupo),
        orden=sort or None,
        direccion=direction or None,
    )
    enrolled_ids = {a.id for a in services.inscripcion.my_actividades(db, user.id)}
    suscriptas_ids = (
        services.notificaciones_cupo.suscripciones_activas(
            db, user.id, [actividad.id for actividad in items]
        )
        if user.rol == "estudiante"
        else set()
    )
    rows = [
        {
            "a": actividad,
            "cupo": services.actividades.cupo_info(db, actividad),
            "enrolled": actividad.id in enrolled_ids,
            "suscripto": actividad.id in suscriptas_ids,
            "baja_penalizada_previa": (
                services.inscripcion.baja_penalizada_previa(
                    db, actividad, user.id
                )
                if user.rol == "estudiante"
                else False
            ),
        }
        for actividad in items
    ]
    return render(
        request, "student/actividades.html", user=user, db=db,
        rows=rows,
        filtros={"tipo": tipo, "fecha": fecha, "min_creditos": min_creditos, "solo_con_cupo": solo_con_cupo,},
        tipos=[TIPO_PRESENCIAL, TIPO_VIRTUAL],
        sort=sort,
        direction=direction,
        sort_links=build_sort_links(
            request,
            "list_actividades",
            ("nombre", "fecha", "cupo"),
            sort,
            direction,
            defaults,
        ),
    )


@router.post(
    "/actividades/{actividad_id}/notificaciones-cupo",
    name="alternar_suscripcion_cupo",
)
def alternar_suscripcion_cupo(
    request: Request,
    actividad_id: int,
    activar: bool = Form(...),
    user: User = Depends(requiere_roles("estudiante")),
    db: Session = Depends(get_db),
):
    try:
        activo, titulo = services.notificaciones_cupo.alternar_suscripcion(
            db, user, actividad_id, activar
        )
    except services.notificaciones_cupo.ActividadNoEncontradaError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except services.notificaciones_cupo.SuscripcionCupoError as exc:
        return redirect_to(
            request,
            "list_actividades",
            query_params={"err": str(exc)},
        )

    mensaje = (
        f"Te avisaremos si se libera un cupo en {titulo}"
        if activo
        else f"Notificaciones para {titulo} desactivadas"
    )
    return redirect_to(
        request,
        "list_actividades",
        query_params={"msg": mensaje},
    )


def _contexto_detalle(db: Session, actividad_id: int, user: User) -> dict:
    actividad = services.actividades.get(db, actividad_id)
    if actividad is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Actividad no encontrada",
        )
    if actividad.estado != "publicada":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="La actividad no está disponible.",
        )

    cupo = services.actividades.cupo_info(db, actividad)
    enrolled = services.consultas_comunes.is_enrolled(db, actividad_id, user.id)
    asistencia_validada = services.consultas_comunes.asistencia_validada(
        db, actividad_id, user.id
    )
    suscripto = (
        actividad_id
        in services.notificaciones_cupo.suscripciones_activas(
            db, user.id, [actividad_id]
        )
        if user.rol == "estudiante"
        else False
    )
    return {
        "a": actividad,
        "cupo": cupo,
        "enrolled": enrolled,
        "asistencia_validada": asistencia_validada,
        "penalizacion_baja": (
            enrolled
            and not asistencia_validada
            and services.inscripcion.cancellation_penalty_applies(actividad)
        ),
        "baja_penalizada_previa": services.inscripcion.baja_penalizada_previa(
            db, actividad, user.id
        ),
        "inscripcion_cerrada": actividad.inscripcion_cerrada,
        "suscripto": suscripto,
    }


@router.get("/actividades/{actividad_id}/modal", name="actividad_detail_modal")
def actividad_detail_modal(
    request: Request,
    actividad_id: int,
    user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
):
    contexto = _contexto_detalle(db, actividad_id, user)
    return render(
        request,
        "student/_actividad_detalle.html",
        user=user,
        db=db,
        **contexto,
    )


@router.get("/actividades/{actividad_id}")
def actividad_detail(
    request: Request,
    actividad_id: int,
    user: User = Depends(current_user_required),
    db: Session = Depends(get_db),
):
    actividad = services.actividades.get(db, actividad_id)
    if actividad is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Actividad no encontrada",
        )
    if actividad.estado != "publicada":
        return redirect_to(
            request,
            "list_actividades",
            query_params={"err": "La actividad no está disponible."},
        )
    contexto = _contexto_detalle(db, actividad_id, user)
    return render(
        request, "student/detalle.html", user=user, db=db,
        **contexto,
    )
