from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime
from decimal import Decimal


class QCReleaseBase(BaseModel):
    control_number: str
    item_code: str
    release_code: Optional[str] = None
    released_quantity: Optional[float] = None
    notes: Optional[str] = None


class QCReleaseCreate(QCReleaseBase):
    import_source: Optional[str] = None


class QCRelease(QCReleaseBase):
    id: int
    imported_at: datetime
    imported_by: Optional[int] = None
    import_source: Optional[str] = None

    class Config:
        from_attributes = True


class QCImportResult(BaseModel):
    """Result of QC CSV/paste import operation."""
    total_processed: int
    new_records: int
    updated_records: int
    skipped_records: int
    allocated_records: int = 0
    pending_allocations: int = 0
    errors: list[str]


class QCAllocationReverse(BaseModel):
    quantity: Decimal = Field(gt=0)
    reason: str = Field(min_length=1, max_length=1000)
