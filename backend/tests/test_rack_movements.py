from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.pallets import dispatch_pallet_endpoint, move_pallet_endpoint, putaway_pallet, remove_pallet_from_rack_endpoint
from app.core.database import Base
from app.crud.location import reconcile_rack_occupancy
from app.models.location import Location, LocationType
from app.models.pallet import LoadType, Pallet, PalletStatus
from app.models.pallet_item_line import PalletItemLine
from app.models.qc_release import QCAllocation, QCRelease, QCReversal
from app.models.transaction import Transaction
from app.models.user import User, UserRole
from app.schemas.pallet import PalletDispatch, PalletMove, PalletPutaway, PalletRackRemoval


@pytest.fixture
def db(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'rack-movements.sqlite'}",
        connect_args={"check_same_thread": False, "timeout": 15},
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine, autoflush=False)
    session = factory()
    session.add(User(employee_id="E-RACK", name="Rack Operator", username="rack", password_hash="unused", role=UserRole.FORKLIFT))
    session.add_all([
        Location(location_code="R-A-01-01", qr_code_value="QR-A", zone="A", rack="01", level="01", position="01", location_type=LocationType.RACK),
        Location(location_code="R-A-01-02", qr_code_value="QR-B", zone="A", rack="01", level="01", position="02", location_type=LocationType.RACK),
        Location(location_code="R-B-02-01", qr_code_value="QR-C", zone="B", rack="02", level="02", position="01", location_type=LocationType.RACK),
    ])
    session.commit()
    try:
        yield session, factory
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def run_sync(coroutine):
    try:
        coroutine.send(None)
    except StopIteration as completed:
        return completed.value


def location(db, code):
    return db.query(Location).filter_by(location_code=code).one()


def add_pallet(db, code, status, current=None, assigned=None, with_qc=False):
    received = datetime.now(timezone.utc) - timedelta(hours=72)
    pallet = Pallet(
        pallet_id=code,
        load_type=LoadType.STORAGE,
        status=status,
        received_datetime=received,
        expected_release_datetime=received + timedelta(hours=48),
        current_location_id=current.id if current else None,
        assigned_location_id=assigned.id if assigned else None,
    )
    db.add(pallet)
    db.flush()
    if current:
        current.occupied = True
    if with_qc:
        line = PalletItemLine(pallet_id=pallet.id, item_code=f"SKU-{code}", control_number="311999", quantity=5)
        db.add(line)
        db.flush()
        release = QCRelease(control_number="311999", item_code=line.item_code, release_code=f"REL-{code}", released_quantity=5)
        db.add(release)
        db.flush()
        db.add(QCAllocation(qc_release_id=release.id, pallet_item_line_id=line.id, quantity=5))
    db.flush()
    return pallet


def operator(db):
    return db.query(User).filter_by(username="rack").one()


def test_successful_putaway_records_configured_coordinates_and_history(db):
    session, _ = db
    destination = location(session, "R-A-01-01")
    pallet = add_pallet(session, "PUTAWAY-1", PalletStatus.READY_FOR_PUTAWAY, assigned=destination)
    session.commit()
    result = run_sync(putaway_pallet(PalletPutaway(pallet_id=pallet.pallet_id, scanned_location_qr="QR-A", reason="Put away from receiving"), session, operator(session)))
    event = session.query(Transaction).filter_by(pallet_id=pallet.id, action="PUTAWAY").one()
    assert result.current_location_id == destination.id
    assert destination.occupied is True
    assert event.user_id == operator(session).id
    assert event.to_location_id == destination.id
    assert event.notes == "Put away from receiving"
    assert event.event_metadata["destination"]["rack"] == "01"
    assert event.event_metadata["destination"]["level"] == "01"
    assert event.event_metadata["destination"]["position"] == "01"


def test_duplicate_location_is_rejected_and_existing_pallet_keeps_location(db):
    session, _ = db
    occupied = location(session, "R-A-01-01")
    other_slot = location(session, "R-A-01-02")
    first = add_pallet(session, "OCCUPANT", PalletStatus.IN_RACK_HOLD, current=occupied)
    second = add_pallet(session, "DUPLICATE", PalletStatus.READY_FOR_PUTAWAY, assigned=other_slot)
    session.commit()
    with pytest.raises(HTTPException) as error:
        run_sync(putaway_pallet(PalletPutaway(pallet_id=second.pallet_id, scanned_location_qr="QR-A"), session, operator(session)))
    assert error.value.status_code == 409
    session.expire_all()
    assert session.get(Pallet, first.id).current_location_id == occupied.id
    assert session.get(Pallet, second.id).current_location_id is None


