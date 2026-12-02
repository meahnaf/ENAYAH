from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from typing import List, Optional
from app.core.database import get_db
from app.crud.pallet import (
    get_pallet, get_pallet_by_pallet_id, get_pallets, get_pallets_by_status,
    get_pallets_by_load_type, create_pallet, update_pallet, mark_pallet_wrapped,
    mark_pallet_ready_for_putaway, complete_putaway, release_pallet, dispatch_pallet,
    get_overdue_pallets, get_ready_for_putaway_pallets, refresh_release_eligibility,
    add_item_lines_to_pallet, check_dispatch_eligibility, get_ready_for_transfer_pallets,
    get_hold_period_hours, calculate_operational_status,
    move_pallet_to_location, remove_pallet_from_location
)
from app.crud.transaction import create_transaction
from app.crud.pallet_item_line import get_item_lines_by_pallet, get_qc_summary_for_line, deactivate_item_line, reverse_qc_allocation
from app.schemas.pallet import (
    Pallet, PalletCreate, PalletUpdate, PalletScan, PalletWrap,
    PalletPutaway, PalletRelease, PalletDispatch, PalletQCDecision, PalletMove, PalletRackRemoval
)
from app.schemas.pallet_item_line import PalletItemLineDeactivate
from app.schemas.transaction import TransactionCreate
from app.core.deps import get_current_active_user, require_role
from app.models.user import User as UserModel, UserRole
from app.models.pallet import Pallet as PalletModel, PalletStatus, LoadType
from app.models.pallet_item_line import PalletItemLine
from app.models.location import Location, LocationType
from app.models.qc_release import QCAllocation, QCReversal
from app.schemas.qc_release import QCAllocationReverse
from fastapi.responses import StreamingResponse
import csv
import io

router = APIRouter()


def _attach_operational_status(db: Session, pallet, now=None):
    result = calculate_operational_status(db, pallet, now)
    pallet.operational_status = result["status"]
    pallet.operational_status_exceptions = result["exceptions"]
    return pallet


def _location_snapshot(location: Optional[Location]):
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


@router.get("/export/csv")
async def export_pallets_csv(
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_role(UserRole.SUPERVISOR, UserRole.ADMIN)),
):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Pallet ID", "Load Number", "Product Code", "Product Name", "Batch", "Quantity",
        "Load Type", "Status", "Operational Status", "Current Location", "Assigned Location", "Received",
        "Put Away", "Expected Release", "Actual Release", "Dispatched",
    ])
    for pallet in get_pallets(db, skip=0, limit=100000):
        writer.writerow([
            pallet.pallet_id, pallet.load_number, pallet.product.product_code if pallet.product else "",
            pallet.product.product_name if pallet.product else "", pallet.batch_number, pallet.quantity,
            pallet.load_type.value, pallet.status.value, calculate_operational_status(db, pallet)["status"],
            pallet.current_location.location_code if pallet.current_location else "",
            pallet.assigned_location.location_code if pallet.assigned_location else "",
            pallet.received_datetime.isoformat() if pallet.received_datetime else "",
            pallet.putaway_datetime.isoformat() if pallet.putaway_datetime else "",
            pallet.expected_release_datetime.isoformat() if pallet.expected_release_datetime else "",
            pallet.actual_release_datetime.isoformat() if pallet.actual_release_datetime else "",
            pallet.dispatched_datetime.isoformat() if pallet.dispatched_datetime else "",
        ])
    return StreamingResponse(
        iter([output.getvalue()]), media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=pallet-report.csv"},
    )


@router.get("/", response_model=List[Pallet])
async def read_pallets(
    skip: int = 0,
    limit: int = 100,
    status: PalletStatus = None,
    load_type: LoadType = None,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(get_current_active_user)
):
    if status:
        pallets = get_pallets_by_status(db, status, skip=skip, limit=limit)
    elif load_type:
        pallets = get_pallets_by_load_type(db, load_type, skip=skip, limit=limit)
    else:
        pallets = get_pallets(db, skip=skip, limit=limit)
    now = datetime.now(timezone.utc)
    return [_attach_operational_status(db, pallet, now) for pallet in pallets]


@router.get("/ready-putaway/queue", response_model=List[Pallet])
async def get_ready_for_putaway_queue(
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_role(UserRole.FORKLIFT, UserRole.SUPERVISOR, UserRole.ADMIN))
):
    return [_attach_operational_status(db, pallet) for pallet in get_ready_for_putaway_pallets(db)]


