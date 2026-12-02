"""Add pallet item lines and QC release records for multi-item pallets and quantity-based QC."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.sql import func

revision = "20261009_0004"
down_revision = "20261003_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Make received_datetime non-nullable (48-hour hold starts at first arrival)
    op.alter_column(
        "pallets",
        "received_datetime",
        nullable=False,
        existing_type=sa.DateTime(timezone=True),
    )

    # Create pallet_item_lines table
    op.create_table(
        "pallet_item_lines",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("pallet_id", sa.Integer(), nullable=False),
        sa.Column("barcode", sa.String(100)),
        sa.Column("item_code", sa.String(50)),
        sa.Column("control_number", sa.String(50)),
        sa.Column("batch_number", sa.String(50)),
        sa.Column("quantity", sa.Numeric(10, 2), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), onupdate=func.now()),
        sa.ForeignKeyConstraint(["pallet_id"], ["pallets.id"]),
    )
    op.create_index("ix_pallet_item_lines_pallet_id", "pallet_item_lines", ["pallet_id"])
    op.create_index("ix_pallet_item_lines_item_code", "pallet_item_lines", ["item_code"])
    op.create_index("ix_pallet_item_lines_control_number", "pallet_item_lines", ["control_number"])

    # Create qc_releases table
    op.create_table(
        "qc_releases",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("control_number", sa.String(50), nullable=False),
        sa.Column("item_code", sa.String(50), nullable=False),
        sa.Column("release_code", sa.String(50)),
        sa.Column("released_quantity", sa.Numeric(10, 2)),
        sa.Column("imported_at", sa.DateTime(timezone=True), server_default=func.now()),
        sa.Column("imported_by", sa.Integer()),
        sa.Column("import_source", sa.String(50)),
        sa.Column("notes", sa.Text()),
        sa.ForeignKeyConstraint(["imported_by"], ["users.id"]),
        sa.UniqueConstraint("control_number", "item_code", "release_code", name="uq_qc_release"),
    )
    op.create_index("ix_qc_releases_control_number", "qc_releases", ["control_number"])
    op.create_index("ix_qc_releases_item_code", "qc_releases", ["item_code"])
    op.create_index("ix_qc_releases_release_code", "qc_releases", ["release_code"])


def downgrade() -> None:
    op.drop_index("ix_qc_releases_release_code", "qc_releases")
    op.drop_index("ix_qc_releases_item_code", "qc_releases")
    op.drop_index("ix_qc_releases_control_number", "qc_releases")
    op.drop_table("qc_releases")

    op.drop_index("ix_pallet_item_lines_control_number", "pallet_item_lines")
    op.drop_index("ix_pallet_item_lines_item_code", "pallet_item_lines")
    op.drop_index("ix_pallet_item_lines_pallet_id", "pallet_item_lines")
    op.drop_table("pallet_item_lines")

    op.alter_column(
        "pallets",
        "received_datetime",
        nullable=True,
        existing_type=sa.DateTime(timezone=True),
    )
