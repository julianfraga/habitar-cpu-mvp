from pathlib import Path

from alembic import command
from alembic.config import Config

from app.config import settings
from app.database import SessionLocal, engine
from app.seed import seed_all
from sqlalchemy.engine import make_url
from sqlalchemy import text


def _base_datos_es_local() -> bool:
    url = make_url(settings.DATABASE_URL)
    return (
        url.get_backend_name() == "postgresql"
        and (url.host or "").lower() in {"localhost", "127.0.0.1", "::1"}
    )


def reset_database():
    if settings.ENVIRONMENT not in {"dev", "development"}:
        print("OPERACIÓN CANCELADA: Este script solo se permite en entorno dev.")
        return
    if not _base_datos_es_local():
        print(
            "OPERACIÓN CANCELADA: Solo se permite borrar una base PostgreSQL local."
        )
        return

    confirmacion = input(
        "⚠️  ¿Está seguro de que desea borrar la base de datos local y repopularla? [y/N]: "
    )
    if confirmacion.lower() != "y":
        print("Operación cancelada.")
        return

    print("Borrando esquema public...")
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE;"))
        conn.execute(text("CREATE SCHEMA public;"))

    print("Ejecutando migraciones...")
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "head")

    print("Ejecutando seed...")
    with SessionLocal() as db:
        seed_all(db)
    print("✅ Base de datos reiniciada con éxito.")


if __name__ == "__main__":
    reset_database()