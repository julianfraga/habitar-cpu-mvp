from fastapi import APIRouter
from app.routers import (
    asistencia,
    auth,
    discovery,
    faq,
    inscripcion,
    notificaciones,
    perfil,
)
from app.routers.admin import admin_router
# Router raíz que agrupa TODA la API
main_router = APIRouter()

# Incluir routers públicos/generales

main_router.include_router(asistencia.router, tags=["Asistencia"])
main_router.include_router(auth.router, tags=["Autenticación"])
main_router.include_router(discovery.router, tags=["Actividades"])
main_router.include_router(faq.router, tags=["FAQ"])
main_router.include_router(inscripcion.router, tags=["Inscripción"])
main_router.include_router(notificaciones.router, tags=["Notificaciones"])
main_router.include_router(perfil.router, tags=["Perfil"])


# Incluir el router de administración (ya trae su /admin, tags y dependencias)
main_router.include_router(admin_router)