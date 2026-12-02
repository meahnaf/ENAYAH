from sqlalchemy.orm import Session
from sqlalchemy import update
from app.models.pallet import Pallet, LoadType, PalletStatus, OperationalPalletStatus
from app.schemas.pallet import PalletCreate, PalletUpdate
from typing import Optional, List
from datetime import datetime, timedelta, timezone
import re
from app.core.config import settings
from app.models.location import Location, LocationType
from app.models.transaction import Transaction
from app.models.setting import SystemSetting
from app.crud.pallet_item_line import create_item_lines_for_pallet, get_item_lines_by_pallet, get_qc_summary_for_line


def get_pallet(db: Session, pallet_id: int) -> Optional[Pallet]:
    return db.query(Pallet).filter(Pallet.id == pallet_id).first()


def get_pallet_by_pallet_id(db: Session, pallet_id: str) -> Optional[Pallet]:
    return db.query(Pallet).filter(Pallet.pallet_id == pallet_id).first()


def get_pallets(db: Session, skip: int = 0, limit: int = 100):
    return db.query(Pallet).offset(skip).limit(limit).all()


def get_pallets_by_status(db: Session, status: PalletStatus, skip: int = 0, limit: int = 100):
    return db.query(Pallet).filter(Pallet.status == status).offset(skip).limit(limit).all()


def get_pallets_by_load_type(db: Session, load_type: LoadType, skip: int = 0, limit: int = 100):
    return db.query(Pallet).filter(Pallet.load_type == load_type).offset(skip).limit(limit).all()


def refresh_release_eligibility(db: Session, user_id: int) -> None:
    now = datetime.now(timezone.utc)
    due_pallets = db.query(Pallet).filter(
        Pallet.status == PalletStatus.IN_RACK_HOLD,
        Pallet.load_type == LoadType.STORAGE,
        Pallet.expected_release_datetime.isnot(None),
        Pallet.expected_release_datetime <= now,
    ).all()
    for pallet in due_pallets:
        pallet.status = PalletStatus.RELEASE_ELIGIBLE
        db.add(Transaction(
            pallet_id=pallet.id,
            user_id=user_id,
            action="RELEASE_ELIGIBLE",
            previous_status=PalletStatus.IN_RACK_HOLD.value,
            new_status=PalletStatus.RELEASE_ELIGIBLE.value,
            notes="Hold period elapsed; eligibility detected during an authenticated request.",
        ))
    if due_pallets:
        db.commit()


def create_pallet(db: Session, pallet: PalletCreate, user_id: int) -> Pallet:
    # Check for duplicate pallet_id
    existing = get_pallet_by_pallet_id(db, pallet.pallet_id)
    if existing:
        raise ValueError(f"Pallet with ID {pallet.pallet_id} already exists")
    
    # Set arrival timestamp - 48-hour hold starts here and never resets
    arrival_time = datetime.now(timezone.utc)
    
    db_pallet = Pallet(
        pallet_id=pallet.pallet_id,
        load_number=pallet.load_number,
        product_id=pallet.product_id,
        batch_number=pallet.batch_number,
        quantity=pallet.quantity,
        load_type=pallet.load_type,
        production_datetime=pallet.production_datetime,
        created_by=user_id,
        received_datetime=arrival_time,
        # 48-hour hold is fixed from arrival time
        expected_release_datetime=arrival_time + timedelta(hours=48),
        status=(PalletStatus.DISPATCH_READY if pallet.load_type == LoadType.DIRECT_OUT else PalletStatus.RECEIVED)
    )
    
    db.add(db_pallet)
    db.flush()
    
    # Create item lines if provided
    if pallet.item_lines:
        item_lines_data = [line.model_dump() for line in pallet.item_lines]
        create_item_lines_for_pallet(db, db_pallet.id, item_lines_data)
    
    return db_pallet


def update_pallet(db: Session, pallet_id: int, pallet_update: PalletUpdate) -> Optional[Pallet]:
    db_pallet = get_pallet(db, pallet_id)
    if not db_pallet:
        return None
    
    update_data = pallet_update.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(db_pallet, field, value)
    
    db.commit()
    db.refresh(db_pallet)
    return db_pallet


def mark_pallet_wrapped(db: Session, pallet_id: int) -> Optional[Pallet]:
    db_pallet = get_pallet(db, pallet_id)
    if not db_pallet:
        return None
    
    db_pallet.status = PalletStatus.WRAPPED
    db_pallet.wrapped_datetime = datetime.now(timezone.utc)
    db.flush()
    return db_pallet


