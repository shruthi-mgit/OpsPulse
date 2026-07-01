from pydantic import BaseModel
from typing import Optional


class GenerateUPIRequest(BaseModel):
    amount: float
    merchant_id: str
    terminalId: str
    merchantTranId: str
    billNumber: str
    payment_id: Optional[str] = None