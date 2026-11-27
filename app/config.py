"""Application settings loaded from environment / .env."""
import logging
import os
import secrets

from dotenv import load_dotenv

load_dotenv()

# Session cookies are signed with SECRET_KEY. Never sign with a weak/guessable value:
# anyone who knows the key can forge a session and impersonate any rol. We reject not
# just exact placeholders but any low-entropy or placeholder-style key (too short, or
# containing words like "change"/"secret"/"example"). A near-miss like
# "dev-secret-change-me-7f3a..." must NOT pass. When rejected, fall back to a random
# ephemeral key (secure, but sessions reset on restart / differ per worker) and warn.
_WEAK_MARKERS = ("change", "secret", "placeholder", "example")


def _is_weak_secret(raw: str) -> bool:
    if len(raw) < 32:
        return True
    low = raw.lower()
    return any(marker in low for marker in _WEAK_MARKERS)


def _resolve_secret_key() -> str:
    raw = os.getenv("SECRET_KEY", "").strip()
    if _is_weak_secret(raw):
        logging.getLogger("habitar.config").warning(
            "SECRET_KEY is unset, too short, or a placeholder-style value; using a random "
            "ephemeral key. Set a strong SECRET_KEY (e.g. `python -c \"import secrets; "
            "print(secrets.token_urlsafe(32))\"`) for stable, multi-worker sessions."
        )
        return secrets.token_urlsafe(32)
    return raw


def _normalize_db_url(url: str) -> str:
    """Ensure SQLAlchemy uses the psycopg (v3) driver."""
    if not url:
        return url
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


def _integer_setting(name: str, default: int) -> int:
    raw = os.getenv(name, str(default)).strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ValueError(f"{name} debe ser un número entero.") from None
    if value < 0:
        raise ValueError(f"{name} no puede ser negativo.")
    return value


def _positive_integer_setting(name: str, default: int) -> int:
    value = _integer_setting(name, default)
    if value == 0:
        raise ValueError(f"{name} debe ser mayor que cero.")
    return value


def _hour_setting(name: str, default: int) -> int:
    value = _integer_setting(name, default)
    if value > 23:
        raise ValueError(f"{name} debe estar entre 0 y 23.")
    return value


class Settings:
    APP_NAME: str = os.getenv("APP_NAME", "Módulo Habitar")
    PUBLIC_BASE_URL: str = os.getenv(
        "PUBLIC_BASE_URL", ""
    ).rstrip("/")
    DATABASE_URL: str = _normalize_db_url(os.getenv("DATABASE_URL", ""))
    
    # Entorno configurable con fallback explícito
    ENVIRONMENT: str = os.getenv("ENVIRONMENT", "").lower()
    DEMO_PASSWORD: str = os.getenv("DEMO_PASSWORD", "").strip()

    @property
    def IS_PRODUCTION(self) -> bool:
        """Determina si la app corre en producción (por variable o por host de DB)."""
        if self.ENVIRONMENT in ("production", "prod"):
            return True
        # Salvaguarda adicional: si la URL no es local, asumirlo como producción
        db_url = self.DATABASE_URL.lower()
        is_local = "localhost" in db_url or "127.0.0.1" in db_url or "sqlite" in db_url
        return not is_local and bool(db_url)
    @property
    def IS_TESTING(self) -> bool:
        """Determina si la app corre en producción (por variable o por host de DB)."""
        if self.ENVIRONMENT in ("test", "testing"):
            return True
        # Salvaguarda adicional: si la URL no es local, asumirlo como producción
        db_url = self.DATABASE_URL.lower()
        is_local = "localhost" in db_url or "127.0.0.1" in db_url or "sqlite" in db_url
        return not is_local and bool(db_url)
    
    SECRET_KEY: str = _resolve_secret_key()
    SESSION_HTTPS_ONLY: bool = os.getenv("SESSION_HTTPS_ONLY", "").lower() in ("1", "true", "yes")
    GMAIL_CLIENT_ID: str = os.getenv("GMAIL_CLIENT_ID", "").strip()
    GMAIL_CLIENT_SECRET: str = os.getenv("GMAIL_CLIENT_SECRET", "").strip()
    GMAIL_REFRESH_TOKEN: str = os.getenv("GMAIL_REFRESH_TOKEN", "").strip()
    GMAIL_SENDER: str = os.getenv("GMAIL_SENDER", "").strip()
    SMTP_MAX_POR_HORA:int = _integer_setting("SMTP_MAX_POR_HORA", 450)
    SMTP_MAX_DIARIO:int = _integer_setting("SMTP_MAX_DIARIO", 1800)
    MARGEN_BAJA_HORAS: int = _integer_setting("MARGEN_BAJA_HORAS", 24)
    RECORDATORIO_ACTIVIDAD_HORAS: int = _positive_integer_setting(
        "RECORDATORIO_ACTIVIDAD_HORAS", 48
    )
    CIERRE_INSCRIPCIONES_HORAS: int = _integer_setting(
        "CIERRE_INSCRIPCIONES_HORAS", 1
    )
    UMBRAL_REPROGRAMACION_HORAS: int = _integer_setting(
        "UMBRAL_REPROGRAMACION_HORAS", 48
    )
    UMBRAL_ANTICIPACION_REPROGRAMACION_DIAS: int = _integer_setting(
        "UMBRAL_ANTICIPACION_REPROGRAMACION_DIAS", 5
    )
    CONSULTAS_RESUMEN_INTERVALO_DIAS: int = _positive_integer_setting(
        "CONSULTAS_RESUMEN_INTERVALO_DIAS", 1
    )
    CONSULTAS_RESUMEN_HORA_CIERRE: int = _hour_setting(
        "CONSULTAS_RESUMEN_HORA_CIERRE", 6
    )

settings = Settings()
