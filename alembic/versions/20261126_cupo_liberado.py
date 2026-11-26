"""Agregar suscripciones y avisos por cupo liberado."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261126_cupo_liberado"
down_revision: Union[str, Sequence[str], None] = "20261126_pref_notif"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "recibir_emails_cupo_liberado",
            sa.Boolean(),
            server_default=sa.true(),
            nullable=False,
        ),
    )
    op.create_table(
        "suscripciones_cupo",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column(
            "actividad_id",
            sa.Integer(),
            sa.ForeignKey("actividades.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "activo",
            sa.Boolean(),
            server_default=sa.true(),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "actividad_id",
            "user_id",
            name="uq_suscripciones_cupo_actividad_usuario",
        ),
    )
    op.create_index(
        "ix_suscripciones_cupo_actividad_activo",
        "suscripciones_cupo",
        ["actividad_id", "activo"],
    )
    op.create_index(
        "ix_suscripciones_cupo_user_id",
        "suscripciones_cupo",
        ["user_id"],
    )
    motivos = sa.table(
        "motivos_email",
        sa.column("codigo", sa.String),
        sa.column("descripcion", sa.String),
    )
    op.bulk_insert(
        motivos,
        [{"codigo": "cupo_liberado", "descripcion": "Notificación de cupo liberado"}],
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            """
            DELETE FROM motivos_email
            WHERE codigo = 'cupo_liberado'
              AND NOT EXISTS (
                  SELECT 1
                  FROM registro_emails
                  WHERE registro_emails.motivo_id = motivos_email.id
              )
            """
        )
    )
    op.drop_index(
        "ix_suscripciones_cupo_user_id",
        table_name="suscripciones_cupo",
    )
    op.drop_index(
        "ix_suscripciones_cupo_actividad_activo",
        table_name="suscripciones_cupo",
    )
    op.drop_table("suscripciones_cupo")
    op.drop_column("users", "recibir_emails_cupo_liberado")
