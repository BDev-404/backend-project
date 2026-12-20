"""Add user created_at

Revision ID: 373df372a0fb
Revises: 41542566f17e
Create Date: 2026-12-20 00:58:53.964876

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '373df372a0fb'
down_revision = '41542566f17e'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "users",
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=True),
    )
    op.execute(
        "UPDATE users SET created_at = CURRENT_TIMESTAMP "
        "WHERE created_at IS NULL"
    )
    with op.batch_alter_table("users") as batch_op:
        batch_op.alter_column(
            "created_at",
            existing_type=sa.TIMESTAMP(timezone=True),
            nullable=False,
        )


def downgrade():
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_column("created_at")