@router.get("/overdue/list", response_model=List[Pallet])
async def get_overdue_list(
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_role(UserRole.SUPERVISOR, UserRole.ADMIN))
):
    return [_attach_operational_status(db, pallet) for pallet in get_overdue_pallets(db)]


@router.get("/qc-pending", response_model=List[Pallet])
async def get_qc_pending(
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_role(UserRole.QC, UserRole.SUPERVISOR, UserRole.ADMIN))
):
    return [_attach_operational_status(db, pallet) for pallet in get_pallets_by_status(db, PalletStatus.QC_HOLD)]


@router.get("/ready-transfer/list", response_model=List[Pallet])
async def get_ready_for_transfer_list(
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(get_current_active_user)
):
    """Get pallets ready for transfer (48h hold complete + QC fully released). FIFO sorted."""
    now = datetime.now(timezone.utc)
    return [_attach_operational_status(db, pallet, now) for pallet in get_ready_for_transfer_pallets(db, now)]


@router.get("/{pallet_id}", response_model=Pallet)
async def read_pallet(
    pallet_id: int,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(get_current_active_user)
):
    pallet = get_pallet(db, pallet_id)
    if pallet is None:
        raise HTTPException(status_code=404, detail="Pallet not found")
    return _attach_operational_status(db, pallet)


@router.post("/", response_model=Pallet)
async def create_pallet_endpoint(
    pallet: PalletCreate,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_role(UserRole.WAREHOUSE, UserRole.ADMIN))
):
    try:
        db_pallet = create_pallet(db, pallet, current_user.id)
        
        # Create transaction
        create_transaction(db, TransactionCreate(
            pallet_id=db_pallet.id,
            action="RECEIVED",
            new_status=db_pallet.status.value
        ), current_user.id)
        db.commit()
        
        return db_pallet
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/scan", response_model=Pallet)
async def scan_pallet(
    scan: PalletScan,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_role(UserRole.WAREHOUSE, UserRole.FORKLIFT, UserRole.QC, UserRole.SUPERVISOR, UserRole.ADMIN))
):
    pallet = get_pallet_by_pallet_id(db, scan.pallet_id)
    if not pallet:
        raise HTTPException(status_code=404, detail="Pallet not found")
    
    # Create transaction for scan
    create_transaction(db, TransactionCreate(
        pallet_id=pallet.id,
        action="SCANNED",
        previous_status=pallet.status.value,
        new_status=pallet.status.value
    ), current_user.id)
    db.commit()
    return _attach_operational_status(db, pallet)


@router.post("/wrap", response_model=Pallet)
async def wrap_pallet(
    wrap: PalletWrap,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_role(UserRole.WAREHOUSE, UserRole.ADMIN))
):
    pallet = get_pallet_by_pallet_id(db, wrap.pallet_id)
    if not pallet:
        raise HTTPException(status_code=404, detail="Pallet not found")
    
    if pallet.status != PalletStatus.RECEIVED and pallet.status != PalletStatus.SCANNED:
        raise HTTPException(status_code=400, detail="Pallet must be in RECEIVED or SCANNED status to wrap")
    
    previous_status = pallet.status
    db_pallet = mark_pallet_wrapped(db, pallet.id)
    
    # Create transaction
    create_transaction(db, TransactionCreate(
        pallet_id=db_pallet.id,
        action="WRAPPED",
        previous_status=previous_status.value,
        new_status=PalletStatus.WRAPPED.value
    ), current_user.id)
    db.commit()
    
    return db_pallet


@router.post("/ready-putaway", response_model=Pallet)
async def mark_ready_for_putaway(
    wrap: PalletWrap,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_role(UserRole.WAREHOUSE, UserRole.ADMIN))
):
    pallet = get_pallet_by_pallet_id(db, wrap.pallet_id)
    if not pallet:
        raise HTTPException(status_code=404, detail="Pallet not found")
    
    if pallet.status != PalletStatus.WRAPPED:
        raise HTTPException(status_code=400, detail="Pallet must be WRAPPED to mark ready for putaway")
    
    previous_status = pallet.status
    try:
        db_pallet = mark_pallet_ready_for_putaway(db, pallet.id)
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(e))
    
    # Create transaction
    create_transaction(db, TransactionCreate(
        pallet_id=db_pallet.id,
        action="READY_FOR_PUTAWAY",
        previous_status=previous_status.value,
        new_status=PalletStatus.READY_FOR_PUTAWAY.value,
        to_location_id=db_pallet.assigned_location_id,
        metadata={
            "rack_assigned": True,
            "destination": _location_snapshot(db.query(Location).filter(Location.id == db_pallet.assigned_location_id).first()),
        }
    ), current_user.id)
    db.commit()
    
    return db_pallet


