from sqlalchemy import Column, Integer, String, ForeignKey, DateTime, Numeric, Boolean, Text
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from app.core.database import Base


class PalletItemLine(Base):
    """Individual item line on a pallet. One pallet can have multiple lines."""
    __tablename__ = "pallet_item_lines"

    id = Column(Integer, primary_key=True)
    pallet_id = Column(Integer, ForeignKey("pallets.id"), nullable=False, index=True)
    
    # Item identification
    barcode = Column(String(100))
    item_code = Column(String(50), index=True)
    control_number = Column(String(50), index=True)  # Ctl2 / Control No
    batch_number = Column(String(50))
    
    # Quantity
    quantity = Column(Numeric(10, 2), nullable=False)
    active = Column(Boolean, nullable=False, default=True, server_default="true")
    deactivated_at = Column(DateTime(timezone=True))
    deactivated_by = Column(Integer, ForeignKey("users.id"))
    deactivation_reason = Column(Text)
    
    # Timestamps
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    # Relationships
    pallet = relationship("Pallet", backref="item_lines")
