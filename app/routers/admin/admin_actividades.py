"""E-08 Actividad management (coordination backoffice)."""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request,status
from fastapi.responses import RedirectResponse, Response
from sqlalchemy.orm import Session
from starlette.templating import _TemplateResponse
import io
import pandas as pd
from app.database import get_db
from app.models import (
    ESTADO_CANCELADA,
    ESTADO_PUBLICADA,
    TIPO_PRESENCIAL,
    TIPO_VIRTUAL,
    Actividad,
    User
)
from app.services.consultas_comunes import get_docentes
from app.security import REQUIERE_ADMIN
from app import services 
from app.schemas.forms import ActividadForm
from app.services.parsing import to_utc_datetime
from app.templating import build_sort_links, redirect_to, render

router = APIRouter()


@router.get("")
def panel(
    request: Request,
    carreras_asociadas: list[str] = Query([]),
    sort: str = Query(""),
    direction: str = Query(""),
    user: User = Depends(REQUIERE_ADMIN),
    db: Session = Depends(get_db),
) -> _TemplateResponse:
    sort = sort if sort in {"nombre", "fecha", "cupo", "estado"} else ""
    defaults = {"nombre": "asc", "fecha": "desc", "cupo": "desc", "estado": "asc"}
    direction = direction if direction in {"asc", "desc"} else defaults.get(sort, "")
    items = services.actividades.list_all(
        db, carreras_ids=carreras_asociadas, orden=sort or None, direccion=direction or None
    )
    rows = [{"a": a, "cupo": services.actividades.cupo_info(db, a)} for a in items]
    resumen = {
        "publicadas": sum(1 for a in items if a.estado == ESTADO_PUBLICADA),
        "finalizadas": sum(1 for a in items if (a.estado == ESTADO_PUBLICADA and a.finalizada)),
        "canceladas": sum(1 for a in items if a.estado == ESTADO_CANCELADA),
        "vencidas": sum(1 for a in items if (a.estado != ESTADO_PUBLICADA and a.finalizada)),
        "total": len(items),
    }
    lista_carreras = services.carreras.get_carreras(db)
    return render(
        request,
        "admin/panel.html",
        user=user,
        db=db,
        rows=rows,
        resumen=resumen,
        lista_carreras=lista_carreras,
        carreras_seleccionadas=carreras_asociadas,
        sort=sort,
        direction=direction,
        sort_links=build_sort_links(
            request,
            "panel",
            ("nombre", "fecha", "cupo", "estado"),
            sort,
            direction,
            defaults,
        ),
    )


@router.get("/nueva")
def nueva(
    request: Request,
    copiar_de: int | None = Query(None),
    user: User = Depends(REQUIERE_ADMIN),
    db: Session = Depends(get_db),
):
    form_data = {}
    copiada_de = None
    if copiar_de is not None:
        copiada_de = services.actividades.get(db, copiar_de)
        if copiada_de is None:
            return redirect_to(
                request,
                "panel",
                query_params={"err": "Actividad para duplicar no encontrada."},
            )
        form_data = services.actividades.actividad_edit_form_data(copiada_de)
        form_data["fecha_inicio"] = ""
        form_data["fecha_fin"] = ""
        form_data["modo_finalizacion"] = "duracion"
    return _render_new_form(
        request,
        user,
        db,
        form_data=form_data,
        copiada_de=copiada_de,
    )


def _render_new_form(
    request: Request,
    user: User,
    db: Session,
    *,
    form_data: dict[str, object] | None = None,
    error: str | None = None,
    copiada_de: Actividad | None = None,
) -> _TemplateResponse:
    values = form_data or {}
    return render(
        request,
        "admin/form.html",
        user=user,
        db=db,
        a=None,
        docentes=get_docentes(db),
        tipos=[TIPO_PRESENCIAL, TIPO_VIRTUAL],
        lista_carreras=services.carreras.get_carreras(db),
        duracion_inicial=str(values.get("duracion") or "01:00"),
        fecha_hoy=date.today().isoformat(),
        form_data=values,
        error=error,
        copiada_de=copiada_de,
    )