@router.post("/putaway", response_model=Pallet)
async def putaway_pallet(
    putaway: PalletPutaway,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_role(UserRole.FORKLIFT, UserRole.SUPERVISOR, UserRole.ADMIN))
):
    pallet = db.query(PalletModel).filter(
        PalletModel.pallet_id == putaway.pallet_id
    ).with_for_update().first()
    if not pallet:
        raise HTTPException(status_code=404, detail="Pallet not found")

    if pallet.status == PalletStatus.DISPATCHED:
        raise HTTPException(status_code=409, detail="Transferred-out pallets cannot be put away")
    
    if pallet.status != PalletStatus.READY_FOR_PUTAWAY:
        raise HTTPException(status_code=400, detail="Pallet must be READY_FOR_PUTAWAY to put away")
    
    # Validate location exists
    from app.crud.location import get_location
    from app.crud.location import get_location_by_qr, get_location_by_code
    location = get_location_by_qr(db, putaway.scanned_location_qr) or get_location_by_code(db, putaway.scanned_location_qr)
    if not location:
        raise HTTPException(status_code=404, detail="Scanned rack QR code was not found")
    location = db.query(Location).filter(Location.id == location.id).with_for_update().first()
    if location is None:
        raise HTTPException(status_code=404, detail="Scanned rack location was not found")
    if not location.active:
        raise HTTPException(status_code=400, detail="Scanned rack location is inactive")
    if location.location_type != LocationType.RACK:
        raise HTTPException(status_code=400, detail="Put-away destination must be a configured rack location")
    if location.occupied:
        raise HTTPException(status_code=409, detail="Scanned rack location is already occupied")
    if db.query(PalletModel.id).filter(PalletModel.current_location_id == location.id).first():
        raise HTTPException(status_code=409, detail="A pallet is already recorded at this rack")
    if db.query(PalletModel.id).filter(PalletModel.assigned_location_id == location.id, PalletModel.id != pallet.id).first():
        raise HTTPException(status_code=409, detail="This rack is assigned to another pallet")
    expected_location = get_location(db, pallet.assigned_location_id) if pallet.assigned_location_id else None
    if expected_location is None:
        raise HTTPException(status_code=409, detail="Pallet has no assigned rack. Return it to the warehouse queue for assignment.")
    if expected_location.id != location.id:
        raise HTTPException(status_code=400, detail=f"WRONG LOCATION. Expected: {expected_location.location_code}. Scanned: {location.location_code}.")
    
    previous_status = pallet.status
    reason = (putaway.reason or "Put-away").strip()
    if not reason:
        raise HTTPException(status_code=400, detail="Put-away reason is required")
    try:
        db_pallet = complete_putaway(db, pallet.id, location.id)
        location.occupied = True
        create_transaction(db, TransactionCreate(
            pallet_id=db_pallet.id,
            action="PUTAWAY",
            previous_status=previous_status.value,
            new_status=PalletStatus.IN_RACK_HOLD.value,
            from_location_id=None,
            to_location_id=location.id,
            reason="PUTAWAY",
            notes=reason,
            metadata={"pallet_id": pallet.pallet_id, "reason": reason, "destination": _location_snapshot(location)},
        ), current_user.id)
        db.commit()
        return db_pallet
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Rack occupancy changed during put-away; retry the operation") from exc


@router.post("/move", response_model=Pallet)
async def move_pallet_endpoint(
    request: PalletMove,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_role(UserRole.FORKLIFT, UserRole.SUPERVISOR, UserRole.ADMIN)),
):
    if not request.reason.strip():
        raise HTTPException(status_code=400, detail="Movement reason is required")
    pallet = get_pallet_by_pallet_id(db, request.pallet_id)
    if pallet is None:
        raise HTTPException(status_code=404, detail="Pallet not found")
    from app.crud.location import get_location_by_code, get_location_by_qr
    destination = get_location_by_qr(db, request.destination_location_code) or get_location_by_code(db, request.destination_location_code)
    if destination is None:
        raise HTTPException(status_code=404, detail="Destination location was not found")
    try:
        moved = move_pallet_to_location(db, pallet.id, destination.id, current_user.id, request.reason.strip())
        db.commit()
        return _attach_operational_status(db, moved)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Rack occupancy changed during movement; retry the operation") from exc


