# Habitar Digital

Plataforma web para organizar actividades del Módulo Habitar del Curso de
Preparación Universitaria (CPU) de la UNSAM. Centraliza publicación de
actividades, inscripción, asistencia y seguimiento de créditos.

## Demo

> **https://habitar-cpu.onrender.com**
>
> En el plan gratuito de Render, el servicio puede hibernar y demorar unos
> segundos en responder al primer acceso.

Las cuentas y actividades de prueba del entorno público dependen de datos
precargados en su base. El seed del proyecto no genera esas cuentas ni un
conjunto de actividades demo. Solicitá credenciales vigentes al equipo.

## Guías

- [Desarrollo, configuración y operación](docs/INSTRUCTIVO_DESARROLLO.md)
- [Uso para coordinación/Admin](docs/INSTRUCTIVO_ADMIN.md)
- [Uso para estudiantes](docs/INSTRUCTIVO_ESTUDIANTE.md)
- [Reglas de edición, inscripciones y bajas](INSTRUCTIVO.md)

## Funcionalidad

- **Coordinación:** administra actividades, estudiantes, carreras, preguntas
  frecuentes y mensajes; registra o revoca asistencia y consulta analíticas.
- **Estudiantes:** exploran actividades, se inscriben, registran asistencia,
  responden encuestas y consultan créditos, notificaciones y perfil.
- **Docentes:** consultan las actividades asignadas, presentan el QR de
  asistencia y gestionan el cierre de la ventana.
- La inscripción controla cupos; la asistencia se registra con QR o código de
  seis dígitos. Los créditos pueden quedar pendientes hasta responder una
  encuesta obligatoria.

No hay alta pública de estudiantes ni integración en vivo con SIU Guaraní:
coordinación crea las cuentas manualmente o mediante archivo CSV/XLSX.

## Stack y estructura

- Python 3.13, FastAPI, SQLAlchemy 2, Alembic y PostgreSQL.
- Vistas Jinja2, CSS/JavaScript propios y recursos de frontend servidos por CDN.
- APScheduler ejecuta recordatorios, tareas de asistencia y resúmenes para
  coordinación dentro del proceso web.

```text
app/
  main.py          aplicación FastAPI y middleware
  config.py        configuración desde entorno y .env
  models/          modelos SQLAlchemy
  routers/         endpoints agrupados por dominio y rol
  services/        reglas de negocio, notificaciones y correo
  templates/       vistas Jinja2
  static/          CSS y JavaScript
alembic/           migraciones de base de datos
scripts/           herramientas locales de mantenimiento
tests/             pruebas
```

## Inicio rápido en Windows

Requiere Python 3.13 y una instancia PostgreSQL accesible. SQLite no está
soportado por la configuración actual del engine.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Editá `.env`: configurá `DATABASE_URL` con una base PostgreSQL de desarrollo,
`SECRET_KEY`, `DEMO_PASSWORD` y `PUBLIC_BASE_URL=http://127.0.0.1:8000`.
Usá `ENVIRONMENT=development` para registrar los correos en la consola durante
el desarrollo.

```powershell
alembic upgrade head
python -m app.seed
uvicorn app.main:app --reload
```

Abrí `http://127.0.0.1:8000`. Los detalles de configuración, pruebas,
migraciones y despliegue están en la [guía de desarrollo](docs/INSTRUCTIVO_DESARROLLO.md).

## Despliegue en Render

El blueprint de [`render.yaml`](render.yaml) usa Docker. Configurá `DATABASE_URL`,
`DEMO_PASSWORD` y `PUBLIC_BASE_URL` en Render. El blueprint genera `SECRET_KEY`;
para entregar correos reales también hacen falta las cuatro variables `GMAIL_*`.
El contenedor ejecuta `alembic upgrade head` y `python -m app.seed` antes de
iniciar Uvicorn.

El health check `/healthz` confirma que responde la aplicación, pero no verifica
la conexión con la base. Consultá [la guía de operación](docs/INSTRUCTIVO_DESARROLLO.md)
antes de desplegar o escalar.

## Límites conocidos de la demo

- La base demo debe precargarse por separado; `app.seed` no genera usuarios de
  estudiante/docente/director ni actividades de ejemplo.
- Los correos reales requieren credenciales OAuth de Gmail. En
  `ENVIRONMENT=development` se registran en la consola, no se envían.
- Los formularios no tienen tokens anti-CSRF. Los recursos de frontend externos
  no tienen SRI configurado.
- La aplicación no tiene scheduler distribuido; operala con una sola instancia
  web para evitar duplicar tareas periódicas.
