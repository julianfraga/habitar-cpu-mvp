from pathlib import Path
from unittest.mock import MagicMock

from app.config import settings
from scripts import reset_db


def test_reset_runs_migrations_before_seeding(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(
        settings,
        "DATABASE_URL",
        "postgresql+psycopg://localhost/habitar_test",
    )
    monkeypatch.setattr("builtins.input", lambda _prompt: "y")

    acciones = []
    connection = MagicMock()
    connection.execute.side_effect = lambda *_args: acciones.append("drop_schema")
    engine = MagicMock()
    engine.begin.return_value.__enter__.return_value = connection
    monkeypatch.setattr(reset_db, "engine", engine)

    session = MagicMock()
    session_context = MagicMock()
    session_context.__enter__.return_value = session
    monkeypatch.setattr(
        reset_db,
        "SessionLocal",
        MagicMock(return_value=session_context),
    )

    def upgrade(config, revision):
        acciones.append("migrate")
        assert Path(config.config_file_name) == (
            Path(reset_db.__file__).resolve().parents[1] / "alembic.ini"
        )
        assert revision == "head"

    monkeypatch.setattr(reset_db.command, "upgrade", upgrade)
    monkeypatch.setattr(
        reset_db,
        "seed_all",
        lambda db: acciones.append("seed") if db is session else None,
    )

    reset_db.reset_database()

    assert acciones == ["drop_schema", "drop_schema", "migrate", "seed"]
    session_context.__exit__.assert_called_once()


def test_reset_does_not_run_in_production(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "prod")
    engine = MagicMock()
    monkeypatch.setattr(reset_db, "engine", engine)
    migration = MagicMock()
    monkeypatch.setattr(reset_db.command, "upgrade", migration)

    reset_db.reset_database()

    engine.begin.assert_not_called()
    migration.assert_not_called()


def test_reset_does_not_run_against_remote_database_in_dev(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "dev")
    monkeypatch.setattr(
        settings,
        "DATABASE_URL",
        "postgresql+psycopg://db-localhost.example.org/habitar",
    )
    engine = MagicMock()
    monkeypatch.setattr(reset_db, "engine", engine)
    migration = MagicMock()
    monkeypatch.setattr(reset_db.command, "upgrade", migration)

    reset_db.reset_database()

    engine.begin.assert_not_called()
    migration.assert_not_called()
