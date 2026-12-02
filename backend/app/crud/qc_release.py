from sqlalchemy.orm import Session
from app.models.qc_release import QCRelease
from app.schemas.qc_release import QCReleaseCreate
from typing import List, Optional
import re
from decimal import Decimal, InvalidOperation
from sqlalchemy import func, text
from app.models.pallet_item_line import PalletItemLine
from app.models.pallet import Pallet
from app.models.qc_release import QCAllocation, QCReversal
from app.crud.pallet_item_line import get_qc_summary_for_line


def get_qc_release(db: Session, release_id: int) -> Optional[QCRelease]:
    return db.query(QCRelease).filter(QCRelease.id == release_id).first()


def get_qc_releases(db: Session, skip: int = 0, limit: int = 100) -> List[QCRelease]:
    return db.query(QCRelease).offset(skip).limit(limit).all()


def get_qc_release_by_keys(db: Session, control_number: str, item_code: str, release_code: Optional[str] = None) -> Optional[QCRelease]:
    """Find QC release by control number, item code, and optional release code."""
    query = db.query(QCRelease).filter(
        QCRelease.control_number == control_number,
        QCRelease.item_code == item_code
    )
    if release_code:
        query = query.filter(QCRelease.release_code == release_code)
    else:
        query = query.filter(QCRelease.release_code.is_(None))
    return query.first()


def create_qc_release(db: Session, release: QCReleaseCreate, user_id: Optional[int] = None) -> QCRelease:
    db_release = QCRelease(
        **release.model_dump(),
        imported_by=user_id,
    )
    db.add(db_release)
    db.flush()
    return db_release


def update_qc_release(db: Session, release_id: int, release_data: dict) -> Optional[QCRelease]:
    db_release = get_qc_release(db, release_id)
    if not db_release:
        return None
    
    for key, value in release_data.items():
        if hasattr(db_release, key):
            setattr(db_release, key, value)
    
    db.flush()
    return db_release


def delete_qc_release(db: Session, release_id: int) -> bool:
    db_release = get_qc_release(db, release_id)
    if not db_release:
        return False
    
    db.delete(db_release)
    db.flush()
    return True


def normalize_control_number(value: str) -> str:
    """Extract numeric digits from control number (e.g., '411841' from '4-11841')."""
    if not value:
        return ""
    # Extract all digits
    digits = re.findall(r'\d+', str(value))
    return ''.join(digits) if digits else ""


def normalize_header(header: str) -> str:
    """Normalize column header for flexible matching."""
    return str(header).lower().replace(' ', '').replace('_', '').replace('-', '').replace('#', '')


def find_header_index(headers: List[str], possible_names: List[str]) -> int:
    """Find index of a header from a list of possible names."""
    normalized_headers = [normalize_header(h) for h in headers]
    for name in possible_names:
        norm_name = normalize_header(name)
        if norm_name in normalized_headers:
            return normalized_headers.index(norm_name)
    return -1


