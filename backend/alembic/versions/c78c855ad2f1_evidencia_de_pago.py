"""Evidencia fotográfica opcional en pagos."""

import sqlalchemy as sa

from alembic import op

revision = "c78c855ad2f1"
down_revision = "2f69a9e2bb7c"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("pagos", sa.Column("evidencia_tipo", sa.String(length=20), nullable=True))
    op.add_column("pagos", sa.Column("evidencia_imagen", sa.LargeBinary(), nullable=True))


def downgrade() -> None:
    op.drop_column("pagos", "evidencia_imagen")
    op.drop_column("pagos", "evidencia_tipo")
