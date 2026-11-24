"""Add no_acreditado attendance credit state.

Revision ID: 20261124_credit_states
Revises: 20261119_initial
Create Date: 2026-11-24
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261124_credit_states"
down_revision: Union[str, Sequence[str], None] = "20261119_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_CONSTRAINT = "ck_asistencia_estado_creditos_valido"
_NEW_STATES = (
    "estado_creditos IN ('acreditado', 'pendiente_encuesta', 'no_acreditado')"
)
_OLD_STATES = "estado_creditos IN ('acreditado', 'pendiente_encuesta')"


def upgrade() -> None:
    if op.get_bind().dialect.name == "sqlite":
        with op.batch_alter_table("asistencia") as batch_op:
            batch_op.drop_constraint(_CONSTRAINT, type_="check")
            batch_op.create_check_constraint(_CONSTRAINT, _NEW_STATES)
            batch_op.alter_column(
                "estado_creditos",
                existing_type=sa.String(length=30),
                existing_nullable=False,
                server_default=sa.text("'no_acreditado'"),
            )
        return

    op.drop_constraint(_CONSTRAINT, "asistencia", type_="check")
    op.create_check_constraint(_CONSTRAINT, "asistencia", _NEW_STATES)
    op.alter_column(
        "asistencia",
        "estado_creditos",
        existing_type=sa.String(length=30),
        existing_nullable=False,
        server_default=sa.text("'no_acreditado'"),
    )


def downgrade() -> None:
    if not op.get_context().as_sql:
        remaining = op.get_bind().execute(
            sa.text(
                "SELECT count(*) FROM asistencia "
                "WHERE estado_creditos = 'no_acreditado'"
            )
        ).scalar_one()
        if remaining:
            raise RuntimeError(
                "Cannot downgrade while asistencia rows use 'no_acreditado'."
            )

    if op.get_bind().dialect.name == "sqlite":
        with op.batch_alter_table("asistencia") as batch_op:
            batch_op.drop_constraint(_CONSTRAINT, type_="check")
            batch_op.create_check_constraint(_CONSTRAINT, _OLD_STATES)
            batch_op.alter_column(
                "estado_creditos",
                existing_type=sa.String(length=30),
                existing_nullable=False,
                server_default=sa.text("'acreditado'"),
            )
        return

    op.drop_constraint(_CONSTRAINT, "asistencia", type_="check")
    op.create_check_constraint(_CONSTRAINT, "asistencia", _OLD_STATES)
    op.alter_column(
        "asistencia",
        "estado_creditos",
        existing_type=sa.String(length=30),
        existing_nullable=False,
        server_default=sa.text("'acreditado'"),
    )