@router.get("/docentes/buscar", name="buscar_docentes")
def buscar_docentes(
    q: Annotated[str, Query(min_length=2, max_length=100)],
    user: User = Depends(REQUIERE_ADMIN),
    db: Session = Depends(get_db),
) -> dict[str, list[dict[str, int | str]]]:
    coincidencias = services.actividades.buscar_docentes(db, q)
    return {
        "docentes": [
            {
                "id": docente.id,
                "nombre": docente.persona.nombre,
                "apellido": docente.persona.apellido,
                "email": services.actividades.normalizar_email_docente(
                    docente.persona.email or ""
                ),
            }
            for docente in coincidencias
        ]
    }


def _render_edit_form(
    request: Request,
    actividad: Actividad,
    user: User,
    db: Session,
    *,
    error: str | None = None,
    form_data: dict[str, object] | None = None,
) -> _TemplateResponse:
    values = services.actividades.actividad_edit_form_data(actividad)
    values.update(form_data or {})
    return render(
        request, "admin/form.html", user=user, db=db,
        a=actividad, docentes=get_docentes(db), tipos=[TIPO_PRESENCIAL, TIPO_VIRTUAL],
        lista_carreras=services.carreras.get_carreras(db),
        duracion_inicial=values["duracion"],
        fecha_hoy=date.today().isoformat(),
        error=error,
        form_data=values,
    )


@router.post("")
def crear(
    request: Request,
    form: Annotated[ActividadForm, Form()],
    user: User = Depends(REQUIERE_ADMIN),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    try:
        contexto = services.actividades.crear_contexto_actividad(form, db)
    except ValueError as exc:
        db.rollback()
        return _render_new_form(
            request,
            user,
            db,
            form_data=services.actividades.actividad_form_data(form),
            error=str(exc),
        )
    services.actividades.create(
        db,
        contexto,
        created_by=user.id,
    )
    return redirect_to(
        request, "panel",
        query_params={"msg": f"{form.titulo} publicada"},
    )

@router.get("/{actividad_id}/editar", name="editar")
def editar(request: Request, actividad_id: int, user: User = Depends(REQUIERE_ADMIN), db: Session = Depends(get_db)):
    a = services.actividades.get(db, actividad_id)
    if a is None:
        raise HTTPException(
            status_code = status.HTTP_404_NOT_FOUND,
            detail= "Actividad no encontrada"
        )
    if to_utc_datetime(a.fecha_fin) < datetime.now(timezone.utc):
        raise HTTPException(
            status_code = status.HTTP_400_BAD_REQUEST,
            detail= "La actividad ha finalizado y no puede ser editada"
        )
    return _render_edit_form(request, a, user, db)


@router.post("/{actividad_id}", name="actualizar_actividad")
def actualizar(
    request: Request,
    actividad_id: int,
    form: Annotated[ActividadForm, Form()],
    user: User = Depends(REQUIERE_ADMIN),
    db: Session = Depends(get_db),
) -> Response:
    a = services.actividades.get(db, actividad_id)
    if a is None:
        raise HTTPException(
            status_code = status.HTTP_404_NOT_FOUND,
            detail= "Actividad no encontrada"
        )
    form_data = services.actividades.actividad_form_data(form)
    try:
        contexto = services.actividades.crear_contexto_actividad(
            form, db, actividad=a
        )
    except ValueError as exc:
        db.rollback()
        return _render_edit_form(request, a, user, db, error=str(exc), form_data=form_data)

    try:
        resultado = services.activity_updates.actualizar_actividad(
            db, a, contexto, created_by=user.id
        )
    except services.activity_updates.ActivityUpdateError as exc:
        db.rollback()
        return _render_edit_form(
            request, a, user, db, error=str(exc), form_data=form_data
        )

    if resultado.nueva_actividad is not None:
        mensaje = (
            "Actividad cancelada y republicada como nueva actividad "
            f"#{resultado.nueva_actividad.id}; las bajas no recibieron penalización."
        )
    else:
        mensaje = "Actividad actualizada."
    if resultado.correos_docentes_fallidos:
        mensaje += (
            f" No se pudieron enviar {resultado.correos_docentes_fallidos} "
            "correos docentes; "
            "revisá la configuración de correo."
        )
    elif resultado.accesos_docente_renovados and resultado.correos_docentes_enviados == 0:
        mensaje += " No hay docentes con correo para enviar los nuevos accesos."
    return redirect_to(
        request, "panel",
        query_params={"msg": mensaje},
    )


@router.get("/{actividad_id}/preview")
def preview(request: Request, actividad_id: int, user: User = Depends(REQUIERE_ADMIN), db: Session = Depends(get_db)):
    a = services.actividades.get(db, actividad_id)
    if a is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Actividad no encontrada",
        )
    if request.headers.get("X-Requested-With") != "fetch":
        return redirect_to(
            request,
            "panel",
            query_params={"previsualizar": str(actividad_id)},
        )
    return render(
        request,
        "student/_actividad_detalle.html",
        user=user,
        db=db,
        a=a,
        cupo=services.actividades.cupo_info(db, a),
        enrolled=False,
        asistencia_validada=False,
        penalizacion_baja=False,
        baja_penalizada_previa=False,
        inscripcion_cerrada=a.inscripcion_cerrada,
        suscripto=False,
    )


