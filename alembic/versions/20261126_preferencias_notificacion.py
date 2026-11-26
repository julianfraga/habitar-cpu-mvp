"""Agregar preferencias de notificaciones y emails de estudiantes."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261126_pref_notif"
down_revision: Union[str, Sequence[str], None] = "20261126_aviso_margen_baja"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    for nombre in (
        "recibir_notificaciones_recordatorio_actividad",
        "recibir_emails_recordatorio_actividad",
        "recibir_notificaciones_confirmacion_inscripcion",
        "recibir_emails_confirmacion_inscripcion",
    ):
        op.add_column(
            "users",
            sa.Column(
                nombre,
                sa.Boolean(),
                server_default=sa.true(),
                nullable=False,
            ),
        )


def downgrade() -> None:
    for nombre in (
        "recibir_emails_confirmacion_inscripcion",
        "recibir_notificaciones_confirmacion_inscripcion",
        "recibir_emails_recordatorio_actividad",
        "recibir_notificaciones_recordatorio_actividad",
    ):
        op.drop_column("users", nombre)
