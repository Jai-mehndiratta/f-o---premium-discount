from pydantic import BaseModel, Field
from typing import Optional, List, Dict

class CompanyBase(BaseModel):
    symbol: str
    name: str
    exchange: Optional[str] = "NSE"
    is_active: Optional[bool] = True

class CompanyCreate(CompanyBase):
    pass

class CompanyOut(CompanyBase):
    id: int
    
    class Config:
        from_attributes = True

class LotSizeBase(BaseModel):
    symbol: str
    lot_size: int
    expiry_month: str

class LotSizeCreate(LotSizeBase):
    pass

class LotSizeOut(LotSizeBase):
    id: int
    
    class Config:
        from_attributes = True

# Client Bootstrap Payload
class CompanyMetadata(BaseModel):
    symbol: str
    name: str
    lot_size: int

# Market State formats (WebSocket payload validation)
class CompanyMarketData(BaseModel):
    symbol: str
    name: str
    lot_size: int
    cmp: float = 0.0
    current_percent: float = 0.0
    next_percent: float = 0.0
    far_percent: float = 0.0

class WSMessagePayload(BaseModel):
    type: str  # "snapshot" or "delta"
    timestamp: float
    data: Dict[str, dict]
