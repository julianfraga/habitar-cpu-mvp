"""Agregar registro y motivos de emails.

Revision ID: 20261126_registro_emails
Revises: 20261124_credit_audit
Create Date: 2026-11-26
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261126_registro_emails"
down_revision: Union[str, Sequence[str], None] = "20261124_credit_audit"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_MOTIVOS = (
    ("restablecimiento_contrasena", "Código de restablecimiento de contraseña"),
    ("alta_inicial", "Alta inicial de cuenta"),
    ("reenvio_credenciales", "Reenvío de credenciales"),
    ("detalles_cierre_asistencia", "Datos de cierre y asistencia"),
    ("recordatorio_actividad", "Recordatorio de actividad"),
    ("confirmacion_inscripcion", "Confirmación de inscripción"),
    ("actividad_cancelada_republicada", "Actividad cancelada y republicada"),
    ("actividad_actualizada", "Cambio en actividad inscripta"),
    ("revocacion_penalizacion", "Revocación de penalización"),
)


def upgrade() -> None:
    op.create_table(
        "remitentes_email",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("direccion", sa.String(length=320), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("direccion", name="uq_remitentes_email_direccion"),
    )
    op.create_table(
        "motivos_email",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("codigo", sa.String(length=64), nullable=False),
        sa.Column("descripcion", sa.String(length=160), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("codigo", name="uq_motivos_email_codigo"),
    )
    op.create_table(
        "registro_emails",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("remitente_id", sa.Integer(), nullable=False),
        sa.Column("destinatario_email", sa.String(length=320), nullable=False),
        sa.Column("destinatario_user_id", sa.Integer(), nullable=True),
        sa.Column("motivo_id", sa.Integer(), nullable=False),
        sa.Column(
            "fecha",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "estado",
            sa.String(length=12),
            server_default="pendiente",
            nullable=False,
        ),
        sa.CheckConstraint(
            "estado IN ('pendiente', 'enviado', 'fallido')",
            name="ck_registro_emails_estado",
        ),
        sa.ForeignKeyConstraint(
            ["destinatario_user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["motivo_id"], ["motivos_email.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["remitente_id"], ["remitentes_email.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_registro_emails_remitente_fecha",
        "registro_emails",
        ["remitente_id", "fecha"],
    )
    op.create_index(
        "ix_registro_emails_destinatario_user_id",
        "registro_emails",
        ["destinatario_user_id"],
    )

    tabla_motivos = sa.table(
        "motivos_email",
        sa.column("codigo", sa.String),
        sa.column("descripcion", sa.String),
    )
    op.bulk_insert(
        tabla_motivos,
        [
            {"codigo": codigo, "descripcion": descripcion}
            for codigo, descripcion in _MOTIVOS
        ],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_registro_emails_destinatario_user_id",
        table_name="registro_emails",
    )
    op.drop_index(
        "ix_registro_emails_remitente_fecha",
        table_name="registro_emails",
    )
    op.drop_table("registro_emails")
    op.drop_table("motivos_email")
    op.drop_table("remitentes_email")
