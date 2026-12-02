"""Add immutable QC allocation and reversal ledgers."""

from alembic import op
import sqlalchemy as sa

revision = "20261127_0005"
down_revision = "20261009_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "qc_allocations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("qc_release_id", sa.Integer(), sa.ForeignKey("qc_releases.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("pallet_item_line_id", sa.Integer(), sa.ForeignKey("pallet_item_lines.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("quantity", sa.Numeric(10, 2), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id")),
        sa.CheckConstraint("quantity > 0", name="ck_qc_allocation_positive"),
    )
    op.create_index("ix_qc_allocations_qc_release_id", "qc_allocations", ["qc_release_id"])
    op.create_index("ix_qc_allocations_pallet_item_line_id", "qc_allocations", ["pallet_item_line_id"])
    op.create_table(
        "qc_reversals",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("allocation_id", sa.Integer(), sa.ForeignKey("qc_allocations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("quantity", sa.Numeric(10, 2), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id")),
        sa.CheckConstraint("quantity > 0", name="ck_qc_reversal_positive"),
    )
    op.create_index("ix_qc_reversals_allocation_id", "qc_reversals", ["allocation_id"])

    dialect = op.get_bind().dialect.name
    if dialect == "postgresql":
        op.execute("""
        CREATE FUNCTION enforce_qc_reversal_cap() RETURNS trigger AS $$
        DECLARE original_qty NUMERIC(10,2); reversed_qty NUMERIC(10,2);
        BEGIN
          SELECT quantity INTO original_qty FROM qc_allocations WHERE id = NEW.allocation_id FOR UPDATE;
          IF original_qty IS NULL THEN RAISE EXCEPTION 'QC allocation not found'; END IF;
          SELECT COALESCE(SUM(quantity), 0) INTO reversed_qty FROM qc_reversals WHERE allocation_id = NEW.allocation_id;
          IF reversed_qty + NEW.quantity > original_qty THEN
            RAISE EXCEPTION 'Cumulative reversals exceed original QC allocation';
          END IF;
          RETURN NEW;
        END; $$ LANGUAGE plpgsql;
        CREATE TRIGGER trg_qc_reversal_cap BEFORE INSERT ON qc_reversals
        FOR EACH ROW EXECUTE FUNCTION enforce_qc_reversal_cap();
        """)
    elif dialect == "sqlite":
        op.execute("""
        CREATE TRIGGER trg_qc_reversal_cap BEFORE INSERT ON qc_reversals
        WHEN NEW.quantity + COALESCE((SELECT SUM(quantity) FROM qc_reversals WHERE allocation_id = NEW.allocation_id), 0)
             > (SELECT quantity FROM qc_allocations WHERE id = NEW.allocation_id)
        BEGIN SELECT RAISE(ABORT, 'Cumulative reversals exceed original QC allocation'); END;
        """)


def downgrade() -> None:
    raise RuntimeError(
        "This migration contains QC audit history. Use a forward migration; "
        "downgrade must not delete allocation or reversal records."
    )