def mark_pallet_ready_for_putaway(db: Session, pallet_id: int) -> Optional[Pallet]:
    db_pallet = db.query(Pallet).filter(Pallet.id == pallet_id).with_for_update().one_or_none()
    if not db_pallet:
        return None
    if db_pallet.status != PalletStatus.WRAPPED:
        raise ValueError("Pallet must be WRAPPED to reserve a rack location")
    if db_pallet.current_location_id is not None or db_pallet.assigned_location_id is not None:
        raise ValueError("Pallet already has a current or assigned location")
    
    assigned_ids = db.query(Pallet.assigned_location_id).filter(Pallet.assigned_location_id.isnot(None))
    current_ids = db.query(Pallet.current_location_id).filter(Pallet.current_location_id.isnot(None))
    location = db.query(Location).filter(
        Location.active.is_(True),
        Location.occupied.is_(False),
        Location.location_type == LocationType.RACK,
        ~Location.id.in_(assigned_ids),
        ~Location.id.in_(current_ids),
    ).order_by(Location.location_code).with_for_update(skip_locked=True).first()
    if location is None:
        raise ValueError("No available rack locations to assign")

    ready_at = datetime.now(timezone.utc)
    changed = db.execute(update(Pallet).where(
        Pallet.id == pallet_id,
        Pallet.status == PalletStatus.WRAPPED,
        Pallet.current_location_id.is_(None),
        Pallet.assigned_location_id.is_(None),
    ).values(
        status=PalletStatus.READY_FOR_PUTAWAY,
        assigned_location_id=location.id,
        ready_for_putaway_datetime=ready_at,
    ).execution_options(synchronize_session=False))
    if changed.rowcount != 1:
        raise ValueError("Pallet state changed while reserving a rack location")
    db.refresh(db_pallet)
    db.flush()
    return db_pallet


def complete_putaway(db: Session, pallet_id: int, location_id: int) -> Optional[Pallet]:
    db_pallet = db.query(Pallet).filter(Pallet.id == pallet_id).with_for_update().one_or_none()
    if not db_pallet:
        return None

    putaway_at = datetime.now(timezone.utc)
    changed = db.execute(update(Pallet).where(
        Pallet.id == pallet_id,
        Pallet.status == PalletStatus.READY_FOR_PUTAWAY,
        Pallet.current_location_id.is_(None),
        Pallet.assigned_location_id == location_id,
    ).values(
        status=PalletStatus.IN_RACK_HOLD,
        current_location_id=location_id,
        assigned_location_id=None,
        putaway_datetime=putaway_at,
    ).execution_options(synchronize_session=False))
    if changed.rowcount != 1:
        raise ValueError("Pallet state or rack assignment changed during put-away")
    db.refresh(db_pallet)

    # IMPORTANT: Do NOT recalculate expected_release_datetime from putaway time.
    # The 48-hour hold must start from the first receipt time (received_datetime)
    # and never reset, even after putaway or adding item lines.
    # The expected_release_datetime is already set during create_pallet() and
    # should remain unchanged.

    db.flush()
    return db_pallet


def _location_history_snapshot(location: Optional[Location]) -> Optional[dict]:
    if location is None:
        return None
    return {
        "id": location.id,
        "location_code": location.location_code,
        "zone": location.zone,
        "rack": location.rack,
        "level": location.level,
        "position": location.position,
        "location_type": location.location_type.value if location.location_type else None,
    }


