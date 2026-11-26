from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class MotivoEmail(StrEnum):
    RESTABLECIMIENTO_CONTRASENA = "restablecimiento_contrasena"
    ALTA_INICIAL = "alta_inicial"
    REENVIO_CREDENCIALES = "reenvio_credenciales"
    DETALLES_CIERRE_ASISTENCIA = "detalles_cierre_asistencia"
    RECORDATORIO_ACTIVIDAD = "recordatorio_actividad"
    CONFIRMACION_INSCRIPCION = "confirmacion_inscripcion"
    ACTIVIDAD_CANCELADA_REPUBLICADA = "actividad_cancelada_republicada"
    ACTIVIDAD_ACTUALIZADA = "actividad_actualizada"
    REVOCACION_PENALIZACION = "revocacion_penalizacion"
    RESUMEN_CONSULTAS = "resumen_consultas"
    CUPO_LIBERADO = "cupo_liberado"


MOTIVOS_EMAIL = {
    MotivoEmail.RESTABLECIMIENTO_CONTRASENA: (
        "Código de restablecimiento de contraseña"
    ),
    MotivoEmail.ALTA_INICIAL: "Alta inicial de cuenta",
    MotivoEmail.REENVIO_CREDENCIALES: "Reenvío de credenciales",
    MotivoEmail.DETALLES_CIERRE_ASISTENCIA: "Datos de cierre y asistencia",
    MotivoEmail.RECORDATORIO_ACTIVIDAD: "Recordatorio de actividad",
    MotivoEmail.CONFIRMACION_INSCRIPCION: "Confirmación de inscripción",
    MotivoEmail.ACTIVIDAD_CANCELADA_REPUBLICADA: (
        "Actividad cancelada y republicada"
    ),
    MotivoEmail.ACTIVIDAD_ACTUALIZADA: "Cambio en actividad inscripta",
    MotivoEmail.REVOCACION_PENALIZACION: "Revocación de penalización",
    MotivoEmail.RESUMEN_CONSULTAS: "Resumen periódico de consultas",
    MotivoEmail.CUPO_LIBERADO: "Notificación de cupo liberado",
}


class RemitenteEmail(Base):
    __tablename__ = "remitentes_email"
    __table_args__ = (
        UniqueConstraint("direccion", name="uq_remitentes_email_direccion"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    direccion: Mapped[str] = mapped_column(String(320), nullable=False)


class CatalogoMotivoEmail(Base):
    __tablename__ = "motivos_email"
    __table_args__ = (UniqueConstraint("codigo", name="uq_motivos_email_codigo"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    codigo: Mapped[str] = mapped_column(String(64), nullable=False)
    descripcion: Mapped[str] = mapped_column(String(160), nullable=False)


class RegistroEmail(Base):
    __tablename__ = "registro_emails"
    __table_args__ = (
        CheckConstraint(
            "estado IN ('pendiente', 'enviado', 'fallido')",
            name="ck_registro_emails_estado",
        ),
        Index(
            "ix_registro_emails_remitente_fecha", "remitente_id", "fecha"
        ),
        Index("ix_registro_emails_destinatario_user_id", "destinatario_user_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    remitente_id: Mapped[int] = mapped_column(
        ForeignKey("remitentes_email.id", ondelete="RESTRICT"), nullable=False
    )
    destinatario_email: Mapped[str] = mapped_column(String(320), nullable=False)
    destinatario_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    motivo_id: Mapped[int] = mapped_column(
        ForeignKey("motivos_email.id", ondelete="RESTRICT"), nullable=False
    )
    fecha: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    estado: Mapped[str] = mapped_column(
        String(12), nullable=False, server_default="pendiente"
    )
