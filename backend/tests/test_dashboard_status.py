from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.dashboard import get_dashboard
from app.api.pallets import deactivate_pallet_item_line
from app.core.database import Base
from app.crud.pallet import calculate_operational_status, check_dispatch_eligibility, get_ready_for_transfer_pallets
from app.crud.pallet_item_line import deactivate_item_line, get_qc_summary_for_line
from app.crud.qc_release import process_qc_import_rows
from app.models.pallet import LoadType, OperationalPalletStatus as Ops, Pallet, PalletStatus
from app.models.pallet_item_line import PalletItemLine
from app.models.qc_release import QCAllocation, QCRelease, QCReversal
from app.models.transaction import Transaction
from app.models.user import User, UserRole
from app.schemas.pallet_item_line import PalletItemLineDeactivate


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine, autoflush=False)()
    session.add(User(employee_id="E-DASH", name="Dashboard User", username="dashboard", password_hash="unused", role=UserRole.ADMIN))
    session.commit()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def add_pallet(db, key, status, received, line_specs=()):
    pallet = Pallet(pallet_id=key, load_type=LoadType.STORAGE, status=status, received_datetime=received)
    db.add(pallet)
    db.flush()
    lines = []
    for idx, (control, required, allocated, active) in enumerate(line_specs):
        line = PalletItemLine(
            pallet_id=pallet.id,
            item_code=f"SKU-{key}-{idx}",
            control_number=control,
            quantity=required,
            active=active,
        )
        db.add(line)
        db.flush()
        lines.append(line)
        if allocated:
            release = QCRelease(
                control_number=control or "",
                item_code=line.item_code,
                release_code=f"REL-{key}-{idx}",
                released_quantity=allocated,
            )
            db.add(release)
            db.flush()
            db.add(QCAllocation(qc_release_id=release.id, pallet_item_line_id=line.id, quantity=allocated))
    db.flush()
    return pallet, lines


def test_all_operational_statuses_are_calculated(db):
    now = datetime(2026, 6, 1, tzinfo=timezone.utc)
    cases = [
        ("hold", PalletStatus.RECEIVED, now, [("41100", 10, 0, True)], Ops.QC_HOLD),
        ("partial", PalletStatus.RECEIVED, now, [("41101", 10, 4, True)], Ops.PARTIALLY_RELEASED),
        ("fullqc", PalletStatus.RECEIVED, now - timedelta(hours=60), [("41102", 10, 10, True)], Ops.FULLY_QC_RELEASED),
        ("waiting", PalletStatus.IN_RACK_HOLD, now - timedelta(hours=20), [("41103", 10, 10, True)], Ops.WAITING_FOR_HOLD_TIME),
        ("ready", PalletStatus.RELEASED, now - timedelta(hours=60), [("31104", 10, 10, True)], Ops.READY_TO_TRANSFER),
        ("transferred", PalletStatus.DISPATCHED, now, [], Ops.TRANSFERRED_OUT),
    ]
    pallets = []
    for key, status, received, lines, expected in cases:
        pallet, _ = add_pallet(db, key, status, received, lines)
        pallets.append((pallet, expected))
    db.flush()

    for pallet, expected in pallets:
        result = calculate_operational_status(db, pallet, now)
        assert result["status"] == expected.value


def test_mixed_pallet_waits_for_longest_active_control_hold(db):
    now = datetime(2026, 6, 1, tzinfo=timezone.utc)
    pallet, _ = add_pallet(db, "mixed-status", PalletStatus.IN_RACK_HOLD, now - timedelta(hours=13), [
        ("31110", 5, 5, True), ("41110", 5, 5, True),
    ])
    assert calculate_operational_status(db, pallet, now)["status"] == Ops.WAITING_FOR_HOLD_TIME.value
    assert not check_dispatch_eligibility(db, pallet, now)["eligible"]


