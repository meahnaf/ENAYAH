from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime
import enum
from app.models.pallet import LoadType, PalletStatus
from app.schemas.location import Location as LocationSchema
from app.schemas.product import Product as ProductSchema
from app.schemas.pallet_item_line import PalletItemLineCreate
from app.schemas.pallet_item_line import PalletItemLine as PalletItemLineSchema


class PalletBase(BaseModel):
    pallet_id: str
    load_number: Optional[str] = None
    product_id: Optional[int] = None  # Deprecated: use item_lines instead
    batch_number: Optional[str] = None  # Deprecated: use item_lines instead
    quantity: Optional[int] = None  # Deprecated: use item_lines instead
    load_type: LoadType = LoadType.STORAGE
    production_datetime: Optional[datetime] = None


class PalletItemLineInput(BaseModel):
    """Input for creating item lines when receiving a pallet."""
    barcode: Optional[str] = None
    item_code: Optional[str] = None
    control_number: Optional[str] = None
    batch_number: Optional[str] = None
    quantity: float


class PalletCreate(PalletBase):
    item_lines: Optional[List[PalletItemLineInput]] = None  # New multi-item support


class PalletUpdate(BaseModel):
    status: Optional[PalletStatus] = None
    hold_reason: Optional[str] = None
    hold_reason_details: Optional[str] = None
    current_location_id: Optional[int] = None


class Pallet(PalletBase):
    id: int
    received_datetime: Optional[datetime] = None
    wrapped_datetime: Optional[datetime] = None
    ready_for_putaway_datetime: Optional[datetime] = None
    putaway_datetime: Optional[datetime] = None
    expected_release_datetime: Optional[datetime] = None
    actual_release_datetime: Optional[datetime] = None
    dispatched_datetime: Optional[datetime] = None
    status: PalletStatus
    operational_status: Optional[str] = None
    operational_status_exceptions: Optional[List[str]] = None
    hold_reason: Optional[str] = None
    hold_reason_details: Optional[str] = None
    current_location_id: Optional[int] = None
    created_by: Optional[int] = None
    released_by: Optional[int] = None
    dispatched_by: Optional[int] = None
    assigned_location_id: Optional[int] = None
    assigned_location: Optional[LocationSchema] = None
    current_location: Optional[LocationSchema] = None
    product: Optional[ProductSchema] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
    item_lines: Optional[List[PalletItemLineSchema]] = None

    class Config:
        from_attributes = True


class PalletScan(BaseModel):
    pallet_id: str


class PalletWrap(BaseModel):
    pallet_id: str


class PalletPutaway(BaseModel):
    pallet_id: str
    scanned_location_qr: str
    reason: Optional[str] = "Put-away"


class PalletMove(BaseModel):
    pallet_id: str
    destination_location_code: str
    reason: str


class PalletRackRemoval(BaseModel):
    pallet_id: str
    reason: str


class PalletQCDecision(PalletScan):
    reason: Optional[str] = None


class OverdueHoldReason(str, enum.Enum):
    AWAITING_QC = "Awaiting QC"
    DOCUMENTATION_ISSUE = "Documentation Issue"
    QUALITY_INVESTIGATION = "Quality Investigation"
    PRODUCTION_ISSUE = "Production Issue"
    CUSTOMER_REQUIREMENT = "Customer Requirement"
    SYSTEM_ISSUE = "System Issue"
    OTHER = "Other"


class PalletRelease(BaseModel):
    pallet_id: str
    hold_reason: Optional[OverdueHoldReason] = None
    hold_reason_details: Optional[str] = None


class PalletDispatch(BaseModel):
    pallet_id: str
