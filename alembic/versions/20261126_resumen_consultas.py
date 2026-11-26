"""Agregar motivo de email para resúmenes de consultas."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261126_resumen_consultas"
down_revision: Union[str, Sequence[str], None] = "20261126_registro_emails"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "mensajes",
        sa.Column(
            "resumen_enviado",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
    )
    mensajes = sa.table(
        "mensajes",
        sa.column("resumen_enviado", sa.Boolean),
    )
    op.execute(mensajes.update().values(resumen_enviado=True))
    op.create_index(
        "ix_mensajes_resumen_destinatario_fecha",
        "mensajes",
        ["destinatario_id", "resumen_enviado", "created_at"],
    )

    motivos = sa.table(
        "motivos_email",
        sa.column("codigo", sa.String),
        sa.column("descripcion", sa.String),
    )
    op.bulk_insert(
        motivos,
        [
            {
                "codigo": "resumen_consultas",
                "descripcion": "Resumen periódico de consultas",
            }
        ],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_mensajes_resumen_destinatario_fecha",
        table_name="mensajes",
    )
    op.drop_column("mensajes", "resumen_enviado")
    op.execute(
        sa.text(
            """
            DELETE FROM motivos_email
            WHERE codigo = 'resumen_consultas'
              AND NOT EXISTS (
                  SELECT 1
                  FROM registro_emails
                  WHERE registro_emails.motivo_id = motivos_email.id
              )
            """
        )
    )
