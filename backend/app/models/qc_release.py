from sqlalchemy import Column, Integer, String, ForeignKey, DateTime, Numeric, Text, UniqueConstraint, CheckConstraint
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from app.core.database import Base


class QCRelease(Base):
    """QC release records matching control number + product code with released quantity."""
    __tablename__ = "qc_releases"
    __table_args__ = (
        UniqueConstraint("control_number", "item_code", "release_code", name="uq_qc_release"),
    )

    id = Column(Integer, primary_key=True)
    
    # Matching keys
    control_number = Column(String(50), nullable=False, index=True)
    item_code = Column(String(50), nullable=False, index=True)
    release_code = Column(String(50), index=True)  # Optional release code from QC system
    
    # Quantities
    released_quantity = Column(Numeric(10, 2))  # QC-released quantity
    
    # Audit
    imported_at = Column(DateTime(timezone=True), server_default=func.now())
    imported_by = Column(Integer, ForeignKey("users.id"))
    import_source = Column(String(50))  # 'csv', 'paste', etc.
    notes = Column(Text)
    
    # Relationships
    importer = relationship("User", backref="qc_imports")


class QCAllocation(Base):
    """Immutable assignment of released QC quantity to one pallet item line."""
    __tablename__ = "qc_allocations"
    __table_args__ = (CheckConstraint("quantity > 0", name="ck_qc_allocation_positive"),)

    id = Column(Integer, primary_key=True)
    qc_release_id = Column(Integer, ForeignKey("qc_releases.id", ondelete="RESTRICT"), nullable=False, index=True)
    pallet_item_line_id = Column(Integer, ForeignKey("pallet_item_lines.id", ondelete="RESTRICT"), nullable=False, index=True)
    quantity = Column(Numeric(10, 2), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    created_by = Column(Integer, ForeignKey("users.id"))


class QCReversal(Base):
    """Immutable reversal event against an original QC allocation."""
    __tablename__ = "qc_reversals"
    __table_args__ = (CheckConstraint("quantity > 0", name="ck_qc_reversal_positive"),)

    id = Column(Integer, primary_key=True)
    allocation_id = Column(Integer, ForeignKey("qc_allocations.id", ondelete="RESTRICT"), nullable=False, index=True)
    quantity = Column(Numeric(10, 2), nullable=False)
    reason = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    created_by = Column(Integer, ForeignKey("users.id"))
