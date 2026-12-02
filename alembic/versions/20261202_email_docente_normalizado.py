"""Evitar emails de persona duplicados por mayúsculas o espacios."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261202_email_norm"
down_revision: Union[str, Sequence[str], None] = "20261126_cupo_liberado"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    duplicados = op.get_bind().execute(
        sa.text(
            """
            SELECT lower(trim(email))
            FROM personas
            WHERE email IS NOT NULL AND trim(email) <> ''
            GROUP BY lower(trim(email))
            HAVING count(*) > 1
            LIMIT 1
            """
        )
    ).first()
    if duplicados:
        raise RuntimeError(
            "No se puede normalizar email: hay direcciones duplicadas."
        )

    op.create_index(
        "uq_personas_email_normalizado",
        "personas",
        [sa.text("lower(trim(email))")],
        unique=True,
        postgresql_where=sa.text("email IS NOT NULL AND trim(email) <> ''"),
        sqlite_where=sa.text("email IS NOT NULL AND trim(email) <> ''"),
    )


def downgrade() -> None:
    op.drop_index("uq_personas_email_normalizado", table_name="personas")
