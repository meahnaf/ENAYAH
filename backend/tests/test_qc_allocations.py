from datetime import datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.crud.pallet_item_line import get_qc_summary_for_line, reverse_qc_allocation
from app.crud.qc_release import process_qc_import_rows
from app.models.pallet import Pallet, LoadType, PalletStatus
from app.models.pallet_item_line import PalletItemLine
from app.models.qc_release import QCAllocation, QCRelease, QCReversal
from app.core.database import Base


@pytest.fixture
def isolated_db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine, autoflush=False)()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


HEADERS = ["Control Number", "Product Code", "Release Code", "No of Cases"]


def add_line(db, pallet_code, qty, control="411234", item="SKU-1"):
    pallet = Pallet(
        pallet_id=pallet_code,
        load_type=LoadType.STORAGE,
        status=PalletStatus.RECEIVED,
        received_datetime=datetime.now(timezone.utc),
    )
    db.add(pallet)
    db.flush()
    line = PalletItemLine(pallet_id=pallet.id, item_code=item, control_number=control, quantity=qty)
    db.add(line)
    db.flush()
    return line


def import_qty(db, qty, release="R-1", control="411234", item="SKU-1"):
    return process_qc_import_rows(db, [HEADERS, [control, item, release, str(qty)]], source="test")


def test_full_allocation_and_duplicate_import_is_idempotent(isolated_db):
    db = isolated_db
    line = add_line(db, "PALLET-100", 100)
    first = import_qty(db, 100)
    db.expire_all()
    line = db.get(PalletItemLine, line.id)
    assert get_qc_summary_for_line(db, line)["released_qty"] == 100
    assert first["allocated_records"] == 1

    duplicate = import_qty(db, 100)
    db.expire_all()
    assert duplicate["allocated_records"] == 0
    assert db.query(QCAllocation).count() == 1
    assert get_qc_summary_for_line(db, db.get(PalletItemLine, line.id))["released_qty"] == 100


def test_partial_allocation_then_later_release_fills_remaining(isolated_db):
    db = isolated_db
    line = add_line(db, "PALLET-50", 50)
    import_qty(db, 20)
    db.expire_all()
    assert get_qc_summary_for_line(db, db.get(PalletItemLine, line.id))["released_qty"] == 20

    import_qty(db, 50)
    db.expire_all()
    assert get_qc_summary_for_line(db, db.get(PalletItemLine, line.id))["released_qty"] == 50
    rows = db.query(QCAllocation).all()
    assert [Decimal(row.quantity) for row in rows] == [Decimal("20.00"), Decimal("30.00")]


def test_shared_item_control_allocates_across_distinct_pallets_fifo(isolated_db):
    db = isolated_db
    first = add_line(db, "PALLET-A", 60)
    second = add_line(db, "PALLET-B", 60)
    import_qty(db, 100)
    db.expire_all()
    assert get_qc_summary_for_line(db, db.get(PalletItemLine, first.id))["released_qty"] == 60
    assert get_qc_summary_for_line(db, db.get(PalletItemLine, second.id))["released_qty"] == 40
    assert db.query(QCAllocation).count() == 2


def test_reversal_reopens_release_balance_and_cannot_over_reverse(isolated_db):
    db = isolated_db
    line = add_line(db, "PALLET-REV", 100)
    import_qty(db, 100)
    allocation = db.query(QCAllocation).one()
    reverse_qc_allocation(db, allocation.id, 30, "Corrected receipt", 1)
    db.commit()
    db.expire_all()
    assert get_qc_summary_for_line(db, db.get(PalletItemLine, line.id))["released_qty"] == 70

    with pytest.raises(ValueError, match="Cumulative reversals"):
        reverse_qc_allocation(db, allocation.id, 71, "Over reversal", 1)
    db.rollback()
    assert db.query(QCReversal).count() == 1


def test_import_cannot_allocate_more_than_released_or_line_capacity(isolated_db):
    db = isolated_db
    first = add_line(db, "PALLET-CAP-A", 50)
    second = add_line(db, "PALLET-CAP-B", 50)
    result = import_qty(db, 20)
    db.expire_all()
    totals = [get_qc_summary_for_line(db, db.get(PalletItemLine, line.id))["released_qty"] for line in (first, second)]
    assert totals == [20, 0]
    assert sum(totals) == 20
    assert result["pending_allocations"] == 0

    # Releasing a total of 120 still allocates only the 100 cases of line capacity.
    import_qty(db, 120)
    db.expire_all()
    totals = [get_qc_summary_for_line(db, db.get(PalletItemLine, line.id))["released_qty"] for line in (first, second)]
    assert totals == [50, 50]
    assert sum(totals) == 100
    from sqlalchemy import func
    assert db.query(func.sum(QCAllocation.quantity)).scalar() == 100