@router.post("/remove-from-rack", response_model=Pallet)
async def remove_pallet_from_rack_endpoint(
    request: PalletRackRemoval,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_role(UserRole.FORKLIFT, UserRole.SUPERVISOR, UserRole.ADMIN)),
):
    if not request.reason.strip():
        raise HTTPException(status_code=400, detail="Removal reason is required")
    pallet = get_pallet_by_pallet_id(db, request.pallet_id)
    if pallet is None:
        raise HTTPException(status_code=404, detail="Pallet not found")
    try:
        removed = remove_pallet_from_location(db, pallet.id, current_user.id, request.reason.strip())
        db.commit()
        return _attach_operational_status(db, removed)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Rack occupancy changed during removal; retry the operation") from exc


@router.post("/release", response_model=Pallet)
async def release_pallet_endpoint(
    release: PalletRelease,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_role(UserRole.SUPERVISOR, UserRole.QC, UserRole.ADMIN))
):
    refresh_release_eligibility(db, current_user.id)
    pallet = db.query(PalletModel).filter(
        PalletModel.pallet_id == release.pallet_id
    ).with_for_update().first()
    if not pallet:
        raise HTTPException(status_code=404, detail="Pallet not found")
    
    if pallet.load_type == LoadType.DIRECT_OUT:
        raise HTTPException(status_code=400, detail="DIRECT_OUT loads should use dispatch endpoint")
    
    if pallet.status not in (PalletStatus.IN_RACK_HOLD, PalletStatus.RELEASE_ELIGIBLE):
        raise HTTPException(status_code=400, detail="Pallet must be on a storage hold to release")
    
    # Check if overdue and require reason
    from datetime import datetime, timezone
    expected_release = pallet.expected_release_datetime
    if expected_release and expected_release.tzinfo is None:
        expected_release = expected_release.replace(tzinfo=timezone.utc)
    now = datetime.now(timezone.utc)
    if pallet.status != PalletStatus.RELEASE_ELIGIBLE and (expected_release is None or now < expected_release):
        raise HTTPException(status_code=400, detail="Pallet is not yet eligible for release")
    if expected_release and now > expected_release:
        if not release.hold_reason or not release.hold_reason.strip():
            raise HTTPException(status_code=400, detail="Hold reason is required for overdue pallets")
        if release.hold_reason.value == "Other" and not (release.hold_reason_details or "").strip():
            raise HTTPException(status_code=400, detail="Details are required when the hold reason is Other")
    
    previous_status = pallet.status
    previous_location_id = pallet.current_location_id
    previous_location = None
    if previous_location_id:
        previous_location = db.query(Location).filter(Location.id == previous_location_id).with_for_update().one_or_none()
    hold_reason = release.hold_reason.value if release.hold_reason else None
    db_pallet = release_pallet(db, pallet.id, current_user.id, hold_reason, release.hold_reason_details)
    
    # Update location as not occupied
    if previous_location_id:
        from app.crud.location import get_location
        if previous_location:
            previous_location.occupied = False
    
    # Create transaction
    if expected_release and now > expected_release and hold_reason:
        create_transaction(db, TransactionCreate(
            pallet_id=db_pallet.id,
            action="HOLD_REASON_ADDED",
            previous_status=previous_status.value,
            new_status=previous_status.value,
            from_location_id=previous_location_id,
            reason=hold_reason,
            notes=release.hold_reason_details,
        ), current_user.id)
    create_transaction(db, TransactionCreate(
        pallet_id=db_pallet.id,
        action="RELEASED",
        previous_status=previous_status.value,
        new_status=PalletStatus.RELEASED.value,
        from_location_id=previous_location_id,
        reason=hold_reason,
        notes=release.hold_reason_details,
        metadata={"pallet_id": pallet.pallet_id, "source": _location_snapshot(previous_location), "destination": None},
    ), current_user.id)
    db.commit()
    
    return db_pallet


