import os
import sys
import unittest
from datetime import date, datetime
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.receivables import DebtProject, compute_receivables, age_level
from models.project import Project

D = Decimal
HOY = date(2026, 12, 3)


def _p(pid="p1", **kw):
    base = dict(project_id=pid, code="SD4A-2026-" + pid, name="Proyecto " + pid, client_id="c1", client_name="Cliente Uno",
                status="PENDING_ADVANCE", total=D("1000000"), advance_percent=40, paid=D("0"),
                created=date(2026, 11, 20), finished=None, finished_approx=False)
    base.update(kw)
    return DebtProject(**base)


class ReglasTest(unittest.TestCase):
    def test_anticipo_sin_pagar_es_exigible_desde_la_creacion_y_el_resto_no(self):
        r = compute_receivables([_p()], HOY)
        self.assertEqual([(x.concept, x.amount, x.days) for x in r.rows], [("Anticipo", D("400000"), 13)])
        self.assertEqual((r.advance_due, r.balance_due, r.due, r.not_due), (D("400000"), D("0"), D("400000"), D("600000")))

    def test_un_anticipo_pagado_a_medias_solo_debe_la_diferencia(self):
        r = compute_receivables([_p(status="IN_PROGRESS", paid=D("150000"))], HOY)
        self.assertEqual((r.rows[0].amount, r.not_due), (D("250000"), D("600000")))

    def test_en_curso_con_anticipo_cubierto_no_debe_nada_todavia(self):
        r = compute_receivables([_p(status="IN_PROGRESS", paid=D("400000"))], HOY)
        self.assertEqual((r.rows, r.due, r.not_due), ([], D("0"), D("600000")))

    def test_terminado_debe_todo_el_saldo_desde_que_termino(self):
        r = compute_receivables([_p(status="FINISHED", paid=D("0"), finished=date(2026, 10, 20))], HOY)
        fila = r.rows[0]
        self.assertEqual((fila.concept, fila.amount, fila.days, fila.level), ("Saldo", D("1000000"), 44, "red"))
        self.assertEqual((r.balance_due, r.not_due), (D("1000000"), D("0")))

    def test_entregado_o_pagado_no_aparece(self):
        r = compute_receivables([_p(status="DELIVERED", paid=D("1000000")), _p("p2", status="IN_PROGRESS", paid=D("1200000"))], HOY)
        self.assertEqual((r.rows, r.due, r.not_due), ([], D("0"), D("0")))

    def test_los_estados_antiguos_se_entienden(self):
        r = compute_receivables([_p(status="PENDING_FINAL", paid=D("400000"), finished=HOY)], HOY)
        self.assertEqual((r.rows[0].concept, r.rows[0].amount), ("Saldo", D("600000")))

    def test_colores_por_antiguedad(self):
        self.assertEqual([age_level(n) for n in (0, 15, 16, 30, 31)], ["normal", "normal", "amber", "amber", "red"])

    def test_orden_por_antiguedad_y_total_por_cliente(self):
        r = compute_receivables([
            _p("a", created=date(2026, 12, 1)), _p("b", created=date(2026, 10, 1)),
            _p("c", client_id="c2", client_name="Cliente Dos", status="FINISHED", finished=date(2026, 11, 1)),
        ], HOY)
        self.assertEqual([x.project_id for x in r.rows], ["b", "c", "a"])
        self.assertEqual([(c.name, c.due) for c in r.clients], [("Cliente Dos", D("1000000")), ("Cliente Uno", D("800000"))])


class FechaDeTerminadoTest(unittest.TestCase):
    def test_se_guarda_al_terminar_se_conserva_al_entregar_y_se_borra_al_reabrir(self):
        p = Project(status="IN_PROGRESS")
        self.assertIsNone(p.finished_at)
        p.status = "FINISHED"
        marca = p.finished_at
        self.assertIsInstance(marca, datetime)
        p.status = "DELIVERED"
        p.status = "FINISHED"
        self.assertEqual(p.finished_at, marca)
        p.status = "IN_PROGRESS"
        self.assertIsNone(p.finished_at)


if __name__ == "__main__":
    unittest.main()
