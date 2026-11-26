from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.estudiante import Estudiante
    from app.models.user import User


class AuditoriaCreditosRequeridos(Base):
    __tablename__ = "auditoria_creditos_requeridos"
    __table_args__ = (
        CheckConstraint(
            "creditos_anteriores > 0 AND "
            "creditos_anteriores * 2 = "
            "CAST(creditos_anteriores * 2 AS INTEGER)",
            name="ck_auditoria_creditos_anteriores_medio",
        ),
        CheckConstraint(
            "creditos_nuevos > 0 AND "
            "creditos_nuevos * 2 = "
            "CAST(creditos_nuevos * 2 AS INTEGER)",
            name="ck_auditoria_creditos_nuevos_medio",
        ),
        Index(
            "ix_auditoria_creditos_requeridos_estudiante_timestamp",
            "estudiante_id",
            "timestamp",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    actor_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    estudiante_id: Mapped[int] = mapped_column(
        ForeignKey("estudiantes.user_id", ondelete="RESTRICT"),
        nullable=False,
    )
    creditos_anteriores: Mapped[Decimal] = mapped_column(
        Numeric(8, 1),
        nullable=False,
    )
    creditos_nuevos: Mapped[Decimal] = mapped_column(
        Numeric(8, 1),
        nullable=False,
    )
    motivo: Mapped[str] = mapped_column(Text, nullable=False)

    actor: Mapped["User"] = relationship(foreign_keys=[actor_user_id])
    estudiante: Mapped["Estudiante"] = relationship(foreign_keys=[estudiante_id])
