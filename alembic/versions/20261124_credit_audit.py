"""Add audit history for student required-credit changes.

Revision ID: 20261124_credit_audit
Revises: 20261124_credit_states
Create Date: 2026-11-24
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261124_credit_audit"
down_revision: Union[str, Sequence[str], None] = "20261124_credit_states"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "auditoria_creditos_requeridos",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column(
            "timestamp",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("actor_user_id", sa.Integer(), nullable=False),
        sa.Column("estudiante_id", sa.Integer(), nullable=False),
        sa.Column("creditos_anteriores", sa.Numeric(precision=8, scale=1), nullable=False),
        sa.Column("creditos_nuevos", sa.Numeric(precision=8, scale=1), nullable=False),
        sa.Column("motivo", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "creditos_anteriores > 0 AND "
            "creditos_anteriores * 2 = "
            "CAST(creditos_anteriores * 2 AS INTEGER)",
            name="ck_auditoria_creditos_anteriores_medio",
        ),
        sa.CheckConstraint(
            "creditos_nuevos > 0 AND "
            "creditos_nuevos * 2 = CAST(creditos_nuevos * 2 AS INTEGER)",
            name="ck_auditoria_creditos_nuevos_medio",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["estudiante_id"],
            ["estudiantes.user_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_auditoria_creditos_requeridos_actor_user_id",
        "auditoria_creditos_requeridos",
        ["actor_user_id"],
        unique=False,
    )
    op.create_index(
        "ix_auditoria_creditos_requeridos_estudiante_timestamp",
        "auditoria_creditos_requeridos",
        ["estudiante_id", "timestamp"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_auditoria_creditos_requeridos_estudiante_timestamp",
        table_name="auditoria_creditos_requeridos",
    )
    op.drop_index(
        "ix_auditoria_creditos_requeridos_actor_user_id",
        table_name="auditoria_creditos_requeridos",
    )
    op.drop_table("auditoria_creditos_requeridos")
