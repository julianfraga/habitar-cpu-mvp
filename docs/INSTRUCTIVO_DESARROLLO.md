# Guía de desarrollo y operación

Guía para preparar un entorno, ejecutar y mantener Habitar Digital. Las reglas
de reprogramación, inscripción y bajas están en [INSTRUCTIVO.md](../INSTRUCTIVO.md).

## Requisitos

- Python 3.13 (versión usada por el contenedor).
- PostgreSQL accesible. La configuración actual del engine usa el driver
  psycopg y opciones específicas de PostgreSQL; SQLite no está soportado.
- Git y PowerShell en Windows. Los comandos de abajo parten de la raíz del repo.

## Preparar y ejecutar localmente

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Editá `.env` y completá al menos `DATABASE_URL` y `DEMO_PASSWORD`. Para mantener
sesiones estables, configurá también una `SECRET_KEY` fuerte. En PowerShell se
puede generar con:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Configurá `PUBLIC_BASE_URL=http://127.0.0.1:8000` para que los enlaces de correo
apunten al entorno local, y `ENVIRONMENT=development` para registrar los
correos en la consola en lugar de enviarlos.

```powershell
alembic upgrade head
python -m app.seed
uvicorn app.main:app --reload
```

Abrí `http://127.0.0.1:8000`. `app.main` monta routers, middleware y vistas; el
lifespan inicia el scheduler. No crea el esquema: las migraciones y el seed se
ejecutan antes de Uvicorn, como indican los comandos anteriores.

## Variables de entorno

`.env.example` contiene los nombres y valores sugeridos. La aplicación carga
`.env` al importar `app.config`; los cambios requieren reiniciar el proceso.

| Variable | Requisito / default | Función |
|---|---|---|
| `DATABASE_URL` | Obligatoria | URL de PostgreSQL. Las URLs `postgres://` y `postgresql://` se normalizan al driver psycopg. |
| `SECRET_KEY` | Obligatoria en entornos persistentes | Firma de sesiones y códigos de recuperación. Si falta o parece débil, se genera una clave efímera y se emite un warning; las sesiones no sobreviven reinicios y no se conserva la misma clave entre procesos. |
| `DEMO_PASSWORD` | Obligatoria al ejecutar `app.seed` | Contraseña inicial de la cuenta de coordinación creada por el seed. El seed vuelve a establecerla al ejecutarse; definí un valor privado y tené presente este comportamiento en cada despliegue. |
| `PUBLIC_BASE_URL` | Recomendada | URL pública usada en enlaces de correo y avisos. Ejemplo local: `http://127.0.0.1:8000`. |
| `ENVIRONMENT` | Sin default | Usá exactamente `development` para que `mailing.py` registre los correos en consola. `dev` también habilita `reset_db`, pero no activa ese modo de correo. |
| `SESSION_HTTPS_ONLY` | Desactivada por defecto | Activala (`1`, `true` o `yes`) cuando el servicio se publica por HTTPS. Render la establece en `1`. |
| `GMAIL_CLIENT_ID`, `GMAIL_CLIENT_SECRET`, `GMAIL_REFRESH_TOKEN`, `GMAIL_SENDER` | Necesarias para enviar correo real | Fuera de `ENVIRONMENT=development`, el envío requiere las cuatro. Si falta alguna, el correo no se entrega. |
| `APP_NAME` | `Módulo Habitar` | Nombre mostrado por la aplicación. |
| `MARGEN_BAJA_HORAS` | `24` | Umbral de bajas sin penalización. |
| `RECORDATORIO_ACTIVIDAD_HORAS` | `48` | Anticipación de recordatorios por correo/notificación. Debe ser mayor que cero. |
| `CIERRE_INSCRIPCIONES_HORAS` | `1` | Anticipación ordinaria al inicio para cerrar inscripciones. |
| `UMBRAL_REPROGRAMACION_HORAS` | `48` | Umbral de reprogramación corta. |
| `UMBRAL_ANTICIPACION_REPROGRAMACION_DIAS` | `5` | Anticipación mínima para editar sin republicar. |
| `CONSULTAS_RESUMEN_INTERVALO_DIAS` | `1` | Frecuencia del resumen de consultas. Debe ser mayor que cero. |
| `CONSULTAS_RESUMEN_HORA_CIERRE` | `6` | Hora local de envío del resumen, entre 0 y 23. |
| `SMTP_MAX_POR_HORA`, `SMTP_MAX_DIARIO` | `450`, `1800` | Límites móviles de envíos por remitente. |

Las variables numéricas rechazan valores inválidos; la mayoría no admite
negativos. La configuración no es un secreto: no publiques `.env` ni copies sus
valores reales en tickets o documentación.