def test_move_between_locations_and_remove_keep_history_and_qc_ledger(db):
    session, _ = db
    source = location(session, "R-A-01-01")
    destination = location(session, "R-A-01-02")
    pallet = add_pallet(session, "MOVE-1", PalletStatus.IN_RACK_HOLD, current=source, with_qc=True)
    allocation_count = session.query(QCAllocation).count()
    allocation = session.query(QCAllocation).one()
    session.add(QCReversal(allocation_id=allocation.id, quantity=1, reason="Audit correction"))
    received_datetime = pallet.received_datetime
    expected_release_datetime = pallet.expected_release_datetime
    session.commit()
    moved = run_sync(move_pallet_endpoint(PalletMove(pallet_id=pallet.pallet_id, destination_location_code=destination.location_code, reason="Re-slot for picking"), session, operator(session)))
    move_event = session.query(Transaction).filter_by(pallet_id=pallet.id, action="RACK_MOVED").one()
    assert moved.current_location_id == destination.id
    assert source.occupied is False and destination.occupied is True
    assert move_event.from_location_id == source.id and move_event.to_location_id == destination.id
    assert move_event.event_metadata["source"]["location_code"] == source.location_code
    assert move_event.event_metadata["destination"]["position"] == "02"
    assert session.query(QCAllocation).count() == allocation_count
    assert session.query(QCReversal).count() == 1
    assert moved.received_datetime.replace(tzinfo=timezone.utc) == received_datetime
    assert moved.expected_release_datetime.replace(tzinfo=timezone.utc) == expected_release_datetime

    removed = run_sync(remove_pallet_from_rack_endpoint(PalletRackRemoval(pallet_id=pallet.pallet_id, reason="Clear rack for maintenance"), session, operator(session)))
    removal_event = session.query(Transaction).filter_by(pallet_id=pallet.id, action="RACK_REMOVED").one()
    assert removed.current_location_id is None
    assert destination.occupied is False
    assert removal_event.from_location_id == destination.id and removal_event.to_location_id is None
    assert removal_event.notes == "Clear rack for maintenance"
    assert session.query(Transaction).filter(Transaction.pallet_id == pallet.id, Transaction.action.in_(["RACK_MOVED", "RACK_REMOVED"])).count() == 2
    assert session.query(QCAllocation).count() == allocation_count
    assert session.query(QCReversal).count() == 1
    assert removed.received_datetime.replace(tzinfo=timezone.utc) == received_datetime
    assert removed.expected_release_datetime.replace(tzinfo=timezone.utc) == expected_release_datetime


def test_transferred_out_pallet_cannot_be_moved(db):
    session, _ = db
    source = location(session, "R-A-01-01")
    destination = location(session, "R-A-01-02")
    pallet = add_pallet(session, "TRANSFERRED", PalletStatus.DISPATCHED, current=source)
    session.commit()
    with pytest.raises(HTTPException) as error:
        run_sync(move_pallet_endpoint(PalletMove(pallet_id=pallet.pallet_id, destination_location_code=destination.location_code, reason="Attempted move"), session, operator(session)))
    assert error.value.status_code == 409
    assert session.get(Pallet, pallet.id).current_location_id == source.id


def test_rack_occupancy_reconciliation_matches_pallet_and_location_records(db):
    session, _ = db
    source = location(session, "R-A-01-01")
    pallet = add_pallet(session, "RECONCILE", PalletStatus.IN_RACK_HOLD, current=source)
    session.commit()
    assert reconcile_rack_occupancy(session)["reconciles"] is True
    source.occupied = False
    session.flush()
    mismatch = reconcile_rack_occupancy(session)
    assert mismatch["pallets_without_occupied_flag"] == 1
    assert mismatch["reconciles"] is False


def test_two_simultaneous_moves_cannot_claim_one_destination(db):
    session, factory = db
    source_a = location(session, "R-A-01-01")
    source_b = location(session, "R-A-01-02")
    destination = location(session, "R-B-02-01")
    add_pallet(session, "RACE-A", PalletStatus.IN_RACK_HOLD, current=source_a)
    add_pallet(session, "RACE-B", PalletStatus.IN_RACK_HOLD, current=source_b)
    destination_code = destination.location_code
    session.commit()
    barrier = Barrier(2)

    def attempt(pallet_code):
        own = factory()
        try:
            user = operator(own)
            barrier.wait(timeout=5)
            try:
                run_sync(move_pallet_endpoint(PalletMove(pallet_id=pallet_code, destination_location_code=destination_code, reason="Concurrent slot claim"), own, user))
                return "moved"
            except HTTPException as exc:
                return f"blocked:{exc.status_code}"
        finally:
            own.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(attempt, ["RACE-A", "RACE-B"]))
    session.expire_all()
    occupants = session.query(Pallet).filter_by(current_location_id=destination.id).count()
    assert outcomes.count("moved") == 1
    assert occupants == 1
    assert destination.occupied is True
    assert reconcile_rack_occupancy(session)["reconciles"] is True


def test_concurrent_movement_and_dispatch_leave_consistent_final_occupancy(db):
    session, factory = db
    source = location(session, "R-A-01-01")
    destination = location(session, "R-A-01-02")
    pallet = add_pallet(session, "MOVE-DISPATCH-RACE", PalletStatus.RELEASED, current=source, with_qc=True)
    pallet_code = pallet.pallet_id
    destination_code = destination.location_code
    session.commit()
    barrier = Barrier(2)

    def run_operation(operation):
        own = factory()
        try:
            user = operator(own)
            barrier.wait(timeout=5)
            try:
                if operation == "move":
                    run_sync(move_pallet_endpoint(PalletMove(pallet_id=pallet_code, destination_location_code=destination_code, reason="Concurrent move"), own, user))
                else:
                    run_sync(dispatch_pallet_endpoint(PalletDispatch(pallet_id=pallet_code), own, user))
                return "success"
            except HTTPException as exc:
                return f"blocked:{exc.status_code}"
        finally:
            own.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(run_operation, ["move", "dispatch"]))
    session.expire_all()
    refreshed = session.query(Pallet).filter_by(pallet_id=pallet_code).one()
    assert "success" in outcomes
    if refreshed.status == PalletStatus.DISPATCHED:
        assert refreshed.current_location_id is None
        assert location(session, "R-A-01-01").occupied is False
        assert location(session, "R-A-01-02").occupied is False
    else:
        assert refreshed.current_location_id in {source.id, destination.id}
        assert reconcile_rack_occupancy(session)["reconciles"] is True
