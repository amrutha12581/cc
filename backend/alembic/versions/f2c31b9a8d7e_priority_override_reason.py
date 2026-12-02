"""Add persisted priority override and history reasons."""

from alembic import op
import sqlalchemy as sa


revision = "f2c31b9a8d7e"
down_revision = "dea8189696a3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("complaints", sa.Column("priority_override_reason", sa.Text(), nullable=True))
    op.add_column("priority_history", sa.Column("reason", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("priority_history", "reason")
    op.drop_column("complaints", "priority_override_reason")
