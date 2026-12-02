
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi import status
from sqlalchemy.orm import Session

from app import services
from app.database import get_db
from app.models import Carrera, ROL_ESTUDIANTE, User
from app.schemas.admin import CreditosRequeridosUpdate
from app.security import REQUIERE_ADMIN
from app.services.exceptions import EstudianteNoEncontradoError
from app.templating import redirect_to, render

router = APIRouter()


def _render_usuarios(
    request: Request,
    user: User,
    db: Session,
    *,
    busqueda: str = "",
    errores: list | None = None,
    err: str | None = None,
    crear_nombre: str = "",
    crear_apellido: str = "",
    crear_email: str = "",
):
    estudiantes = (
        services.identity.search_students(db, busqueda)
        if busqueda
        else []
    )
    return render(
        request,
        "admin/usuarios.html",
        user=user,
        db=db,
        estudiantes=estudiantes,
        carreras=services.carreras.get_carreras(db),
        busqueda=busqueda,
        errores=errores or [],
        form_error=err,
        crear_nombre=crear_nombre,
        crear_apellido=crear_apellido,
        crear_email=crear_email,
    )


@router.get("")
def crear_usuarios(
    request: Request,
    q: str = Query("", max_length=120),
    user: User = Depends(REQUIERE_ADMIN),
    db: Session = Depends(get_db),
):
    return _render_usuarios(request, user, db, busqueda=q.strip())


@router.post("/crear", name="crear_usuario_manual")
def crear_usuario_manual(
    request: Request,
    background_tasks: BackgroundTasks,
    nombre: str = Form(...),
    apellido: str = Form(...),
    email: str = Form(...),
    user: User = Depends(REQUIERE_ADMIN),
    db: Session = Depends(get_db),
):
    try:
        usuario, notificacion_mail = services.identity.crear_usuario_manual(
            db,
            nombre,
            apellido,
            email,
        )
    except ValueError as exc:
        response = _render_usuarios(
            request,
            user,
            db,
            err=str(exc),
            crear_nombre=nombre,
            crear_apellido=apellido,
            crear_email=email,
        )
        response.status_code = 400
        return response

    background_tasks.add_task(
        services.mailing.enviar_mails_verificacion,
        [notificacion_mail],
        motivo=services.mailing.MotivoEmail.ALTA_INICIAL,
    )
    return redirect_to(
        request,
        "crear_usuarios",
        query_params={
            "msg": f"Usuario {usuario.email} creado. Se enviaron sus credenciales por correo."
        },
    )


@router.post("/import")
async def generacion_usuarios(
    request: Request,
    background_tasks: BackgroundTasks,
    archivo: UploadFile = File(...),
    user: User = Depends(REQUIERE_ADMIN),
    db: Session = Depends(get_db),
):
    try:
        df = await services.inscripcion.leer_tabla_usuarios(archivo)
        services.inscripcion.validar_datos_usuarios(df)
        retorno = services.identity.procesar_carga_masiva(db=db, df=df)
        usuarios_creados = retorno.get('usuarios_creados',[])
        cant_usuarios_creados = len(usuarios_creados)
        errores = retorno.get('errores',[])
        notificaciones_mail = retorno.get('notificaciones_mail', [])

        if errores:
            response = _render_usuarios(
                request,
                user,
                db,
                errores=errores,
                err=f"Se detectaron {len(errores)} filas con errores. Por favor corregilas y reintentá.",
            )
            response.status_code = 400
            return response
        if usuarios_creados:
            # mailing
            background_tasks.add_task(
                services.mailing.enviar_mails_verificacion,
                notificaciones_mail,
                motivo=services.mailing.MotivoEmail.ALTA_INICIAL,
            )

    except ValueError as e:
        response = _render_usuarios(request, user, db, err=str(e))
        response.status_code = 400
        return response
    return redirect_to(
        request, "crear_usuarios",
        query_params={"msg": f"Creados {cant_usuarios_creados} usuarios nuevos."},
    )


