"""Add reversible soft deactivation state to pallet item lines."""

from alembic import op
import sqlalchemy as sa

revision = "20261128_0006"
down_revision = "20261127_0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "pallet_item_lines",
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.add_column("pallet_item_lines", sa.Column("deactivated_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("pallet_item_lines", sa.Column("deactivated_by", sa.Integer(), nullable=True))
    with op.batch_alter_table("pallet_item_lines") as batch_op:
        batch_op.create_foreign_key(
            "fk_pallet_item_lines_deactivated_by_users",
            "users",
            ["deactivated_by"],
            ["id"],
        )
    op.add_column("pallet_item_lines", sa.Column("deactivation_reason", sa.Text(), nullable=True))


def downgrade() -> None:
    raise RuntimeError(
        "Item-line active state is operational history. Use a forward migration; "
        "downgrade would lose which lines were deactivated."
    )
