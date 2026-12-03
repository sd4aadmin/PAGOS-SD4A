"""
Cartera: quién debe, cuánto y desde cuándo (función pura, sin base de datos).

- Proyecto sin terminar: es exigible el anticipo que falte por cubrir, desde que se creó. El resto del valor
  queda como "aún no exigible".
- Proyecto Terminado sin pagar por completo: es exigible todo el saldo, desde que quedó Terminado.
- Entregado o pagado por completo: no debe nada.
"""
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from core.project_status import canonical_status

ZERO = Decimal("0")
AMBER_AFTER = 15      # días
RED_AFTER = 30


@dataclass(frozen=True)
class DebtProject:
    project_id: str
    code: str
    name: str
    client_id: str
    client_name: str
    status: str
    total: Decimal
    advance_percent: int
    paid: Decimal                    # pagos confirmados
    created: date
    finished: date | None            # día en que quedó Terminado
    finished_approx: bool            # no se guardó: se estimó


@dataclass(frozen=True)
class DebtRow:
    project_id: str
    code: str
    name: str
    client_id: str
    client_name: str
    concept: str                     # "Anticipo" | "Saldo"
    amount: Decimal
    since: date
    days: int
    level: str                       # "normal" | "amber" | "red"
    approx: bool


@dataclass(frozen=True)
class ClientDebt:
    client_id: str
    name: str
    due: Decimal


@dataclass(frozen=True)
class Receivables:
    rows: list = field(default_factory=list)
    clients: list = field(default_factory=list)
    due: Decimal = ZERO
    advance_due: Decimal = ZERO
    balance_due: Decimal = ZERO
    not_due: Decimal = ZERO


def age_level(days: int) -> str:
    if days > RED_AFTER:
        return "red"
    return "amber" if days > AMBER_AFTER else "normal"


def compute_receivables(projects: list, today: date) -> Receivables:
    rows, advance_due, balance_due, not_due = [], ZERO, ZERO, ZERO
    for p in projects:
        status = canonical_status(p.status)
        pending = max(ZERO, Decimal(p.total) - Decimal(p.paid))
        if status == "DELIVERED" or pending == 0:
            continue
        if status == "FINISHED":
            concept, amount, since, approx = "Saldo", pending, p.finished or p.created, p.finished_approx
            balance_due += amount
        else:
            advance = (Decimal(p.total) * p.advance_percent / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            amount = min(pending, max(ZERO, advance - Decimal(p.paid)))
            not_due += pending - amount
            if amount == 0:
                continue
            concept, since, approx = "Anticipo", p.created, False
            advance_due += amount
        days = max(0, (today - since).days)
        rows.append(DebtRow(p.project_id, p.code, p.name, p.client_id, p.client_name, concept, amount, since,
                            days, age_level(days), approx))

    rows.sort(key=lambda r: (-r.days, r.code))
    by_client: dict[str, list] = {}
    for r in rows:
        entry = by_client.setdefault(r.client_id, [r.client_name, ZERO])
        entry[1] += r.amount
    clients = sorted((ClientDebt(cid, name, due) for cid, (name, due) in by_client.items()), key=lambda c: (-c.due, c.name))
    return Receivables(rows, clients, advance_due + balance_due, advance_due, balance_due, not_due)