def move_pallet_to_location(db: Session, pallet_id: int, destination_id: int, user_id: int, reason: str) -> Pallet:
    """Move a located pallet atomically, preserving an immutable transaction record."""
    pallet = db.query(Pallet).filter(Pallet.id == pallet_id).with_for_update().one_or_none()
    if pallet is None:
        raise ValueError("Pallet not found")
    if pallet.status == PalletStatus.DISPATCHED:
        raise ValueError("Transferred-out pallets cannot be moved")
    if pallet.current_location_id is None:
        raise ValueError("Pallet is not currently in a location")
    if pallet.current_location_id == destination_id:
        raise ValueError("Pallet is already at the requested location")

    location_ids = sorted({pallet.current_location_id, destination_id})
    locked = db.query(Location).filter(Location.id.in_(location_ids)).order_by(Location.id).with_for_update().all()
    locations = {location.id: location for location in locked}
    source = locations.get(pallet.current_location_id)
    destination = locations.get(destination_id)
    if source is None:
        raise ValueError("Pallet source location no longer exists")
    if destination is None or not destination.active:
        raise ValueError("Destination location is missing or inactive")
    if destination.location_type != LocationType.RACK:
        raise ValueError("Pallets can only be moved to configured rack locations")
    if destination.occupied or db.query(Pallet.id).filter(
        Pallet.current_location_id == destination.id, Pallet.id != pallet.id
    ).first():
        raise ValueError("Destination location is already occupied")
    if db.query(Pallet.id).filter(
        Pallet.assigned_location_id == destination.id, Pallet.id != pallet.id
    ).first():
        raise ValueError("Destination location is assigned to another pallet")

    previous_status = pallet.status.value
    source_snapshot = _location_history_snapshot(source)
    destination_snapshot = _location_history_snapshot(destination)
    changed = db.execute(update(Pallet).where(
        Pallet.id == pallet.id,
        Pallet.status == pallet.status,
        Pallet.status != PalletStatus.DISPATCHED,
        Pallet.current_location_id == source.id,
    ).values(current_location_id=destination.id, assigned_location_id=None).execution_options(synchronize_session=False))
    if changed.rowcount != 1:
        raise ValueError("Pallet was moved or transferred concurrently")
    source.occupied = False
    destination.occupied = True
    db.refresh(pallet)
    db.add(Transaction(
        pallet_id=pallet.id,
        user_id=user_id,
        action="RACK_MOVED",
        from_location_id=source.id,
        to_location_id=destination.id,
        previous_status=previous_status,
        new_status=previous_status,
        reason="RACK_MOVED",
        notes=reason,
        event_metadata={
            "pallet_id": pallet.pallet_id,
            "reason": reason,
            "source": source_snapshot,
            "destination": destination_snapshot,
        },
    ))
    db.flush()
    return pallet


def remove_pallet_from_location(db: Session, pallet_id: int, user_id: int, reason: str) -> Pallet:
    """Remove a located pallet from rack occupancy without changing QC or hold data."""
    pallet = db.query(Pallet).filter(Pallet.id == pallet_id).with_for_update().one_or_none()
    if pallet is None:
        raise ValueError("Pallet not found")
    if pallet.status == PalletStatus.DISPATCHED:
        raise ValueError("Transferred-out pallets cannot be moved")
    if pallet.current_location_id is None:
        raise ValueError("Pallet is not currently in a location")

    source = db.query(Location).filter(Location.id == pallet.current_location_id).with_for_update().one_or_none()
    if source is None:
        raise ValueError("Pallet source location no longer exists")
    previous_status = pallet.status.value
    source_snapshot = _location_history_snapshot(source)
    changed = db.execute(update(Pallet).where(
        Pallet.id == pallet.id,
        Pallet.status == pallet.status,
        Pallet.status != PalletStatus.DISPATCHED,
        Pallet.current_location_id == source.id,
    ).values(current_location_id=None, assigned_location_id=None).execution_options(synchronize_session=False))
    if changed.rowcount != 1:
        raise ValueError("Pallet was moved or transferred concurrently")
    source.occupied = False
    db.refresh(pallet)
    db.add(Transaction(
        pallet_id=pallet.id,
        user_id=user_id,
        action="RACK_REMOVED",
        from_location_id=source.id,
        previous_status=previous_status,
        new_status=previous_status,
        reason="RACK_REMOVED",
        notes=reason,
        event_metadata={"pallet_id": pallet.pallet_id, "reason": reason, "source": source_snapshot, "destination": None},
    ))
    db.flush()
    return pallet


def release_pallet(db: Session, pallet_id: int, user_id: int, hold_reason: Optional[str] = None, hold_reason_details: Optional[str] = None) -> Optional[Pallet]:
    db_pallet = get_pallet(db, pallet_id)
    if not db_pallet:
        return None
    
    db_pallet.status = PalletStatus.RELEASED
    db_pallet.actual_release_datetime = datetime.now(timezone.utc)
    db_pallet.released_by = user_id
    db_pallet.current_location_id = None
    db_pallet.assigned_location_id = None
    
    if hold_reason:
        db_pallet.hold_reason = hold_reason
    if hold_reason_details:
        db_pallet.hold_reason_details = hold_reason_details
    
    db.flush()
    return db_pallet


def dispatch_pallet(db: Session, pallet_id: int, user_id: int, expected_status: PalletStatus, expected_location_id: Optional[int]) -> Optional[Pallet]:
    db_pallet = get_pallet(db, pallet_id)
    if not db_pallet:
        return None
    
    dispatched_at = datetime.now(timezone.utc)
    query = update(Pallet).where(
        Pallet.id == pallet_id,
        Pallet.status == expected_status,
        Pallet.current_location_id == expected_location_id if expected_location_id is not None else Pallet.current_location_id.is_(None),
    ).values(
        status=PalletStatus.DISPATCHED,
        dispatched_datetime=dispatched_at,
        dispatched_by=user_id,
        current_location_id=None,
        assigned_location_id=None,
    ).execution_options(synchronize_session=False)
    changed = db.execute(query)
    if changed.rowcount != 1:
        raise ValueError("Pallet state or rack location changed during transfer")
    db.refresh(db_pallet)
    db.flush()
    return db_pallet