@router.post("/dispatch", response_model=Pallet)
async def dispatch_pallet_endpoint(
    dispatch: PalletDispatch,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_role(UserRole.WAREHOUSE, UserRole.SUPERVISOR, UserRole.ADMIN))
):
    # Lock pallet record to prevent concurrent dispatch
    pallet = db.query(PalletModel).filter(
        PalletModel.pallet_id == dispatch.pallet_id
    ).with_for_update().first()
    
    if not pallet:
        raise HTTPException(status_code=404, detail="Pallet not found")
    
    if pallet.status == PalletStatus.DISPATCHED:
        raise HTTPException(status_code=400, detail="Pallet has already been dispatched")

    # Recheck dispatch eligibility at dispatch time (QC + hold validation)
    eligibility = check_dispatch_eligibility(db, pallet)
    if not eligibility["eligible"]:
        raise HTTPException(
            status_code=400,
            detail=f"Pallet not eligible for dispatch: {eligibility['reason']}"
        )

    # Status requirements
    if pallet.load_type == LoadType.STORAGE and pallet.status not in (
        PalletStatus.IN_RACK_HOLD, PalletStatus.RELEASE_ELIGIBLE, PalletStatus.RELEASED,
    ):
        raise HTTPException(status_code=400, detail="STORAGE pallets must be on rack hold or released before dispatch")
    
    # DIRECT_OUT must also satisfy QC and hold requirements (via eligibility check above)
    if pallet.load_type == LoadType.DIRECT_OUT and pallet.status != PalletStatus.DISPATCH_READY:
        raise HTTPException(status_code=400, detail="DIRECT_OUT pallets must be DISPATCH_READY")
    
    previous_status = pallet.status
    previous_location_id = pallet.current_location_id
    previous_location = None
    if previous_location_id:
        previous_location = db.query(Location).filter(Location.id == previous_location_id).with_for_update().one_or_none()
    try:
        db_pallet = dispatch_pallet(db, pallet.id, current_user.id, previous_status, previous_location_id)
        if previous_location:
            previous_location.occupied = False
        create_transaction(db, TransactionCreate(
            pallet_id=db_pallet.id,
            action="DISPATCHED",
            previous_status=previous_status.value,
            new_status=PalletStatus.DISPATCHED.value,
            from_location_id=previous_location_id,
            reason="TRANSFERRED_OUT",
            metadata={"pallet_id": pallet.pallet_id, "source": _location_snapshot(previous_location), "destination": None},
        ), current_user.id)
        db.commit()
        return db_pallet
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Pallet or rack changed during transfer; retry the operation") from exc


@router.post("/qc-approve", response_model=Pallet)
async def qc_approve_pallet(
    pallet_scan: PalletScan,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_role(UserRole.QC, UserRole.SUPERVISOR, UserRole.ADMIN))
):
    pallet = get_pallet_by_pallet_id(db, pallet_scan.pallet_id)
    if not pallet:
        raise HTTPException(status_code=404, detail="Pallet not found")
    
    if pallet.status != PalletStatus.QC_HOLD:
        raise HTTPException(status_code=400, detail="Pallet must be in QC_HOLD status to approve")
    
    previous_status = pallet.status
    pallet.status = PalletStatus.RELEASE_ELIGIBLE
    
    # Create transaction
    create_transaction(db, TransactionCreate(
        pallet_id=pallet.id,
        action="QC_APPROVED",
        previous_status=previous_status.value,
        new_status=PalletStatus.RELEASE_ELIGIBLE.value
    ), current_user.id)
    db.commit()
    
    return pallet


@router.post("/qc-reject", response_model=Pallet)
async def qc_reject_pallet(
    decision: PalletQCDecision,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_role(UserRole.QC, UserRole.SUPERVISOR, UserRole.ADMIN))
):
    pallet = get_pallet_by_pallet_id(db, decision.pallet_id)
    if not pallet:
        raise HTTPException(status_code=404, detail="Pallet not found")
    
    if pallet.status != PalletStatus.QC_HOLD:
        raise HTTPException(status_code=400, detail="Pallet must be in QC_HOLD status to reject")
    
    if not decision.reason or not decision.reason.strip():
        raise HTTPException(status_code=400, detail="Rejection reason is required")
    
    previous_status = pallet.status
    pallet.status = PalletStatus.QUARANTINE
    pallet.hold_reason = "QC Rejection"
    pallet.hold_reason_details = decision.reason.strip()
    
    # Create transaction
    create_transaction(db, TransactionCreate(
        pallet_id=pallet.id,
        action="QC_REJECTED",
        previous_status=previous_status.value,
        new_status=PalletStatus.QUARANTINE.value,
        reason="QC Rejection",
        notes=decision.reason.strip()
    ), current_user.id)
    db.commit()
    
    return pallet