@router.post("/{actividad_id}/publicar")
def publicar(request: Request, actividad_id: int, user: User = Depends(REQUIERE_ADMIN), db: Session = Depends(get_db)):
    a = services.actividades.get(db, actividad_id)
    if a is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Actividad no encontrada",
        )
    if a.finalizada:
        return redirect_to(
            request, "editar",
            actividad_id=actividad_id,
            query_params={
                "err": "La actividad ya finalizó, para publicar modificá las fechas de inicio y cierre"
            },
        )
    if not a.carreras_asociadas:
        return redirect_to(
            request, "panel",
            query_params={
                "err": "No se puede publicar una actividad sin carreras asociadas."
            },
        )
    services.actividades.update_estado(db, a, ESTADO_PUBLICADA)
    return redirect_to(
        request, "panel",
        query_params={"msg": "Actividad publicada. Ya es visible para los estudiantes."},
    )


@router.post("/{actividad_id}/cancelar")
def cancelar(request: Request, actividad_id: int, user: User = Depends(REQUIERE_ADMIN), db: Session = Depends(get_db)) -> RedirectResponse:
    a = services.actividades.get(db, actividad_id)
    if a is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Actividad no encontrada",
        )
    if not a.finalizada:
        services.actividades.update_estado(db, a, ESTADO_CANCELADA)
        return redirect_to(
            request, "panel",
            query_params={"msg": "Actividad cancelada."},
        )
    else:
        return redirect_to(
            request, "panel",
            query_params={"msg": "No se puede cancelar una actividad terminada"},
        )
    
@router.get("/{actividad_id}/export.csv")
def export_csv(actividad_id: int, user: User = Depends(REQUIERE_ADMIN), db: Session = Depends(get_db)):
    if services.actividades.get(db, actividad_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Actividad no encontrada",
        )
    df = services.inscripcion.inscriptos_dataframe(db, actividad_id)
    csv_bytes = df.to_csv(index=False).encode("utf-8-sig")
    return Response(
        content=csv_bytes,
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=inscriptos_{actividad_id}.csv"},
    )


@router.get("/{actividad_id}/export.xlsx")
def export_xlsx(actividad_id: int, user: User = Depends(REQUIERE_ADMIN), db: Session = Depends(get_db)):
    if services.actividades.get(db, actividad_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Actividad no encontrada",
        )
    df = services.inscripcion.inscriptos_dataframe(db, actividad_id)
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Inscriptos")
    return Response(
        content=buf.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=inscriptos_{actividad_id}.xlsx"},
    )