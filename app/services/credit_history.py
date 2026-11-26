from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    AuditoriaCreditosRequeridos,
    ESTADO_CREDITOS_ACREDITADO,
    ESTADO_CREDITOS_NO_ACREDITADO,
    ESTADO_CREDITOS_PENDIENTE_ENCUESTA,
    Estudiante,
    ROL_ESTUDIANTE,
    User,
)
from app.services import consultas_comunes, credits
from app.services.exceptions import EstudianteNoEncontradoError
from app.services.parsing import to_utc_datetime

CreditEventType = Literal["all", "adjustments", "activities"]


@dataclass(frozen=True)
class CreditHistoryEvent:
    timestamp: datetime
    kind: Literal["adjustment", "activity"]
    actor_name: str | None = None
    previous_credits: Decimal | None = None
    new_credits: Decimal | None = None
    reason: str | None = None
    activity_title: str | None = None
    credits_awarded: Decimal | None = None
    activity_credits: Decimal | None = None
    status_label: str | None = None


@dataclass(frozen=True)
class StudentCreditSummary:
    required_base: Decimal
    penalty: Decimal
    required_total: Decimal
    accumulated: Decimal
    remaining: Decimal
    progress_percent: int


def _validate_credit_amount(value: object) -> Decimal:
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("Los créditos requeridos deben ser un número válido.") from None

    if (
        not amount.is_finite()
        or amount < Decimal("0.5")
        or amount % Decimal("0.5") != 0
    ):
        raise ValueError(
            "Los créditos requeridos deben ser al menos 0,5 y avanzar en pasos de 0,5."
        )
    return amount


def _validate_reason(value: str) -> str:
    reason = value.strip()
    if len(reason) < 5:
        raise ValueError("El motivo debe tener al menos 5 caracteres.")
    if len(reason) > 1000:
        raise ValueError("El motivo no puede superar los 1000 caracteres.")
    return reason


def update_required_credits(
    db: Session,
    estudiante_id: int,
    actor_user_id: int,
    creditos_nuevos: object,
    motivo: str,
) -> tuple[Estudiante, bool]:
    amount = _validate_credit_amount(creditos_nuevos)
    reason = _validate_reason(motivo)

    try:
        estudiante = db.execute(
            select(Estudiante)
            .where(Estudiante.user_id == estudiante_id)
            .with_for_update()
        ).scalar_one_or_none()
        if estudiante is None:
            raise EstudianteNoEncontradoError("Estudiante no encontrado.")

        previous = estudiante.creditos_requeridos
        if previous == amount:
            db.commit()
            return estudiante, False

        estudiante.creditos_requeridos = amount
        db.add(
            AuditoriaCreditosRequeridos(
                actor_user_id=actor_user_id,
                estudiante_id=estudiante_id,
                creditos_anteriores=previous,
                creditos_nuevos=amount,
                motivo=reason,
            )
        )
        db.commit()
        db.refresh(estudiante)
        return estudiante, True
    except Exception:
        db.rollback()
        raise


def _status_label(status: str) -> str:
    return {
        ESTADO_CREDITOS_ACREDITADO: "Créditos acreditados",
        ESTADO_CREDITOS_PENDIENTE_ENCUESTA: "Pendiente de encuesta",
        ESTADO_CREDITOS_NO_ACREDITADO: "Sin créditos acreditados",
    }.get(status, status)


def get_student_credit_history(
    db: Session,
    estudiante_id: int,
    *,
    event_type: CreditEventType = "all",
    limit: int = 100,
) -> tuple[User, StudentCreditSummary, list[CreditHistoryEvent]]:
    user = db.get(User, estudiante_id)
    if user is None or user.rol != ROL_ESTUDIANTE or user.estudiante is None:
        raise EstudianteNoEncontradoError("Estudiante no encontrado.")

    progress = credits.progress(db, estudiante_id)
    required_base = user.estudiante.creditos_requeridos
    penalty = user.estudiante.creditos_penalizacion
    required_total = progress["required"]
    accumulated = progress["accumulated"]
    summary = StudentCreditSummary(
        required_base=required_base,
        penalty=penalty,
        required_total=required_total,
        accumulated=accumulated,
        remaining=max(required_total - accumulated, Decimal("0")),
        progress_percent=progress["pct"],
    )

    events: list[CreditHistoryEvent] = []
    if event_type in ("all", "adjustments"):
        for audit, actor in consultas_comunes.get_credit_requirement_audits(
            db, estudiante_id, limit=limit
        ):
            events.append(
                CreditHistoryEvent(
                    timestamp=audit.timestamp,
                    kind="adjustment",
                    actor_name=actor.nombre_completo,
                    previous_credits=audit.creditos_anteriores,
                    new_credits=audit.creditos_nuevos,
                    reason=audit.motivo,
                )
            )

    if event_type in ("all", "activities"):
        for attendance, activity in consultas_comunes.get_student_attendance_credit_events(
            db, estudiante_id, limit=limit
        ):
            awarded = (
                activity.creditos
                if attendance.estado_creditos == ESTADO_CREDITOS_ACREDITADO
                else Decimal("0")
            )
            events.append(
                CreditHistoryEvent(
                    timestamp=attendance.validated_at or activity.fecha_fin,
                    kind="activity",
                    activity_title=activity.titulo,
                    credits_awarded=awarded,
                    activity_credits=activity.creditos,
                    status_label=_status_label(attendance.estado_creditos),
                )
            )

    events.sort(
        key=lambda event: to_utc_datetime(event.timestamp),
        reverse=True,
    )
    return user, summary, events[:limit]