def process_qc_import_rows(db: Session, rows: List[List[str]], user_id: Optional[int] = None, source: str = "import") -> dict:
    """
    Process QC import rows from CSV or Excel paste.
    Returns statistics about the import.
    """
    if not rows or len(rows) < 2:
        return {"total_processed": 0, "new_records": 0, "updated_records": 0, "skipped_records": 0, "errors": ["No data to process"]}
    
    # Parse headers
    headers = rows[0]
    
    # Find column indices
    control_idx = find_header_index(headers, ["controlnumber", "controlno", "ctlno", "control", "ctl", "ctl2", "ctl4", "cartnumber"])
    item_idx = find_header_index(headers, ["productcode", "itemcode", "item", "product"])
    release_code_idx = find_header_index(headers, ["releasecode", "release", "qcrelease", "status"])
    qty_idx = find_header_index(headers, ["sumofnoofcases", "noofcases", "releasedqty", "releasedquantity", "releaseqty", "qtyreleased", "qty", "quantity", "sumofqty", "cases"])
    
    if min(control_idx, item_idx, qty_idx) < 0:
        return {"total_processed": 0, "new_records": 0, "updated_records": 0, "skipped_records": 0, "errors": ["Control Number, Product Code and quantity columns are required"]}
    
    new_records = 0
    updated_records = 0
    skipped_records = 0
    errors = []
    changed_releases = []
    
    for i, row in enumerate(rows[1:], start=2):
        if len(row) <= max(control_idx, item_idx, release_code_idx, qty_idx):
            skipped_records += 1
            errors.append(f"Row {i}: Not enough columns")
            continue
        
        control_number = normalize_control_number(row[control_idx])
        if not control_number:
            skipped_records += 1
            errors.append(f"Row {i}: Missing control number")
            continue
        
        item_code = (row[item_idx] or "").strip()
        release_code = (row[release_code_idx] or "").strip() if release_code_idx >= 0 else ""
        if not item_code or item_code.startswith("#"):
            skipped_records += 1
            errors.append(f"Row {i}: Missing or invalid product code")
            continue
        
        # Parse quantity
        raw_qty = row[qty_idx] if qty_idx >= 0 else ""
        try:
            released_qty = Decimal(str(raw_qty).replace(',', '').strip())
            if not released_qty.is_finite() or released_qty <= 0:
                raise InvalidOperation
        except (InvalidOperation, ValueError):
            skipped_records += 1
            errors.append(f"Row {i}: Invalid quantity '{raw_qty}'")
            continue

        # Serialize same-key imports in PostgreSQL, including the first insert
        # when there is not yet a QCRelease row to lock.
        if db.bind.dialect.name == "postgresql":
            lock_key = f"{control_number}|{item_code}|{release_code or ''}"
            db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": lock_key})
        
        # Check for existing record
        existing = db.query(QCRelease).filter(
            QCRelease.control_number == control_number,
            QCRelease.item_code == item_code,
            QCRelease.release_code == (release_code or None),
        ).with_for_update().first()
        
        if existing:
            # Update existing
            if existing.released_quantity is not None and released_qty < existing.released_quantity:
                allocated = db.query(func.coalesce(func.sum(QCAllocation.quantity), 0)).filter(QCAllocation.qc_release_id == existing.id).scalar() or 0
                reversed_qty = db.query(func.coalesce(func.sum(QCReversal.quantity), 0)).join(QCAllocation, QCReversal.allocation_id == QCAllocation.id).filter(QCAllocation.qc_release_id == existing.id).scalar() or 0
                if released_qty < allocated - reversed_qty:
                    raise ValueError(f"Row {i}: QC quantity cannot be reduced below effective allocations")
            changed_releases.append(existing)
            existing.released_quantity = released_qty
            existing.imported_by = user_id
            existing.import_source = source
            updated_records += 1
        else:
            # Create new
            release = create_qc_release(db, QCReleaseCreate(
                control_number=control_number,
                item_code=item_code,
                release_code=release_code or None,
                released_quantity=released_qty,
                import_source=source,
            ), user_id)
            changed_releases.append(release)
            new_records += 1

    # Allocate only the newly available balance from the release row to matching
    # pallet lines. Capacity is line-specific; FIFO is used only for import
    # distribution, never for pallet correction APIs.
    allocated_count = 0
    pending_count = 0
    for release in changed_releases:
        total_allocated = db.query(func.coalesce(func.sum(QCAllocation.quantity), 0)).filter(QCAllocation.qc_release_id == release.id).scalar() or 0
        total_reversed = db.query(func.coalesce(func.sum(QCReversal.quantity), 0)).join(QCAllocation, QCReversal.allocation_id == QCAllocation.id).filter(QCAllocation.qc_release_id == release.id).scalar() or 0
        available = Decimal(str(release.released_quantity or 0)) - Decimal(str(total_allocated)) + Decimal(str(total_reversed))
        if available <= 0:
            continue
        lines = db.query(PalletItemLine).join(Pallet, Pallet.id == PalletItemLine.pallet_id).filter(
            PalletItemLine.control_number == release.control_number,
            PalletItemLine.item_code == release.item_code,
            PalletItemLine.active.is_(True),
        ).order_by(Pallet.received_datetime, Pallet.id, PalletItemLine.id).with_for_update().all()
        for line in lines:
            summary = get_qc_summary_for_line(db, line)
            capacity = Decimal(str(line.quantity or 0)) - Decimal(str(summary["released_qty"]))
            if capacity <= 0:
                continue
            amount = min(available, capacity)
            db.add(QCAllocation(qc_release_id=release.id, pallet_item_line_id=line.id, quantity=amount, created_by=user_id))
            db.flush()
            available -= amount
            allocated_count += 1
            if available <= 0:
                break
        if available > 0:
            pending_count += 1
    db.commit()
    
    return {
        "total_processed": len(rows) - 1,
        "new_records": new_records,
        "updated_records": updated_records,
        "skipped_records": skipped_records,
        "allocated_records": allocated_count,
        "pending_allocations": pending_count,
        "errors": errors,
    }
