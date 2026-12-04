import os
import sys
import unittest
from datetime import date
from decimal import Decimal
from io import BytesIO

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from openpyxl import load_workbook

from core.workload import WorkProject, compute_workload
from core.workload_export import ExportProject, build_workbook

D = Decimal
HOY = date(2026, 12, 2)  # miércoles; semana del 30 de noviembre


def _libro(projects, overrides=None):
    """`projects`: [(ExportProject)]. Arma la carga igual que el endpoint y devuelve el libro leído."""
    work = [WorkProject(p.project_id, p.code, p.name, p.status, p.start, p.end, p.progress,
                        {p.engineer_id: 1 if p.stages is None else len(p.stages)} if p.stages != [] else {})
            for p in projects]
    result = compute_workload(work, {"ing": D("40")}, HOY, overrides or {})
    return load_workbook(BytesIO(build_workbook(HOY, projects, result, {"ing": "Laura Gómez"})))


def _p(pid="p1", **kw):
    base = dict(project_id=pid, code="SD4A-" + pid, name="Proyecto " + pid, client="Constructora", engineer_id="ing",
                status="IN_PROGRESS", start=date(2026, 11, 30), end=date(2026, 12, 11), progress=25,
                stages=["Memorias", "Cantidades"])
    base.update(kw)
    return ExportProject(**base)


def _filas(hoja):
    return [list(r) for r in hoja.iter_rows(min_row=2, values_only=True)]


class ExcelTest(unittest.TestCase):
    def test_trae_las_cuatro_hojas_y_ningun_valor_de_dinero(self):
        libro = _libro([_p()])
        self.assertEqual(libro.sheetnames, ["Proyectos", "Carga semanal", "Horas por proyecto", "Pendientes"])
        titulos = " ".join(str(c.value) for h in libro for c in h[1]).lower()
        for palabra in ("valor", "pago", "saldo"):
            self.assertNotIn(palabra, titulos)

    def test_proyectos_trae_fechas_avance_y_alerta(self):
        fila = _filas(_libro([_p(start=date(2026, 11, 2), end=date(2026, 11, 20))])["Proyectos"])[0]
        self.assertEqual(fila[:5], ["Proyecto p1", "SD4A-p1", "Constructora", "Laura Gómez", "En curso"])
        self.assertEqual((fila[5].date(), fila[6].date()), (date(2026, 11, 2), date(2026, 11, 20)))
        self.assertEqual((fila[7], fila[8], fila[9]), (0.25, 1.0, 2))
        self.assertEqual(fila[10], "Entrega vencida (12 días); Avance atrasado")

    def test_sin_ingeniero_sin_fecha_y_sin_checklist(self):
        fila = _filas(_libro([_p(engineer_id=None, end=None, stages=None, status="IN_PROGRESS")])["Proyectos"])[0]
        self.assertEqual(fila[3], "Sin asignar")
        self.assertIsNone(fila[9])
        self.assertEqual(fila[10], "Sin ingeniero; Sin fecha de entrega")

    def test_carga_semanal_trae_seis_semanas_y_resalta_la_sobrecarga(self):
        hoja = _libro([_p()], overrides={("ing", "p1", date(2026, 12, 1)): D("11")})["Carga semanal"]
        self.assertEqual([c.value for c in hoja[1]][:4], ["Ingeniero", "Capacidad (h)", "Semana 30 nov", "Semana 7 dic"])
        self.assertEqual(hoja.max_column, 8)
        self.assertEqual((hoja["A2"].value, hoja["B2"].value, hoja["C2"].value), ("Laura Gómez", 40, 43))
        self.assertEqual(hoja["C2"].fill.fgColor.rgb[-6:], "F8CBAD")
        self.assertNotEqual(hoja["D2"].fill.fgColor.rgb[-6:], "F8CBAD")

    def test_horas_por_proyecto_suma_las_semanas(self):
        fila = _filas(_libro([_p()])["Horas por proyecto"])[0]
        self.assertEqual(fila[:3], ["Laura Gómez", "Proyecto p1", "SD4A-p1"])
        self.assertEqual((fila[3], fila[4], fila[-1]), (40, 40, 80))

    def test_pendientes_una_fila_por_etapa_con_los_vencidos_primero(self):
        filas = _filas(_libro([_p("a"), _p("b", end=date(2026, 11, 30), stages=["Planos › Geometría"])])["Pendientes"])
        self.assertEqual([(f[0], f[2], f[5]) for f in filas], [
            ("Proyecto b", "Planos › Geometría", 2), ("Proyecto a", "Memorias", None), ("Proyecto a", "Cantidades", None)])

    def test_un_nombre_que_empieza_con_igual_queda_como_texto(self):
        celda = _libro([_p(name='=HYPERLINK("http://x","clic")')])["Proyectos"]["A2"]
        self.assertEqual((celda.data_type, celda.value), ("s", '=HYPERLINK("http://x","clic")'))


if __name__ == "__main__":
    unittest.main()