def test_mixed_hold_boundaries_match_dashboard_list_and_transfer_eligibility(db, monkeypatch):
    received = datetime(2026, 1, 1, tzinfo=timezone.utc)
    pallet, _ = add_pallet(db, "mixed-boundary-parity", PalletStatus.IN_RACK_HOLD, received, [
        ("31130", 5, 5, True), ("41130", 5, 5, True),
    ])
    user = db.query(User).filter_by(username="dashboard").one()

    class FixedDatetime(datetime):
        current = received

        @classmethod
        def now(cls, tz=None):
            return cls.current if tz else cls.current.replace(tzinfo=None)

    import app.api.dashboard as dashboard_api
    monkeypatch.setattr(dashboard_api, "datetime", FixedDatetime)

    checks = [
        (received + timedelta(hours=11), Ops.WAITING_FOR_HOLD_TIME, False),
        (received + timedelta(hours=12), Ops.WAITING_FOR_HOLD_TIME, False),
        (received + timedelta(hours=48) - timedelta(minutes=1), Ops.WAITING_FOR_HOLD_TIME, False),
        (received + timedelta(hours=48), Ops.READY_TO_TRANSFER, True),
    ]
    for current, expected, eligible in checks:
        FixedDatetime.current = current
        direct = calculate_operational_status(db, pallet, current)
        transfer = check_dispatch_eligibility(db, pallet, current)
        queued = get_ready_for_transfer_pallets(db, current)
        dashboard = run_sync(dashboard_api.get_dashboard(db, user))
        dashboard_status = next(x["status"] for x in dashboard["pallet_statuses"] if x["pallet_id"] == pallet.pallet_id)
        assert direct["status"] == dashboard_status == transfer["operational_status"] == expected.value
        assert transfer["eligible"] is eligible
        assert (pallet in queued) is eligible
        assert dashboard["status_counts"][expected.value] >= 1
        assert sum(dashboard["status_counts"].values()) == dashboard["reconciliation"]["total_pallets"]


def test_complete_qc_and_hold_but_workflow_not_dispatchable_is_fully_qc_released(db):
    now = datetime(2026, 6, 1, tzinfo=timezone.utc)
    pallet, _ = add_pallet(db, "workflow-not-dispatchable", PalletStatus.RECEIVED, now - timedelta(hours=60), [
        ("31131", 5, 5, True),
    ])
    result = calculate_operational_status(db, pallet, now)
    eligibility = check_dispatch_eligibility(db, pallet, now)
    assert result["status"] == Ops.FULLY_QC_RELEASED.value
    assert eligibility["operational_status"] == Ops.FULLY_QC_RELEASED.value
    assert eligibility["eligible"] is False
    assert eligibility["reason"] == "Pallet workflow state does not permit transfer"
    assert pallet not in get_ready_for_transfer_pallets(db, now)


def test_invalid_control_and_no_active_lines_cannot_become_ready(db):
    now = datetime(2026, 6, 1, tzinfo=timezone.utc)
    invalid, _ = add_pallet(db, "invalid-control", PalletStatus.RELEASED, now - timedelta(hours=60), [("BAD-4", 5, 5, True)])
    inactive, _ = add_pallet(db, "inactive-only", PalletStatus.RELEASED, now - timedelta(hours=60), [("41111", 5, 5, False)])
    assert calculate_operational_status(db, invalid, now)["status"] != Ops.READY_TO_TRANSFER.value
    assert not check_dispatch_eligibility(db, invalid, now)["eligible"]
    assert calculate_operational_status(db, inactive, now)["status"] == Ops.QC_HOLD.value
    assert not check_dispatch_eligibility(db, inactive, now)["eligible"]


