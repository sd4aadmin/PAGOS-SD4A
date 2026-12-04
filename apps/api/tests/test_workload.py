import os
import sys
import unittest
from datetime import date
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.workload import WorkProject, business_days, week_start, level, compute_workload

D = Decimal
HOY = date(2026, 12, 2)  # miércoles
CAP = {"ing": D("40")}
S1, S2, S3 = date(2026, 11, 30), date(2026, 12, 7), date(2026, 12, 14)


def _p(pid="p1", **kw):
    base = dict(project_id=pid, code="SD4A-2026-" + pid, name="Proyecto " + pid, status="IN_PROGRESS",
                start=date(2026, 12, 7), end=date(2026, 12, 11), progress=50, pending={"ing": 6})
    base.update(kw)
    return WorkProject(**base)


def _calc(projects, today=HOY, overrides=None, cap=CAP):
    return compute_workload(projects, cap, today, overrides or {})


def _eng(res, uid="ing"):
    return next(e for e in res.engineers if e.user_id == uid)


def _week(res, start, uid="ing"):
    return next(w for w in _eng(res, uid).weeks if w.week_start == start)


def _dias(week, pid):
    fila = next(p for p in week.projects if p.project_id == pid)
    return {c.day: c.hours for c in fila.days}


class FechasTest(unittest.TestCase):
    def test_dias_habiles_y_semana(self):
        self.assertEqual(len(business_days(date(2026, 12, 2), date(2026, 12, 14))), 9)
        self.assertEqual(business_days(date(2026, 12, 5), date(2026, 12, 6)), [])
        self.assertEqual(week_start(date(2026, 12, 6)), S1)

    def test_umbrales_del_semaforo(self):
        c = D("40")
        self.assertEqual([level(D(x), c) for x in ("31", "32", "40", "40.5")], ["green", "amber", "amber", "red"])
        self.assertEqual(level(D("1"), D("0")), "red")


class AutomaticoTest(unittest.TestCase):
    def test_un_proyecto_recibe_8_horas_por_dia_habil_entre_inicio_y_entrega(self):
        res = _calc([_p()])
        self.assertEqual(_week(res, S2).hours, D("40"))
        self.assertEqual(_week(res, S1).hours, D("0"))
        self.assertEqual(_week(res, S3).hours, D("0"))
        self.assertEqual(list(_dias(_week(res, S2), "p1").values()), [D("8")] * 5)

    def test_dos_proyectos_en_las_mismas_fechas_se_reparten_las_8_horas(self):
        w = _week(_calc([_p("a"), _p("b")]), S2)
        self.assertEqual(w.hours, D("40"))
        self.assertEqual(set(_dias(w, "a").values()), {D("4")})
        self.assertFalse(any(d.over for d in w.days))

    def test_tres_proyectos_no_generan_exceso_por_redondeo(self):
        w = _week(_calc([_p("a"), _p("b"), _p("c")]), S2)
        self.assertEqual(w.hours, D("40"))
        self.assertEqual(w.level, "amber")
        self.assertFalse(any(d.over for d in w.days))

    def test_la_capacidad_de_cada_persona_manda(self):
        w = _week(_calc([_p()], cap={"ing": D("24")}), S2)
        self.assertEqual(w.hours, D("24"))
        self.assertEqual(set(_dias(w, "p1").values()), {D("4.8")})

    def test_la_semana_actual_cuenta_desde_el_lunes_si_la_etapa_ya_empezo(self):
        res = _calc([_p(start=date(2026, 11, 30), end=date(2026, 12, 4))])
        self.assertEqual(_week(res, S1).hours, D("40"))

    def test_sin_fecha_de_inicio_cuenta_desde_hoy(self):
        res = _calc([_p(start=None, end=date(2026, 12, 4))])
        self.assertEqual(_week(res, S1).hours, D("24"))  # miércoles a viernes

    def test_sin_entrega_o_sin_pendientes_no_ocupa_horas(self):
        for proyecto in (_p(end=None), _p(pending={})):
            self.assertEqual(sum(w.hours for w in _eng(_calc([proyecto])).weeks), D("0"))

    def test_un_proyecto_vencido_con_pendientes_ocupa_lo_que_queda_de_la_semana(self):
        res = _calc([_p(start=date(2026, 11, 2), end=date(2026, 11, 20), pending={"ing": 3})])
        self.assertEqual(_week(res, S1).hours, D("24"))
        self.assertEqual(_week(res, S2).hours, D("0"))
        self.assertEqual(_eng(res).overdue_items, 3)
        self.assertEqual(res.alerts.overdue_count, 3)


