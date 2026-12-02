"""
Cálculo del avance ponderado de un proyecto (función pura, sin base de datos).

- Un ítem **hoja** es el que no tiene hijos activos; solo las hojas usan su `percent` guardado.
- El % de una fase con subfases activas es Σ(peso × % de la subfase) / Σ pesos activos del nivel.
  Con pesos que suman 100 eso es exactamente Σ(peso × %) / 100; si no suman 100 se normaliza
  por la suma y el nivel queda marcado en `weights_ok`.
- El avance del proyecto sale del mismo cálculo sobre las fases (nivel superior).
"""
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from core.project_status import canonical_status, progress_for


@dataclass(frozen=True)
class Node:
    id: str
    parent_id: str | None
    weight: Decimal
    percent: int
    active: bool


@dataclass(frozen=True)
class ProgressResult:
    total: Decimal | None                      # None si no hay fases activas
    percents: dict[str, Decimal]               # % de cada ítem activo (derivado en las fases con hijos)
    weights_ok: dict[str | None, bool]         # por parent_id; None = nivel superior


def _children(nodes: list[Node]) -> dict[str | None, list[Node]]:
    by_parent: dict[str | None, list[Node]] = {}
    for n in nodes:
        if n.active:
            by_parent.setdefault(n.parent_id, []).append(n)
    return by_parent


def is_leaf(node_id: str, nodes: list[Node]) -> bool:
    """True si el ítem no tiene hijos activos."""
    return not any(n.active and n.parent_id == node_id for n in nodes)


def compute(nodes: list[Node]) -> ProgressResult:
    by_parent = _children(nodes)
    percents: dict[str, Decimal] = {}
    weights_ok: dict[str | None, bool] = {}

    def level(parent_id: str | None) -> Decimal | None:
        siblings = by_parent.get(parent_id, [])
        if not siblings:
            return None
        weight_sum = sum((s.weight for s in siblings), Decimal("0"))
        weights_ok[parent_id] = weight_sum == Decimal("100")
        acc = Decimal("0")
        for s in siblings:
            sub = level(s.id)
            pct = sub if sub is not None else Decimal(s.percent)
            percents[s.id] = pct
            acc += s.weight * pct
        # Si todos los pesos son 0 no hay nada que ponderar: el nivel vale 0.
        return acc / weight_sum if weight_sum else Decimal("0")

    return ProgressResult(total=level(None), percents=percents, weights_ok=weights_ok)


def display_progress(checklist_total: Decimal | None, status: str) -> int:
    """Avance que ve el cliente: Terminado/Entregado siempre 100; sin checklist, el fijo por estado."""
    state = canonical_status(status)
    if state in ("FINISHED", "DELIVERED"):
        return 100
    if checklist_total is None:
        return progress_for(state)
    return int(Decimal(checklist_total).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