def get_overdue_pallets(db: Session) -> List[Pallet]:
    now = datetime.now(timezone.utc)
    return db.query(Pallet).filter(
        Pallet.status.in_([PalletStatus.IN_RACK_HOLD, PalletStatus.RELEASE_ELIGIBLE]),
        Pallet.expected_release_datetime < now,
        Pallet.expected_release_datetime.isnot(None)
    ).all()


def get_ready_for_putaway_pallets(db: Session) -> List[Pallet]:
    return db.query(Pallet).filter(
        Pallet.status == PalletStatus.READY_FOR_PUTAWAY
    ).order_by(Pallet.ready_for_putaway_datetime).all()


def add_item_lines_to_pallet(db: Session, pallet_id: int, lines_data: List[dict]) -> Pallet:
    """Add additional item lines to an existing pallet without resetting the arrival timestamp."""
    db_pallet = get_pallet(db, pallet_id)
    if not db_pallet:
        raise ValueError("Pallet not found")
    
    create_item_lines_for_pallet(db, pallet_id, lines_data)
    db.flush()
    return db_pallet


def get_hold_period_hours(control_number: Optional[str]) -> Optional[int]:
    """
    Determine hold period based on control number prefix.
    Control number starting with '4' = STERILE = 48 hours
    Any other control number = NON-STERILE = 12 hours
    """
    normalized = re.sub(r"[-\s]", "", str(control_number or ""))
    if not normalized or not normalized.isdigit():
        return None
    if normalized.startswith('4'):
        return 48  # Sterile
    return 12  # Non-sterile


def _check_qc_and_hold_eligibility(db: Session, pallet: Pallet, now: Optional[datetime] = None) -> dict:
    """
    Check if a pallet is eligible for dispatch.
    Requirements:
    1. Hold period based on control number (48h for sterile/4xxxx, 12h for non-sterile)
    2. All item lines are fully QC released
    3. Every active line must satisfy its applicable hold period
    
    Returns dict with eligibility status and details.
    """
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    
    # Check arrival timestamp
    arrival = pallet.received_datetime
    if not arrival:
        return {
            "eligible": False,
            "reason": "No arrival timestamp",
            "hours_elapsed": 0,
            "hours_required": 48,
            "qc_complete": False,
            "missing_lines": [],
            "hold_incomplete_lines": [],
        }
    
    # Check QC release for all item lines
    item_lines = get_item_lines_by_pallet(db, pallet.id, active_only=True)
    
    qc_summaries = [get_qc_summary_for_line(db, line) for line in item_lines]
    qc_complete = bool(item_lines) and all(summary["complete"] for summary in qc_summaries)
    missing_lines = [
        {
            "item_code": summary["item_code"],
            "control_number": summary["control_number"],
            "required_qty": summary["required_qty"],
            "released_qty": summary["released_qty"],
            "partial": summary["partial"],
        }
        for summary in qc_summaries
        if not summary["complete"]
    ]

    arrival_tz = arrival if arrival.tzinfo else arrival.replace(tzinfo=timezone.utc)
    hours_elapsed = (now - arrival_tz).total_seconds() / 3600
    hold_incomplete_lines = []
    invalid_control_lines = []
    for line in item_lines:
        required_hours = get_hold_period_hours(line.control_number)
        if required_hours is None or not (line.item_code or "").strip() or line.quantity is None or line.quantity <= 0:
            invalid_control_lines.append({
                "item_code": line.item_code,
                "control_number": line.control_number,
                "reason": "Missing or invalid active item line data",
            })
            continue
        if hours_elapsed < required_hours:
            hold_incomplete_lines.append({
                "item_code": line.item_code,
                "control_number": line.control_number,
                "hours_elapsed": hours_elapsed,
                "hours_required": required_hours,
            })

    hold_complete = bool(item_lines) and not invalid_control_lines and not hold_incomplete_lines
    
    eligible = hold_complete and qc_complete
    
    return {
        "eligible": eligible,
        "reason": None if eligible else (
            "No active verified item lines" if not item_lines else
            "Missing or invalid Control Number or item line" if invalid_control_lines else
            "Hold period not complete" if not hold_complete else
            "QC release incomplete" if not qc_complete else
            "Both conditions not met"
        ),
        "hours_elapsed": round(hours_elapsed, 2),
        "hours_required": 48,  # Default for display, actual per-line
        "hold_complete": hold_complete,
        "qc_complete": qc_complete,
        "missing_lines": missing_lines,
        "hold_incomplete_lines": hold_incomplete_lines,
        "invalid_control_lines": invalid_control_lines,
    }