def test_deactivation_reverses_effective_allocation_and_keeps_history(db):
    now = datetime(2026, 6, 1, tzinfo=timezone.utc)
    pallet, lines = add_pallet(db, "deactivate", PalletStatus.IN_RACK_HOLD, now - timedelta(hours=60), [("41112", 10, 10, True)])
    line = lines[0]
    allocation = db.query(QCAllocation).filter_by(pallet_item_line_id=line.id).one()
    deactivate_item_line(db, line.id, "Received quantity corrected", user_id=1)
    db.commit()
    db.expire_all()
    line = db.get(PalletItemLine, line.id)
    assert line.active is False
    assert line.deactivated_by == 1
    assert line.deactivation_reason == "Received quantity corrected"
    assert line.deactivated_at is not None
    assert db.query(QCAllocation).filter_by(id=allocation.id).count() == 1
    assert db.query(QCReversal).filter_by(allocation_id=allocation.id).one().quantity == 10
    assert get_qc_summary_for_line(db, line)["released_qty"] == 0
    assert calculate_operational_status(db, db.get(Pallet, pallet.id), now)["status"] == Ops.QC_HOLD.value
    process_qc_import_rows(db, [["Control Number", "Product Code", "Release Code", "No of Cases"], ["41112", line.item_code, "REL-AFTER-DEACTIVATION", "4"]])
    assert db.query(QCAllocation).filter_by(pallet_item_line_id=line.id).count() == 1


def test_deactivation_endpoint_records_audit_event(db):
    now = datetime.now(timezone.utc)
    pallet, lines = add_pallet(db, "deactivate-api", PalletStatus.IN_RACK_HOLD, now - timedelta(hours=60), [("41113", 4, 4, True)])
    user = db.query(User).filter_by(username="dashboard").one()
    result = run_sync(deactivate_pallet_item_line(
        pallet.id, lines[0].id, PalletItemLineDeactivate(reason="Line received in error"), db, user
    ))
    assert result["active"] is False
    event = db.query(Transaction).filter_by(action="ITEM_LINE_DEACTIVATED", pallet_id=pallet.id).one()
    assert event.notes == "Line received in error"


def test_reversal_changes_status_and_dashboard_get_is_read_only_and_reconciles(db):
    now = datetime.now(timezone.utc)
    pallet, lines = add_pallet(db, "reverse-status", PalletStatus.RELEASED, now - timedelta(hours=60), [("31120", 10, 10, True)])
    allocation = db.query(QCAllocation).filter_by(pallet_item_line_id=lines[0].id).one()
    db.add(QCReversal(allocation_id=allocation.id, quantity=3, reason="QC correction"))
    db.flush()
    assert calculate_operational_status(db, pallet, now)["status"] == Ops.PARTIALLY_RELEASED.value

    complete_cases = [
        ("dash-hold", PalletStatus.RECEIVED, now, [("31121", 2, 0, True)]),
        ("dash-partial", PalletStatus.RECEIVED, now, [("31122", 2, 1, True)]),
        ("dash-full", PalletStatus.RECEIVED, now - timedelta(hours=60), [("31123", 2, 2, True)]),
        ("dash-wait", PalletStatus.IN_RACK_HOLD, now - timedelta(hours=2), [("41124", 2, 2, True)]),
        ("dash-ready", PalletStatus.RELEASED, now - timedelta(hours=60), [("31125", 2, 2, True)]),
        ("dash-out", PalletStatus.DISPATCHED, now, []),
    ]
    for args in complete_cases:
        add_pallet(db, *args)
    db.commit()
    user = db.query(User).filter_by(username="dashboard").one()
    before_statuses = [(row.id, row.status) for row in db.query(Pallet).order_by(Pallet.id).all()]
    before_events = db.query(Transaction).count()
    response = run_sync(get_dashboard(db, user))
    after_statuses = [(row.id, row.status) for row in db.query(Pallet).order_by(Pallet.id).all()]
    assert response["reconciliation"]["status_counts_reconcile"] is True
    assert response["reconciliation"]["total_pallets"] == 7
    assert response["reconciliation"]["categorized_pallets"] == 7
    assert response["status_counts"][Ops.PARTIALLY_RELEASED.value] == 2
    assert all(response["status_counts"][status.value] >= 1 for status in Ops)
    assert before_statuses == after_statuses
    assert db.query(Transaction).count() == before_events


def run_sync(coroutine):
    try:
        coroutine.send(None)
    except StopIteration as completed:
        return completed.value
