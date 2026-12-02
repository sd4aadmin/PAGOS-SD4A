"""Cálculo del avance ponderado (función pura).

Ejecutar desde apps/api:  venv/Scripts/python.exe -m unittest tests.test_progress_calc -v
"""
import os
import sys
import unittest
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.progress_calc import Node, compute, is_leaf, display_progress


def plantilla(modelo=0, geometria=0, despieces=0, conectores=0, memorias=0, cantidades=0):
    """Plantilla base: 25 / 50 (30-40-30) / 20 / 5. Los % van en las hojas."""
    return [
        Node("mod", None, Decimal("25"), modelo, True),
        Node("pla", None, Decimal("50"), 0, True),
        Node("geo", "pla", Decimal("30"), geometria, True),
        Node("des", "pla", Decimal("40"), despieces, True),
        Node("con", "pla", Decimal("30"), conectores, True),
        Node("mem", None, Decimal("20"), memorias, True),
        Node("can", None, Decimal("5"), cantidades, True),
    ]


class ComputeTest(unittest.TestCase):
    def test_plantilla_base_en_cero(self):
        r = compute(plantilla())
        self.assertEqual(r.total, Decimal("0"))
        self.assertTrue(r.weights_ok[None])
        self.assertTrue(r.weights_ok["pla"])

    def test_ejemplo_del_spec(self):
        r = compute(plantilla(modelo=100, geometria=100, despieces=50, conectores=0))
        self.assertEqual(r.percents["pla"], Decimal("50"))   # (30·100 + 40·50 + 30·0) / 100
        self.assertEqual(r.total, Decimal("50"))             # (25·100 + 50·50) / 100

    def test_fase_con_porcentaje_guardado_pero_con_hijos_se_ignora(self):
        nodes = [
            Node("p", None, Decimal("100"), 90, True),
            Node("a", "p", Decimal("50"), 0, True),
            Node("b", "p", Decimal("50"), 0, True),
        ]
        r = compute(nodes)
        self.assertEqual(r.percents["p"], Decimal("0"))
        self.assertEqual(r.total, Decimal("0"))

    def test_hijos_desactivados_la_fase_vuelve_a_ser_hoja_y_usa_su_porcentaje(self):
        nodes = [
            Node("p", None, Decimal("100"), 90, True),
            Node("a", "p", Decimal("50"), 0, False),
            Node("b", "p", Decimal("50"), 0, False),
        ]
        self.assertTrue(is_leaf("p", nodes))
        r = compute(nodes)
        self.assertEqual(r.percents["p"], Decimal("90"))
        self.assertEqual(r.total, Decimal("90"))

    def test_nivel_que_no_suma_100_normaliza_y_marca(self):
        nodes = [Node("a", None, Decimal("30"), 100, True), Node("b", None, Decimal("30"), 0, True)]
        r = compute(nodes)
        self.assertEqual(r.total, Decimal("50"))
        self.assertIs(r.weights_ok[None], False)
        ok = compute(plantilla())
        self.assertIs(ok.weights_ok[None], True)

    def test_inactivos_no_cuentan(self):
        nodes = plantilla(modelo=100)
        nodes[3] = Node("des", "pla", Decimal("40"), 0, False)   # se desactiva Despieces
        r = compute(nodes)
        self.assertIs(r.weights_ok["pla"], False)                # 30 + 30 ya no suma 100
        self.assertNotIn("des", r.percents)

    def test_sin_fases_activas_total_none(self):
        self.assertIsNone(compute([]).total)
        self.assertIsNone(compute([Node("a", None, Decimal("100"), 50, False)]).total)

    def test_is_leaf(self):
        n = plantilla()
        self.assertFalse(is_leaf("pla", n))
        self.assertTrue(is_leaf("geo", n))
        self.assertTrue(is_leaf("mod", n))


class DisplayProgressTest(unittest.TestCase):
    def test_display_progress(self):
        self.assertEqual(display_progress(Decimal("49.5"), "IN_PROGRESS"), 50)
        self.assertEqual(display_progress(Decimal("70"), "FINISHED"), 100)
        self.assertEqual(display_progress(Decimal("70"), "DELIVERED"), 100)
        self.assertEqual(display_progress(None, "IN_PROGRESS"), 50)
        self.assertEqual(display_progress(None, "PENDING_ADVANCE"), 0)

    def test_estados_antiguos_se_tratan_como_los_nuevos(self):
        self.assertEqual(display_progress(Decimal("70"), "PAID"), 100)
        self.assertEqual(display_progress(Decimal("70"), "PENDING_FINAL"), 100)
        self.assertEqual(display_progress(Decimal("70"), "IN_REVIEW"), 70)

    def test_redondeo_half_up(self):
        self.assertEqual(display_progress(Decimal("33.5"), "IN_PROGRESS"), 34)
        self.assertEqual(display_progress(Decimal("33.49"), "IN_PROGRESS"), 33)


if __name__ == "__main__":
    unittest.main()
