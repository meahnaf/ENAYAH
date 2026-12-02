from sqlalchemy import Column, Integer, String, Boolean, DateTime, Enum, Index
from sqlalchemy.sql import func
from app.core.database import Base
import enum


class UserRole(str, enum.Enum):
    ADMIN = "ADMIN"
    WAREHOUSE = "WAREHOUSE"
    FORKLIFT = "FORKLIFT"
    QC = "QC"
    SUPERVISOR = "SUPERVISOR"


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        Index("ix_users_employee_id", "employee_id"),
        Index("ix_users_username", "username"),
    )

    id = Column(Integer, primary_key=True)
    employee_id = Column(String(50), unique=True, nullable=False)
    name = Column(String(200), nullable=False)
    username = Column(String(50), unique=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    role = Column(Enum(UserRole), nullable=False, default=UserRole.WAREHOUSE)
    active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
