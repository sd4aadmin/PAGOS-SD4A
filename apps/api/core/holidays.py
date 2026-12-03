"""Festivos de Colombia (Ley 51 de 1983, "Ley Emiliani"), calculados para cualquier año."""
from datetime import date, timedelta

FIXED = ((1, 1, "Año Nuevo"), (5, 1, "Día del Trabajo"), (7, 20, "Independencia"), (8, 7, "Batalla de Boyacá"),
         (12, 8, "Inmaculada Concepción"), (12, 25, "Navidad"))
# Se trasladan al lunes siguiente
MOVABLE = ((1, 6, "Reyes Magos"), (3, 19, "San José"), (6, 29, "San Pedro y San Pablo"), (8, 15, "Asunción"),
           (10, 12, "Día de la Raza"), (11, 1, "Todos los Santos"), (11, 11, "Independencia de Cartagena"))
# Respecto al domingo de Pascua (los tres últimos ya incluyen el traslado al lunes)
EASTER_BASED = ((-3, "Jueves Santo"), (-2, "Viernes Santo"), (43, "Ascensión"), (64, "Corpus Christi"), (71, "Sagrado Corazón"))


def easter(year: int) -> date:
    """Domingo de Pascua (algoritmo gregoriano anónimo)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    ell = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * ell) // 451
    month, day = divmod(h + ell - 7 * m + 114, 31)
    return date(year, month, day + 1)


def _next_monday(d: date) -> date:
    return d + timedelta(days=(7 - d.weekday()) % 7)


def colombian_holidays(year: int) -> dict[date, str]:
    days = {date(year, m, d): name for m, d, name in FIXED}
    days.update({_next_monday(date(year, m, d)): name for m, d, name in MOVABLE})
    days.update({easter(year) + timedelta(days=n): name for n, name in EASTER_BASED})
    return days
