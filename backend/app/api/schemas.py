from pydantic import BaseModel


class CompanyMetadata(BaseModel):
    """Bootstrap payload for the /api/bootstrap endpoint."""
    symbol: str
    name: str
    lot_size: int
