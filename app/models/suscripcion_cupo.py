from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.actividad import Actividad
from app.models.user import User


class SuscripcionCupo(Base):
    __tablename__ = "suscripciones_cupo"
    __table_args__ = (
        UniqueConstraint(
            "actividad_id",
            "user_id",
            name="uq_suscripciones_cupo_actividad_usuario",
        ),
        Index("ix_suscripciones_cupo_actividad_activo", "actividad_id", "activo"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    actividad_id: Mapped[int] = mapped_column(
        ForeignKey("actividades.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    activo: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    actividad: Mapped[Actividad] = relationship()
    user: Mapped[User] = relationship()
