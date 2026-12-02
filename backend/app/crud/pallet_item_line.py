from sqlalchemy.orm import Session
from app.models.pallet_item_line import PalletItemLine
from app.schemas.pallet_item_line import PalletItemLineCreate
from typing import List, Optional
from datetime import datetime, timezone


def get_item_line(db: Session, line_id: int) -> Optional[PalletItemLine]:
    return db.query(PalletItemLine).filter(PalletItemLine.id == line_id).first()


def get_item_lines_by_pallet(db: Session, pallet_id: int, active_only: bool = False) -> List[PalletItemLine]:
    query = db.query(PalletItemLine).filter(PalletItemLine.pallet_id == pallet_id)
    if active_only:
        query = query.filter(PalletItemLine.active.is_(True))
    return query.order_by(PalletItemLine.id).all()


def create_item_line(db: Session, line: PalletItemLineCreate) -> PalletItemLine:
    db_line = PalletItemLine(**line.model_dump())
    db.add(db_line)
    db.flush()
    return db_line


def create_item_lines_for_pallet(db: Session, pallet_id: int, lines_data: List[dict]) -> List[PalletItemLine]:
    """Create multiple item lines for a pallet in a single transaction."""
    item_lines = []
    for line_data in lines_data:
        db_line = PalletItemLine(
            pallet_id=pallet_id,
            barcode=line_data.get("barcode"),
            item_code=line_data.get("item_code"),
            control_number=line_data.get("control_number"),
            batch_number=line_data.get("batch_number"),
            quantity=line_data.get("quantity", 0),
        )
        db.add(db_line)
        item_lines.append(db_line)
    db.flush()
    return item_lines


def update_item_line(db: Session, line_id: int, line_data: dict) -> Optional[PalletItemLine]:
    db_line = get_item_line(db, line_id)
    if not db_line:
        return None
    
    for key, value in line_data.items():
        if hasattr(db_line, key):
            setattr(db_line, key, value)
    
    db.flush()
    return db_line


def delete_item_line(db: Session, line_id: int) -> bool:
    db_line = get_item_line(db, line_id)
    if not db_line:
        return False
    deactivate_item_line(db, line_id, "Line deactivated")
    return True


def deactivate_item_line(db: Session, line_id: int, reason: str, user_id: Optional[int] = None) -> Optional[PalletItemLine]:
    """Deactivate a line without deleting its allocation or reversal history."""
    from sqlalchemy import func
    from app.models.qc_release import QCAllocation, QCReversal

    line = db.query(PalletItemLine).filter(PalletItemLine.id == line_id).with_for_update().one_or_none()
    if line is None:
        return None
    if not line.active:
        raise ValueError("Item line is already inactive")

    allocations = db.query(QCAllocation).filter(
        QCAllocation.pallet_item_line_id == line.id
    ).order_by(QCAllocation.id).with_for_update().all()
    for allocation in allocations:
        reversed_qty = db.query(func.coalesce(func.sum(QCReversal.quantity), 0)).filter(
            QCReversal.allocation_id == allocation.id
        ).scalar() or 0
        remaining = allocation.quantity - reversed_qty
        if remaining > 0:
            reverse_qc_allocation(db, allocation.id, remaining, reason, user_id)

    line.active = False
    line.deactivated_at = datetime.now(timezone.utc)
    line.deactivated_by = user_id
    line.deactivation_reason = reason
    db.flush()
    return line


def get_qc_summary_for_line(db: Session, item_line: PalletItemLine) -> dict:
    """Calculate QC status from allocation events less their reversals."""
    from sqlalchemy import func
    from app.models.qc_release import QCAllocation, QCReversal

    control_number = item_line.control_number or ""
    item_code = item_line.item_code or ""

    allocated = db.query(func.coalesce(func.sum(QCAllocation.quantity), 0)).filter(
        QCAllocation.pallet_item_line_id == item_line.id
    ).scalar() or 0
    reversed_qty = db.query(func.coalesce(func.sum(QCReversal.quantity), 0)).join(
        QCAllocation, QCReversal.allocation_id == QCAllocation.id
    ).filter(QCAllocation.pallet_item_line_id == item_line.id).scalar() or 0
    released_qty = max(allocated - reversed_qty, 0)
    required_qty = item_line.quantity or 0
    complete = released_qty >= required_qty and required_qty > 0
    partial = 0 < released_qty < required_qty
    
    return {
        "control_number": control_number,
        "item_code": item_code,
        "has_qty": released_qty > 0,
        "released_qty": float(released_qty),
        "required_qty": required_qty,
        "complete": complete,
        "partial": partial,
        "release": released_qty > 0,
        "matches_count": db.query(QCAllocation.id).filter(QCAllocation.pallet_item_line_id == item_line.id).count(),
    }


def reverse_qc_allocation(db: Session, allocation_id: int, quantity, reason: str, user_id: Optional[int] = None):
    """Append a partial/full reversal without changing the original allocation."""
    from decimal import Decimal
    from sqlalchemy import func
    from app.models.qc_release import QCAllocation, QCReversal

    allocation = db.query(QCAllocation).filter(QCAllocation.id == allocation_id).with_for_update().one_or_none()
    if allocation is None:
        raise ValueError("QC allocation not found")
    amount = Decimal(str(quantity))
    if amount <= 0:
        raise ValueError("Reversal quantity must be positive")
    reversed_qty = db.query(func.coalesce(func.sum(QCReversal.quantity), 0)).filter(
        QCReversal.allocation_id == allocation_id
    ).scalar() or 0
    if reversed_qty + amount > allocation.quantity:
        raise ValueError("Cumulative reversals cannot exceed the original allocation")
    event = QCReversal(allocation_id=allocation_id, quantity=amount, reason=reason, created_by=user_id)
    db.add(event)
    db.flush()
    return event
