"""Agregar notificación previa a actividad y enlaces en notificaciones."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261126_aviso_margen_baja"
down_revision: Union[str, Sequence[str], None] = "20261126_resumen_consultas"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "actividades",
        sa.Column(
            "aviso_margen_baja_enviado",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
    )
    op.add_column(
        "notifications",
        sa.Column("enlace", sa.String(length=500), nullable=True),
    )
    op.add_column(
        "notifications",
        sa.Column("texto_enlace", sa.String(length=100), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("notifications", "texto_enlace")
    op.drop_column("notifications", "enlace")
    op.drop_column("actividades", "aviso_margen_baja_enviado")
