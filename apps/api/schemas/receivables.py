from dataclasses import asdict
from datetime import date
from decimal import Decimal

from pydantic import BaseModel


class DebtRowOut(BaseModel):
    project_id: str
    code: str
    name: str
    client_id: str
    client_name: str
    concept: str
    amount: Decimal
    since: date
    days: int
    level: str
    approx: bool


class ClientDebtOut(BaseModel):
    client_id: str
    name: str
    due: Decimal


class ReceivablesOut(BaseModel):
    today: date
    rows: list[DebtRowOut]
    clients: list[ClientDebtOut]
    due: Decimal
    advance_due: Decimal
    balance_due: Decimal
    not_due: Decimal

    @classmethod
    def from_result(cls, result, today: date) -> "ReceivablesOut":
        return cls(today=today, **asdict(result))