class ManualTest(unittest.TestCase):
    def test_las_horas_manuales_mandan_y_el_resto_del_dia_se_reparte(self):
        res = _calc([_p("a"), _p("b")], overrides={("ing", "a", S2): D("6")})
        w = _week(res, S2)
        self.assertEqual(_dias(w, "a")[S2], D("6"))
        self.assertEqual(_dias(w, "b")[S2], D("2"))
        self.assertEqual(w.hours, D("40"))
        celda = next(c for p in w.projects if p.project_id == "a" for c in p.days if c.day == S2)
        self.assertTrue(celda.manual)

    def test_pasarse_de_la_capacidad_del_dia_se_marca(self):
        w = _week(_calc([_p("a"), _p("b")], overrides={("ing", "a", S2): D("10")}), S2)
        self.assertEqual(_dias(w, "b")[S2], D("0"))
        self.assertTrue(w.days[0].over)
        self.assertEqual(w.hours, D("42"))
        self.assertEqual(w.level, "red")

    def test_cero_manual_libera_el_dia_para_los_demas(self):
        res = _calc([_p("a"), _p("b")], overrides={("ing", "a", S2): D("0")})
        self.assertEqual(_dias(_week(res, S2), "b")[S2], D("8"))

    def test_se_puede_programar_a_mano_fuera_de_las_fechas_del_proyecto(self):
        res = _calc([_p()], overrides={("ing", "p1", S3): D("5")})
        self.assertEqual(_week(res, S3).hours, D("5"))


class AlertasTest(unittest.TestCase):
    def test_los_vencidos_se_listan_del_mas_atrasado_al_menos(self):
        res = _calc([
            _p("a", start=date(2026, 11, 2), end=date(2026, 11, 30), pending={"ing": 2}),
            _p("b", start=date(2026, 11, 2), end=date(2026, 11, 20), pending={None: 1}),
            _p("alDia"),
            _p("anticipo", status="PENDING_ADVANCE", end=date(2026, 11, 20)),
        ])
        self.assertEqual(
            [(o.project_name, o.owners, o.days_late, o.pending_count) for o in res.alerts.overdue_projects],
            [("Proyecto b", (), 12, 1), ("Proyecto a", ("ing",), 2, 2)])
        self.assertEqual(res.alerts.overdue_count, 3)

    def test_las_alertas_traen_el_nombre_del_proyecto(self):
        res = _calc([_p(end=None, pending={None: 2})])
        self.assertEqual(res.alerts.unassigned_projects[0].project_name, _p().name)
        atrasado = _p(start=date(2026, 11, 1), end=date(2026, 12, 31), progress=0)
        self.assertEqual(_calc([atrasado]).alerts.behind_schedule[0].project_name, atrasado.name)

    def test_faltantes_solo_en_curso(self):
        res = _calc([_p(end=None, pending={None: 2})])
        self.assertEqual([(a.project_code, a.missing) for a in res.alerts.unassigned_projects],
                         [("SD4A-2026-p1", ("responsable", "fecha"))])
        res = _calc([_p(end=None, pending={None: 2}, status="PENDING_ADVANCE")])
        self.assertEqual(res.alerts.unassigned_projects, [])

    def test_avance_atrasado_usa_el_umbral_de_15_puntos(self):
        fechas = dict(start=date(2026, 11, 1), end=date(2026, 12, 31))
        self.assertEqual(len(_calc([_p(progress=30, **fechas)]).alerts.behind_schedule), 1)
        self.assertEqual(_calc([_p(progress=40, **fechas)]).alerts.behind_schedule, [])
        malo = dict(start=date(2026, 12, 31), end=date(2026, 11, 1), progress=0)
        self.assertEqual(_calc([_p(**malo)]).alerts.behind_schedule, [])

    def test_muestra_seis_semanas_desde_la_actual(self):
        eng = _eng(_calc([]))
        self.assertEqual(len(eng.weeks), 6)
        self.assertEqual(eng.weeks[0].week_start, S1)
        self.assertEqual(len(eng.weeks[0].days), 5)


if __name__ == "__main__":
    unittest.main()
