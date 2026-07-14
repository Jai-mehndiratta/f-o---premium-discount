from sqlalchemy import Column, Integer, String, Boolean, DateTime, ForeignKey, Index, Float
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.db.session import Base

class Company(Base):
    __tablename__ = "companies"
    
    id = Column(Integer, primary_key=True, index=True)
    symbol = Column(String(30), unique=True, nullable=False, index=True)
    name = Column(String(150), nullable=False)
    exchange = Column(String(10), default="NSE")
    is_active = Column(Boolean, default=True)
    spot_token = Column(String(30), nullable=True) # Token ID for live spot feeds
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    # One-to-many relationship with contract lot sizes
    lot_sizes = relationship("LotSize", back_populates="company", cascade="all, delete-orphan")

class LotSize(Base):
    __tablename__ = "lot_sizes"
    
    id = Column(Integer, primary_key=True, index=True)
    symbol = Column(String(30), ForeignKey("companies.symbol", ondelete="CASCADE"), nullable=False)
    lot_size = Column(Integer, nullable=False)
    expiry_month = Column(String(7), nullable=False) # E.g., '2026-07'
    token = Column(String(30), nullable=True) # Token ID for live futures contracts
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    
    company = relationship("Company", back_populates="lot_sizes")

class DailyPremium(Base):
    __tablename__ = "daily_premiums"
    
    id = Column(Integer, primary_key=True, index=True)
    date = Column(String(10), unique=True, nullable=False, index=True) # "YYYY-MM-DD"
    premium_percent = Column(Float, nullable=False)
    vix_value = Column(Float, nullable=True) # Yesterday's India VIX close
    created_at = Column(DateTime(timezone=True), server_default=func.now())

# Table-level performance indexes for symbols and expiry months
Index("idx_lot_sizes_symbol", LotSize.symbol)
Index("idx_lot_sizes_expiry", LotSize.expiry_month)

