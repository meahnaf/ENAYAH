from pydantic import BaseModel
from typing import Optional
from datetime import datetime


class PalletItemLineBase(BaseModel):
    barcode: Optional[str] = None
    item_code: Optional[str] = None
    control_number: Optional[str] = None
    batch_number: Optional[str] = None
    quantity: float


class PalletItemLineDeactivate(BaseModel):
    reason: str


class PalletItemLineCreate(PalletItemLineBase):
    pallet_id: int


class PalletItemLine(PalletItemLineBase):
    id: int
    pallet_id: int
    active: bool = True
    deactivated_at: Optional[datetime] = None
    deactivated_by: Optional[int] = None
    deactivation_reason: Optional[str] = None
    created_at: datetime
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True