@router.post("/{estudiante_id}/actualizar")
def actualizar_usuario(
    request: Request,
    estudiante_id: int,
    nombre: str = Form(...),
    apellido: str = Form(...),
    carrera_id: str = Form(""),
    q: str = Form(""),
    user: User = Depends(REQUIERE_ADMIN),
    db: Session = Depends(get_db),
):
    estudiante = db.get(User, estudiante_id)
    if estudiante is None or estudiante.rol != ROL_ESTUDIANTE or estudiante.estudiante is None:
        raise HTTPException(status_code=404, detail="Estudiante no encontrado.")

    nombre = nombre.strip()
    apellido = apellido.strip()
    if not nombre or not apellido or len(nombre) > 120 or len(apellido) > 120:
        return redirect_to(
            request,
            "crear_usuarios",
            query_params={"err": "Nombre y apellido son obligatorios y deben tener hasta 120 caracteres.", "q": q},
        )

    carrera: Carrera | None = None
    if carrera_id:
        try:
            carrera = db.get(Carrera, int(carrera_id))
        except ValueError:
            carrera = None
        if carrera is None:
            return redirect_to(
                request,
                "crear_usuarios",
                query_params={"err": "Seleccioná una carrera válida.", "q": q},
            )

    estudiante.nombre = nombre
    estudiante.apellido = apellido
    estudiante.estudiante.carrera = carrera
    db.commit()
    return redirect_to(
        request,
        "crear_usuarios",
        query_params={"msg": "Datos del estudiante actualizados.", "q": q},
    )


@router.patch("/{estudiante_id}/creditos-requeridos")
@router.put("/{estudiante_id}/creditos-requeridos")
def actualizar_creditos_requeridos(
    estudiante_id: int,
    payload: CreditosRequeridosUpdate,
    user: User = Depends(REQUIERE_ADMIN),
    db: Session = Depends(get_db),
):
    try:
        estudiante, _changed = services.credit_history.update_required_credits(
            db,
            estudiante_id,
            user.id,
            payload.creditos_requeridos,
            payload.motivo,
        )
    except EstudianteNoEncontradoError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    account = estudiante.user
    return {
        "id": account.id,
        "email": account.email,
        "nombre": account.nombre,
        "apellido": account.apellido,
        "carrera_id": estudiante.carrera_id,
        "creditos_requeridos": float(estudiante.creditos_requeridos),
    }


@router.get(
    "/{estudiante_id}/creditos/historial",
    name="historial_creditos_estudiante",
)
def historial_creditos_estudiante(
    request: Request,
    estudiante_id: int,
    tipo: Literal["all", "adjustments", "activities"] = Query("all"),
    limite: int = Query(100, ge=1, le=500),
    user: User = Depends(REQUIERE_ADMIN),
    db: Session = Depends(get_db),
):
    try:
        student, summary, events = services.credit_history.get_student_credit_history(
            db,
            estudiante_id,
            event_type=tipo,
            limit=limite,
        )
    except EstudianteNoEncontradoError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    return render(
        request,
        "admin/historial_creditos.html",
        user=user,
        db=db,
        estudiante=student,
        resumen=summary,
        eventos=events,
        tipo=tipo,
        limite=limite,
    )




@router.post("/{estudiante_id}/reenviar_credenciales")
async def reenviar_credenciales(
    estudiante_id: int,
    request: Request,
    background_tasks: BackgroundTasks,
    user: User = Depends(REQUIERE_ADMIN),
    db: Session = Depends(get_db),
):
    estudiante = db.get(User, estudiante_id)
    if estudiante is None:
        return redirect_to(
            request,
            "crear_usuarios",
            query_params={"err": "No se encontró el usuario seleccionado."},
        )

    background_tasks.add_task(
        services.mailing.reenviar_credenciales_async,
        user_id=estudiante.id,
    )

    return redirect_to(
        request,
        "crear_usuarios",
        query_params={
            "msg": f"Se regeneró y puso en cola el reenvío de credenciales para {estudiante.email}."
        },
    )