@router.post("/qc-hold", response_model=Pallet)
async def qc_hold_pallet(
    decision: PalletQCDecision,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_role(UserRole.QC, UserRole.ADMIN))
):
    pallet = get_pallet_by_pallet_id(db, decision.pallet_id)
    if not pallet:
        raise HTTPException(status_code=404, detail="Pallet not found")
    
    if pallet.status != PalletStatus.IN_RACK_HOLD:
        raise HTTPException(status_code=400, detail="Pallet must be in IN_RACK_HOLD status to place on QC hold")
    
    if not decision.reason or not decision.reason.strip():
        raise HTTPException(status_code=400, detail="Hold reason is required")
    
    previous_status = pallet.status
    pallet.status = PalletStatus.QC_HOLD
    pallet.hold_reason = "QC Hold"
    pallet.hold_reason_details = decision.reason.strip()
    
    # Create transaction
    create_transaction(db, TransactionCreate(
        pallet_id=pallet.id,
        action="QC_HOLD",
        previous_status=previous_status.value,
        new_status=PalletStatus.QC_HOLD.value,
        reason="QC Hold",
        notes=decision.reason.strip()
    ), current_user.id)
    db.commit()
    
    return pallet


@router.post("/{pallet_id}/item-lines", response_model=Pallet)
async def add_item_lines(
    pallet_id: int,
    lines: List[dict],
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_role(UserRole.WAREHOUSE, UserRole.ADMIN))
):
    """Add additional item lines to an existing pallet. Does not reset arrival timestamp."""
    pallet = get_pallet(db, pallet_id)
    if not pallet:
        raise HTTPException(status_code=404, detail="Pallet not found")
    
    if pallet.status == PalletStatus.DISPATCHED:
        raise HTTPException(status_code=400, detail="Cannot add lines to dispatched pallet")
    
    try:
        db_pallet = add_item_lines_to_pallet(db, pallet_id, lines)
        
        # Create transaction
        create_transaction(db, TransactionCreate(
            pallet_id=pallet.id,
            action="ITEM_LINES_ADDED",
            new_status=pallet.status.value,
            metadata={"lines_added": len(lines)}
        ), current_user.id)
        db.commit()
        
        return db_pallet
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{pallet_id}/item-lines")
async def get_pallet_item_lines(
    pallet_id: int,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(get_current_active_user)
):
    """Get all item lines for a pallet with QC summary."""
    pallet = get_pallet(db, pallet_id)
    if not pallet:
        raise HTTPException(status_code=404, detail="Pallet not found")
    
    item_lines = get_item_lines_by_pallet(db, pallet_id)
    lines_with_qc = []
    
    for line in item_lines:
        qc_summary = get_qc_summary_for_line(db, line)
        allocation_details = []
        for allocation in db.query(QCAllocation).filter_by(pallet_item_line_id=line.id).order_by(QCAllocation.id).all():
            reversed_quantity = db.query(func.coalesce(func.sum(QCReversal.quantity), 0)).filter(
                QCReversal.allocation_id == allocation.id
            ).scalar() or 0
            allocation_details.append({
                "id": allocation.id,
                "quantity": float(allocation.quantity),
                "reversed_quantity": float(reversed_quantity),
                "effective_quantity": float(max(allocation.quantity - reversed_quantity, 0)),
            })
        lines_with_qc.append({
            "id": line.id,
            "barcode": line.barcode,
            "item_code": line.item_code,
            "control_number": line.control_number,
            "batch_number": line.batch_number,
            "quantity": float(line.quantity),
            "active": line.active,
            "qc_summary": qc_summary,
            "allocations": allocation_details,
        })
    
    return {
        "pallet_id": pallet.pallet_id,
        "item_lines": lines_with_qc,
    }