def _pallet_workflow_allows_transfer(pallet: Pallet) -> bool:
    return (
        pallet.load_type == LoadType.STORAGE and pallet.status in (
            PalletStatus.IN_RACK_HOLD, PalletStatus.RELEASE_ELIGIBLE, PalletStatus.RELEASED,
        )
    ) or (
        pallet.load_type == LoadType.DIRECT_OUT and pallet.status == PalletStatus.DISPATCH_READY
    )


def calculate_operational_status(db: Session, pallet: Pallet, now: Optional[datetime] = None) -> dict:
    """Return one read-only operational status plus any eligibility exceptions."""
    if pallet.status == PalletStatus.DISPATCHED:
        return {"status": OperationalPalletStatus.TRANSFERRED_OUT.value, "exceptions": []}

    lines = get_item_lines_by_pallet(db, pallet.id, active_only=True)
    if not lines:
        return {
            "status": OperationalPalletStatus.QC_HOLD.value,
            "exceptions": ["No active verified item lines"],
        }

    summaries = [get_qc_summary_for_line(db, line) for line in lines]
    verified = [
        bool((line.item_code or "").strip())
        and get_hold_period_hours(line.control_number) is not None
        and line.quantity is not None
        and line.quantity > 0
        for line in lines
    ]
    allocated = sum(summary["released_qty"] for summary in summaries)
    qc_complete = all(summary["complete"] for summary in summaries) and all(verified)
    exceptions = []
    for line, is_verified in zip(lines, verified):
        if not is_verified:
            exceptions.append(f"Item line {line.id} has missing or invalid control, item code, or quantity")

    if allocated <= 0:
        status = OperationalPalletStatus.QC_HOLD
    elif not qc_complete:
        status = OperationalPalletStatus.PARTIALLY_RELEASED
    else:
        eligibility = _check_qc_and_hold_eligibility(db, pallet, now)
        if not eligibility["hold_complete"]:
            status = OperationalPalletStatus.WAITING_FOR_HOLD_TIME
            if eligibility.get("invalid_control_lines"):
                exceptions.extend(
                    f"Item line {entry['item_code'] or entry['control_number'] or 'unknown'}: {entry['reason']}"
                    for entry in eligibility["invalid_control_lines"]
                )
        elif eligibility["eligible"] and _pallet_workflow_allows_transfer(pallet):
            status = OperationalPalletStatus.READY_TO_TRANSFER
        else:
            # QC and hold requirements are complete; the existing warehouse
            # release/dispatch workflow still has a step to finish.
            status = OperationalPalletStatus.FULLY_QC_RELEASED

    return {"status": status.value, "exceptions": exceptions}


def check_dispatch_eligibility(db: Session, pallet: Pallet, now: Optional[datetime] = None) -> dict:
    """Return transfer eligibility from the same operational status used by all read surfaces."""
    now = now or datetime.now(timezone.utc)
    result = _check_qc_and_hold_eligibility(db, pallet, now)
    status = calculate_operational_status(db, pallet, now)["status"]
    result["operational_status"] = status
    result["eligible"] = status == OperationalPalletStatus.READY_TO_TRANSFER.value
    if not result["eligible"] and result["reason"] is None:
        result["reason"] = "Pallet workflow state does not permit transfer"
    return result


def get_ready_for_transfer_pallets(db: Session, now: Optional[datetime] = None) -> List[Pallet]:
    """
    Get pallets that are ready for transfer/dispatch.
    Must satisfy every active line's hold period and complete QC release.
    Sorted by arrival time (FIFO).
    """
    now = now or datetime.now(timezone.utc)
    pallets = db.query(Pallet).filter(
        Pallet.status != PalletStatus.DISPATCHED,
        Pallet.received_datetime.isnot(None),
    ).all()
    
    eligible_pallets = []
    for pallet in pallets:
        if calculate_operational_status(db, pallet, now)["status"] == OperationalPalletStatus.READY_TO_TRANSFER.value:
            eligible_pallets.append(pallet)
    
    # Sort by arrival time (FIFO)
    eligible_pallets.sort(key=lambda p: p.received_datetime or datetime.min)
    
    return eligible_pallets
