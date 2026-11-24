"""E-04 (US-15) FAQ: public read + coordination management."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request
from sqlalchemy.orm import Session

from app import services
from app.database import get_db
from app.models import User
from app.security import current_user_required, requiere_roles
from app.templating import redirect_to, render

router = APIRouter()
admin_faq_router = APIRouter()


@router.get("/faq")
def faq_list(request: Request, user: User = Depends(current_user_required), db: Session = Depends(get_db)):
    items, categories = services.faq.listar_faqs(db)
    return render(request, "shared/faq.html", user=user, db=db, items=items, categories=categories)


@admin_faq_router.get("")
def faq_admin(request: Request, user: User = Depends(requiere_roles("coordinacion")), db: Session = Depends(get_db)):
    items, categories = services.faq.listar_faqs(db)
    return render(request, "admin/faq.html", user=user, db=db, items=items, categories=categories)


@admin_faq_router.post("")
def faq_add(
    request: Request,
    pregunta: str = Form(...),
    respuesta: str = Form(...),
    categoria: str = Form(...),
    tags: str = Form(""),
    user: User = Depends(requiere_roles("coordinacion")),
    db: Session = Depends(get_db),
):
    try:
        services.faq.agregar_faq(db, pregunta, respuesta, categoria, tags)
    except services.faq.FaqError as exc:
        return redirect_to(
            request, "faq_admin",
            query_params={"err": str(exc)},
        )
    return redirect_to(
        request, "faq_admin",
        query_params={"msg": "Pregunta agregada."},
    )


@admin_faq_router.post("/{faq_id}/update", name="faq_update")
def faq_update(
    request: Request,
    faq_id: int,
    pregunta: str = Form(...),
    respuesta: str = Form(...),
    categoria_id: str = Form(""),
    tags: str = Form(""),
    user: User = Depends(requiere_roles("coordinacion")),
    db: Session = Depends(get_db),
):
    try:
        services.faq.actualizar_faq(
            db, faq_id, pregunta, respuesta, categoria_id, tags
        )
    except services.faq.FaqError as exc:
        return redirect_to(
            request, "faq_admin", query_params={"err": str(exc)}
        )
    return redirect_to(request, "faq_admin", query_params={"msg": "Pregunta actualizada."})


@admin_faq_router.post("/categorias/{categoria_id}/delete", name="faq_categoria_delete")
def faq_categoria_delete(
    request: Request,
    categoria_id: int,
    user: User = Depends(requiere_roles("coordinacion")),
    db: Session = Depends(get_db),
):
    try:
        services.faq.eliminar_categoria(db, categoria_id)
    except services.faq.FaqError as exc:
        return redirect_to(
            request, "faq_admin",
            query_params={"err": str(exc)},
        )
    return redirect_to(request, "faq_admin", query_params={"msg": "Categoría eliminada."})


@admin_faq_router.post("/categorias/{categoria_id}/update", name="faq_categoria_update")
def faq_categoria_update(
    request: Request,
    categoria_id: int,
    nombre: str = Form(...),
    user: User = Depends(requiere_roles("coordinacion")),
    db: Session = Depends(get_db),
):
    try:
        services.faq.actualizar_categoria(db, categoria_id, nombre)
    except services.faq.FaqError as exc:
        return redirect_to(
            request, "faq_admin",
            query_params={"err": str(exc)},
        )
    return redirect_to(request, "faq_admin", query_params={"msg": "Categoría actualizada."})


@router.post("/faq/contacto", name="faq_contacto")
def faq_contacto(
    request: Request,
    categoria_id: int = Form(...),
    cuerpo: str = Form(...),
    busqueda: str = Form(...),
    user: User = Depends(requiere_roles("estudiante")),
    db: Session = Depends(get_db),
):
    try:
        services.faq.enviar_contacto(
            db, user.id, categoria_id, cuerpo, busqueda
        )
    except services.faq.FaqError as exc:
        return redirect_to(
            request, "faq_list",
            query_params={"err": str(exc)},
        )

    return redirect_to(
        request, "faq_list",
        query_params={"msg": "Tu mensaje fue enviado a coordinación."},
    )


@admin_faq_router.post("/{faq_id}/delete")
def faq_delete(
    request: Request,
    faq_id: int,
    user: User = Depends(requiere_roles("coordinacion")),
    db: Session = Depends(get_db),
):
    services.faq.eliminar_faq(db, faq_id)
    return redirect_to(
        request, "faq_admin",
        query_params={"msg": "Pregunta eliminada."},
    )