@router.post("/{pallet_id}/item-lines/{line_id}/allocations/{allocation_id}/reverse")
async def reverse_pallet_item_line_qc_allocation(
    pallet_id: int,
    line_id: int,
    allocation_id: int,
    request: QCAllocationReverse,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_role(UserRole.QC, UserRole.SUPERVISOR, UserRole.ADMIN)),
):
    pallet = db.query(PalletModel).filter(PalletModel.id == pallet_id).with_for_update().one_or_none()
    if pallet is None:
        raise HTTPException(status_code=404, detail="Pallet not found")
    if pallet.status == PalletStatus.DISPATCHED:
        raise HTTPException(status_code=409, detail="Cannot reverse QC allocation on a transferred pallet")
    line = db.query(PalletItemLine).filter(
        PalletItemLine.id == line_id,
        PalletItemLine.pallet_id == pallet.id,
        PalletItemLine.active.is_(True),
    ).with_for_update().one_or_none()
    if line is None:
        raise HTTPException(status_code=404, detail="Active item line not found on this pallet")
    allocation = db.query(QCAllocation).filter(
        QCAllocation.id == allocation_id,
        QCAllocation.pallet_item_line_id == line.id,
    ).with_for_update().one_or_none()
    if allocation is None:
        raise HTTPException(status_code=404, detail="QC allocation not found on this item line")
    reason = request.reason.strip()
    if not reason:
        raise HTTPException(status_code=400, detail="A reversal reason is required")

    previous = calculate_operational_status(db, pallet)
    try:
        reversal = reverse_qc_allocation(db, allocation.id, request.quantity, reason, current_user.id)
        current = calculate_operational_status(db, pallet)
        create_transaction(db, TransactionCreate(
            pallet_id=pallet.id,
            action="QC_ALLOCATION_REVERSED",
            previous_status=previous["status"],
            new_status=current["status"],
            reason="QC_CORRECTION",
            notes=reason,
            metadata={
                "item_line_id": line.id,
                "allocation_id": allocation.id,
                "reversal_id": reversal.id,
                "quantity": float(reversal.quantity),
            },
        ), current_user.id)
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="QC allocation changed during reversal; retry the operation") from exc

    return {
        "pallet_id": pallet.pallet_id,
        "item_line_id": line.id,
        "allocation_id": allocation.id,
        "reversal_id": reversal.id,
        "reversed_quantity": float(reversal.quantity),
        "operational_status": current["status"],
        "qc_summary": get_qc_summary_for_line(db, line),
    }


@router.post("/{pallet_id}/item-lines/{line_id}/deactivate")
async def deactivate_pallet_item_line(
    pallet_id: int,
    line_id: int,
    request: PalletItemLineDeactivate,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_role(UserRole.WAREHOUSE, UserRole.SUPERVISOR, UserRole.ADMIN)),
):
    pallet = db.query(PalletModel).filter(PalletModel.id == pallet_id).with_for_update().one_or_none()
    if pallet is None:
        raise HTTPException(status_code=404, detail="Pallet not found")
    if pallet.status == PalletStatus.DISPATCHED:
        raise HTTPException(status_code=409, detail="Cannot deactivate a line on a transferred pallet")
    line = db.query(PalletItemLine).filter(
        PalletItemLine.id == line_id,
        PalletItemLine.pallet_id == pallet.id,
    ).with_for_update().one_or_none()
    if line is None:
        raise HTTPException(status_code=404, detail="Item line not found on this pallet")
    if not request.reason.strip():
        raise HTTPException(status_code=400, detail="A deactivation reason is required")

    previous = calculate_operational_status(db, pallet)
    try:
        deactivate_item_line(db, line_id, request.reason.strip(), current_user.id)
        current = calculate_operational_status(db, pallet)
        create_transaction(db, TransactionCreate(
            pallet_id=pallet.id,
            action="ITEM_LINE_DEACTIVATED",
            previous_status=previous["status"],
            new_status=current["status"],
            reason="ITEM_LINE_DEACTIVATED",
            notes=request.reason.strip(),
            metadata={"item_line_id": line.id},
        ), current_user.id)
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc))

    return {
        "pallet_id": pallet.pallet_id,
        "item_line_id": line.id,
        "active": False,
        "operational_status": current["status"],
        "qc_summary": get_qc_summary_for_line(db, line),
    }


@router.get("/{pallet_id}/eligibility")
async def check_pallet_eligibility(
    pallet_id: int,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(get_current_active_user)
):
    """Check if a pallet is eligible for dispatch (48h hold + QC complete)."""
    pallet = get_pallet(db, pallet_id)
    if not pallet:
        raise HTTPException(status_code=404, detail="Pallet not found")
    
    return check_dispatch_eligibility(db, pallet)