## Base de datos, migraciones y seed

- Aplicá cambios de esquema con `alembic upgrade head`.
- Para generar una migración desde cambios de modelos:

  ```powershell
  alembic revision --autogenerate -m "descripcion_del_cambio"
  ```

  Revisá y corregí la migración generada antes de aplicarla. Probala sobre una
  base descartable antes de tocar datos persistentes.
- Antes de migrar una base compartida o productiva, hacé un backup verificable.
- Si una base antigua se creó con `create_all`, verificá qué revisión refleja
  realmente. `alembic stamp` solo registra una revisión; no aplica cambios ni
  backfills. No uses `stamp head` si el esquema todavía no contiene todos los
  cambios.
- `python -m app.seed` es idempotente para carreras y motivos de correo, y crea
  una cuenta de coordinación. No crea estudiantes de demo, docentes, directores,
  actividades ni datos de prueba. El email de esa cuenta está definido en
  `app/seed.py`; revisalo antes de usar el seed para una instalación propia.
- Docker ejecuta migraciones y seed en cada arranque. Como el seed sincroniza la
  contraseña de la cuenta de coordinación con `DEMO_PASSWORD`, ese valor debe
  gestionarse con cuidado en el entorno desplegado.

### Reiniciar una base descartable

`python -m scripts.reset_db` elimina el esquema `public` completo y lo vuelve a
crear con migraciones y seed. Solo continúa si `ENVIRONMENT` es `dev` o
`development` y `DATABASE_URL` apunta a un PostgreSQL con host exactamente
`localhost`, `127.0.0.1` o `::1`; además pide confirmación. Todo otro entorno,
host o motor se rechaza. Usalo solo con datos descartables y después de verificar
la URL de conexión.

## Pruebas

`requirements.txt` contiene dependencias de ejecución, no `pytest`. Instalalo
solo en el entorno virtual de desarrollo si todavía no está disponible:

```powershell
python -m pip install pytest
python -m pytest
```

Para un cambio acotado, ejecutá primero el módulo de pruebas más cercano; luego
ampliá la suite si el resultado lo requiere. Algunas pruebas de endpoints usan
sesiones HTTP: si `SESSION_HTTPS_ONLY=1`, pueden redirigir antes de probar la
vista. En tests locales, mantené esa opción desactivada.

## Despliegue en Render

El blueprint [`render.yaml`](../render.yaml) construye el contenedor definido en
[`Dockerfile`](../Dockerfile). En Render:

1. Creá un Blueprint desde el repositorio.
2. Configurá `DATABASE_URL` con la URL PostgreSQL persistente.
3. Configurá `DEMO_PASSWORD` con una clave privada y controlada; es requerida
   por el seed y se aplica a la cuenta de coordinación en cada arranque.
4. Definí `PUBLIC_BASE_URL` con la URL HTTPS del servicio.
5. El blueprint genera `SECRET_KEY` y activa `SESSION_HTTPS_ONLY`.
6. Para correo real, configurá las cuatro variables `GMAIL_*`. Sin ellas, el
   servicio puede iniciar, pero los correos no se entregan.

El comando del contenedor aplica `alembic upgrade head`, ejecuta
`python -m app.seed` y después inicia Uvicorn en el puerto `PORT` de Render (o
8000 si no está definido). No ejecutes `reset_db` contra esta base.

`/healthz` responde `{"status": "ok"}` sin comprobar la base de datos. Un estado
saludable no garantiza que PostgreSQL o el envío de correo estén disponibles.
El plan gratuito puede hibernar y demorar en responder al primer request.

## Tareas de fondo y mantenimiento

El scheduler se inicia dentro del proceso web y programa:

- Recordatorios de actividad: cada hora; ventana configurada por
  `RECORDATORIO_ACTIVIDAD_HORAS`.
- Datos de cierre de asistencia para docentes: cada cinco minutos.
- Avisos a coordinación al alcanzar el margen de baja: cada minuto.
- Resumen de consultas: con intervalo y hora configurados, en
  `America/Argentina/Buenos_Aires`.

No hay un scheduler distribuido ni elección de líder. Operá una sola instancia
web para evitar que varios procesos dupliquen trabajos periódicos. Revisá los
logs de la aplicación para errores del scheduler, conexión a PostgreSQL y
entrega de correo.

## Límites conocidos de la versión demo

- No hay integración activa con SIU Guaraní ni alta pública de estudiantes.
- Los datos de demo requieren precarga separada del seed básico.
- No hay tokens anti-CSRF en formularios POST.
- Algunos recursos de frontend se sirven desde CDN sin SRI.
- El scheduler corre dentro del proceso web y no coordina varias instancias.
