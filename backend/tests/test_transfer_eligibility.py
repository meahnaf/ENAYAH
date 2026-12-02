from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.pallets import dispatch_pallet_endpoint
from app.core.database import Base
from app.crud.pallet import check_dispatch_eligibility
from app.models.pallet import LoadType, Pallet, PalletStatus
from app.models.pallet_item_line import PalletItemLine
from app.models.qc_release import QCAllocation, QCRelease
from app.models.user import User, UserRole
from app.schemas.pallet import PalletDispatch


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine, autoflush=False)()
    session.add(User(employee_id="E-TRANSFER", name="Transfer User", username="transfer", password_hash="unused", role=UserRole.WAREHOUSE))
    session.commit()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def make_pallet(db, pallet_code, received_at, lines, status=PalletStatus.RELEASED):
    pallet = Pallet(pallet_id=pallet_code, load_type=LoadType.STORAGE, status=status, received_datetime=received_at)
    db.add(pallet)
    db.flush()
    created_lines = []
    for idx, (control, required, released) in enumerate(lines):
        item = PalletItemLine(pallet_id=pallet.id, item_code=f"SKU-{idx}", control_number=control, quantity=required)
        db.add(item)
        db.flush()
        created_lines.append(item)
        if released:
            release = QCRelease(control_number=control or "", item_code=item.item_code, release_code=f"REL-{pallet_code}-{idx}", released_quantity=released)
            db.add(release)
            db.flush()
            db.add(QCAllocation(qc_release_id=release.id, pallet_item_line_id=item.id, quantity=released))
    db.flush()
    return pallet, created_lines


def eligibility(db, pallet, now):
    return check_dispatch_eligibility(db, pallet, now=now)


def run_sync(coroutine):
    """Run this endpoint coroutine synchronously; it contains no await points."""
    try:
        coroutine.send(None)
    except StopIteration as completed:
        return completed.value


def test_nonsterile_hold_boundary_uses_controlled_time(db):
    received = datetime(2026, 1, 1, tzinfo=timezone.utc)
    pallet, _ = make_pallet(db, "NONSTERILE", received, [("311010", 10, 10)])
    before = eligibility(db, pallet, received + timedelta(hours=12) - timedelta(microseconds=1))
    after = eligibility(db, pallet, received + timedelta(hours=12))
    assert not before["eligible"] and before["hold_incomplete_lines"][0]["hours_required"] == 12
    assert after["eligible"]


def test_sterile_hold_boundary_uses_controlled_time(db):
    received = datetime(2026, 1, 1, tzinfo=timezone.utc)
    pallet, _ = make_pallet(db, "STERILE", received, [("411010", 10, 10)])
    before = eligibility(db, pallet, received + timedelta(hours=48) - timedelta(microseconds=1))
    after = eligibility(db, pallet, received + timedelta(hours=48))
    assert not before["eligible"] and before["hold_incomplete_lines"][0]["hours_required"] == 48
    assert after["eligible"]


def test_mixed_pallet_waits_for_each_lines_hold(db):
    received = datetime(2026, 1, 1, tzinfo=timezone.utc)
    pallet, _ = make_pallet(db, "MIXED", received, [("311010", 10, 10), ("411010", 20, 20)])
    at_12_hours = eligibility(db, pallet, received + timedelta(hours=12))
    at_48_hours = eligibility(db, pallet, received + timedelta(hours=48))
    assert not at_12_hours["eligible"]
    assert len(at_12_hours["hold_incomplete_lines"]) == 1
    assert at_12_hours["hold_incomplete_lines"][0]["control_number"] == "411010"
    assert at_48_hours["eligible"]


def test_hold_and_qc_are_independent_transfer_requirements(db):
    received = datetime(2026, 1, 1, tzinfo=timezone.utc)
    qc_done_hold_pending, _ = make_pallet(db, "QC-DONE", received, [("311010", 10, 10)])
    hold_done_qc_pending, _ = make_pallet(db, "HOLD-DONE", received, [("311010", 10, 4)])
    before_hold = eligibility(db, qc_done_hold_pending, received + timedelta(hours=11))
    after_hold = eligibility(db, hold_done_qc_pending, received + timedelta(hours=12))
    assert not before_hold["eligible"] and before_hold["qc_complete"]
    assert not after_hold["eligible"] and after_hold["hold_complete"] and not after_hold["qc_complete"]


@pytest.mark.parametrize("control", [None, "", "ABC-123"])
def test_missing_or_invalid_control_blocks_transfer(db, control):
    received = datetime(2026, 1, 1, tzinfo=timezone.utc)
    pallet, _ = make_pallet(db, f"INVALID-{control}", received, [(control, 10, 10)])
    result = eligibility(db, pallet, received + timedelta(hours=100))
    assert not result["eligible"]
    assert result["invalid_control_lines"]


def test_no_item_lines_blocks_transfer(db):
    pallet, _ = make_pallet(db, "NO-LINES", datetime(2026, 1, 1, tzinfo=timezone.utc), [])
    result = eligibility(db, pallet, datetime(2026, 1, 10, tzinfo=timezone.utc))
    assert not result["eligible"]
    assert result["reason"] == "No active verified item lines"


def test_transfer_succeeds_when_eligible_and_second_attempt_is_blocked(db):
    received = datetime.now(timezone.utc) - timedelta(hours=49)
    pallet, _ = make_pallet(db, "TRANSFER-OK", received, [("411010", 10, 10)])
    user = db.query(User).filter_by(username="transfer").one()

    transferred = run_sync(dispatch_pallet_endpoint(PalletDispatch(pallet_id=pallet.pallet_id), db, user))
    assert transferred.status == PalletStatus.DISPATCHED
    assert transferred.dispatched_datetime is not None

    with pytest.raises(HTTPException) as error:
        run_sync(dispatch_pallet_endpoint(PalletDispatch(pallet_id=pallet.pallet_id), db, user))
    assert error.value.status_code == 400
    assert "already been dispatched" in error.value.detail
