from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_role
from app.crud.pallet import calculate_operational_status
from app.crud.location import reconcile_rack_occupancy
from app.models.location import Location
from app.models.pallet import OperationalPalletStatus, Pallet, PalletStatus
from app.models.user import User as UserModel, UserRole

router = APIRouter()


@router.get("/")
async def get_dashboard(
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_role(UserRole.SUPERVISOR, UserRole.ADMIN)),
):
    # Statuses are derived for this response only. A GET must not refresh,
    # persist, or commit operational status changes.
    now = datetime.now(timezone.utc)
    pallets = db.query(Pallet).order_by(Pallet.id).all()
    status_values = [status.value for status in OperationalPalletStatus]
    status_counts = {status: 0 for status in status_values}
    pallet_statuses = []
    status_exceptions = []
    ready_pallets = []
    for pallet in pallets:
        result = calculate_operational_status(db, pallet, now)
        status_counts[result["status"]] += 1
        summary = {
            "pallet_id": pallet.pallet_id,
            "status": result["status"],
            "exceptions": result["exceptions"],
        }
        pallet_statuses.append(summary)
        if result["exceptions"]:
            status_exceptions.append(summary)
        if result["status"] == OperationalPalletStatus.READY_TO_TRANSFER.value:
            ready_pallets.append({
                **summary,
                "load_number": pallet.load_number,
                "received_datetime": pallet.received_datetime,
            })

    total_pallets = len(pallets)
    categorized_pallets = sum(status_counts.values())
    occupied_racks = db.query(func.count(Location.id)).filter(Location.occupied.is_(True)).scalar() or 0
    total_racks = db.query(func.count(Location.id)).scalar() or 0
    rack_reconciliation = reconcile_rack_occupancy(db)
    pallets_in_racks = db.query(func.count(Pallet.id)).filter(
        Pallet.current_location_id.isnot(None),
        Pallet.status.notin_([PalletStatus.DISPATCHED, PalletStatus.CANCELLED]),
    ).scalar() or 0

    return {
        "metrics": {
            "total_pallets": total_pallets,
            "in_staging": sum(
                1 for pallet in pallets
                if pallet.status in (PalletStatus.RECEIVED, PalletStatus.SCANNED, PalletStatus.WRAPPED, PalletStatus.READY_FOR_PUTAWAY)
            ),
            "qc_hold": status_counts[OperationalPalletStatus.QC_HOLD.value],
            "partially_released": status_counts[OperationalPalletStatus.PARTIALLY_RELEASED.value],
            "fully_qc_released": status_counts[OperationalPalletStatus.FULLY_QC_RELEASED.value],
            "waiting_hold": status_counts[OperationalPalletStatus.WAITING_FOR_HOLD_TIME.value],
            "ready_transfer": status_counts[OperationalPalletStatus.READY_TO_TRANSFER.value],
            "transferred": status_counts[OperationalPalletStatus.TRANSFERRED_OUT.value],
            "occupied_racks": occupied_racks,
            "empty_racks": max(total_racks - occupied_racks, 0),
        },
        "status_counts": status_counts,
        "status_exceptions": status_exceptions,
        "reconciliation": {
            "total_pallets": total_pallets,
            "categorized_pallets": categorized_pallets,
            "uncategorized_pallets": total_pallets - categorized_pallets,
            "status_counts_reconcile": categorized_pallets == total_pallets,
            "pallets_with_current_location": pallets_in_racks,
            "rack_occupancy_reconciles": rack_reconciliation["reconciles"],
        },
        "rack_reconciliation": rack_reconciliation,
        "pallet_statuses": pallet_statuses,
        "ready_pallets": ready_pallets[:10],
    }
