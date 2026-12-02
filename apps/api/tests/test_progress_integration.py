"""Pruebas de integración del módulo de avance (Postgres real; ver tests/pg_base.py)."""
import os
import sys
import unittest
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.pg_base import PgCase


class TemplateSeedTest(PgCase):
    def test_la_plantilla_base_se_siembra_con_los_pesos_del_spec(self):
        rows = self.sql("SELECT name, weight::int, parent_id IS NULL FROM progress_template_items "
                        "WHERE parent_id IS NULL ORDER BY sort_order")
        self.assertEqual([(r[0], r[1]) for r in rows],
                         [("Modelo de análisis", 25), ("Planos", 50), ("Memorias", 20), ("Cantidades", 5)])
        hijos = self.sql("SELECT c.name, c.weight::int FROM progress_template_items c "
                         "JOIN progress_template_items p ON p.id = c.parent_id WHERE p.name = 'Planos' ORDER BY c.sort_order")
        self.assertEqual(hijos, [("Geometría", 30), ("Despieces", 40), ("Conectores", 30)])

    def test_sembrar_de_nuevo_no_duplica(self):
        from core.progress_service import ensure_template_seeded
        self.with_session(ensure_template_seeded)
        self.assertEqual(self.sql("SELECT count(*) FROM progress_template_items")[0][0], 7)


class ServiceTest(PgCase):
    def test_copiar_la_plantilla_crea_7_items_y_el_total_en_cero(self):
        from core.progress_service import copy_template_to_project, recalc_project
        created = self.with_session(lambda s: copy_template_to_project(s, "p1"))
        self.assertEqual(created, 7)
        total = self.with_session(lambda s: recalc_project(s, "p1"))
        self.assertEqual(total, Decimal("0"))
        self.assertEqual(self.sql("SELECT progress_checklist FROM projects WHERE id='p1'")[0][0], Decimal("0.00"))
        hijos = self.sql("SELECT count(*) FROM project_progress_items c JOIN project_progress_items p ON p.id = c.parent_id "
                         "WHERE c.project_id='p1'")[0][0]
        self.assertEqual(hijos, 3)

    def test_copiar_dos_veces_no_duplica(self):
        from core.progress_service import copy_template_to_project
        self.make_project("p_dup", "SD4A-2026-090")
        self.assertEqual(self.with_session(lambda s: copy_template_to_project(s, "p_dup")), 7)
        self.assertEqual(self.with_session(lambda s: copy_template_to_project(s, "p_dup")), 0)
        self.assertEqual(self.sql("SELECT count(*) FROM project_progress_items WHERE project_id='p_dup'")[0][0], 7)

    def test_plantilla_sin_fases_activas_no_activa_el_checklist(self):
        from core.progress_service import copy_template_to_project, recalc_project
        self.make_project("p_vacio", "SD4A-2026-091")
        self.sql("UPDATE progress_template_items SET active = false")
        try:
            self.assertEqual(self.with_session(lambda s: copy_template_to_project(s, "p_vacio")), 0)
            self.assertIsNone(self.with_session(lambda s: recalc_project(s, "p_vacio")))
            self.assertIsNone(self.sql("SELECT progress_checklist FROM projects WHERE id='p_vacio'")[0][0])
        finally:
            self.sql("UPDATE progress_template_items SET active = true")

    def test_log_change_inserta_en_el_historial(self):
        from core.progress_service import copy_template_to_project, log_change
        self.make_project("p_log", "SD4A-2026-092")
        self.with_session(lambda s: copy_template_to_project(s, "p_log"))
        item_id = self.sql("SELECT id FROM project_progress_items WHERE project_id='p_log' LIMIT 1")[0][0]

        async def go(s):
            await log_change(s, project_id="p_log", item_id=item_id, user_id="adm", field="percent", old=0, new=40)
        self.with_session(go)
        self.assertEqual(self.sql("SELECT field, old_value, new_value, user_id FROM project_progress_history "
                                  "WHERE project_id='p_log'"), [("percent", "0", "40", "adm")])

    def test_eliminar_un_proyecto_con_checklist_e_historial_no_falla(self):
        from core.progress_service import copy_template_to_project, log_change
        self.make_project("p_del", "SD4A-2026-093")
        self.with_session(lambda s: copy_template_to_project(s, "p_del"))
        item_id = self.sql("SELECT id FROM project_progress_items WHERE project_id='p_del' LIMIT 1")[0][0]

        async def go(s):
            await log_change(s, project_id="p_del", item_id=item_id, user_id="adm", field="percent", old=0, new=10)
        self.with_session(go)
        r = self.client.delete("/api/v1/projects/p_del", headers=self.login("admin@example.com"))
        self.assertEqual(r.status_code, 204, r.text)
        self.assertEqual(self.sql("SELECT count(*) FROM project_progress_items WHERE project_id='p_del'")[0][0], 0)
        self.assertEqual(self.sql("SELECT count(*) FROM project_progress_history WHERE project_id='p_del'")[0][0], 0)


class ProjectProgressTest(PgCase):
    def _get(self, project_id, headers):
        return self.client.get(f"/api/v1/projects/{project_id}", headers=headers)

    def test_un_proyecto_nuevo_nace_con_checklist_activado(self):
        from unittest import mock
        with mock.patch("core.email.fire"):
            r = self.client.post("/api/v1/projects", headers=self.login("admin@example.com"),
                                 json={"name": "Proyecto nuevo", "client_id": "cli", "total_value": 5000000, "advance_percent": 30})
        self.assertEqual(r.status_code, 201, r.text)
        body = r.json()
        self.assertEqual(body["progress"], 0)
        n = self.sql("SELECT count(*) FROM project_progress_items WHERE project_id = :p", p=body["id"])[0][0]
        self.assertEqual(n, 7)
        self.assertEqual(self.sql("SELECT progress_checklist FROM projects WHERE id = :p", p=body["id"])[0][0], Decimal("0.00"))

    def test_el_cliente_ve_el_avance_del_checklist_y_solo_las_claves_de_siempre(self):
        from schemas.project import ProjectOut
        self.make_project("p_c3", "SD4A-2026-094")
        self.sql("UPDATE projects SET progress_checklist = 70 WHERE id = 'p_c3'")
        r = self._get("p_c3", self.login("cliente@example.com"))
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["progress"], 70)
        self.assertEqual(set(r.json()), set(ProjectOut.model_fields))

    def test_terminado_y_entregado_muestran_100_aunque_el_checklist_este_en_70(self):
        self.make_project("p_c3b", "SD4A-2026-095", status="FINISHED")
        self.sql("UPDATE projects SET progress_checklist = 70 WHERE id = 'p_c3b'")
        self.assertEqual(self._get("p_c3b", self.login("cliente@example.com")).json()["progress"], 100)
        self.sql("UPDATE projects SET status = 'DELIVERED' WHERE id = 'p_c3b'")
        self.assertEqual(self._get("p_c3b", self.login("cliente@example.com")).json()["progress"], 100)

    def test_sin_checklist_el_avance_sale_del_estado(self):
        self.make_project("p_c3c", "SD4A-2026-096", status="IN_PROGRESS")
        self.assertEqual(self._get("p_c3c", self.login("cliente@example.com")).json()["progress"], 50)

    def test_la_actividad_del_proyecto_no_muestra_acciones_progress_al_cliente(self):
        self.make_project("p_c3d", "SD4A-2026-097")
        self.sql("INSERT INTO activity_logs (id, project_id, user_id, action, description) "
                 "VALUES ('a1', 'p_c3d', 'adm', 'PROGRESS_UPDATED', 'detalle interno del checklist')")
        self.sql("INSERT INTO activity_logs (id, project_id, user_id, action, description) "
                 "VALUES ('a2', 'p_c3d', 'adm', 'PROJECT_UPDATED', 'cambio normal')")
        r = self.client.get("/api/v1/activity/project/p_c3d", headers=self.login("cliente@example.com"))
        self.assertEqual(r.status_code, 200, r.text)
        acciones = [x["action"] for x in r.json()]
        self.assertIn("PROJECT_UPDATED", acciones)
        self.assertNotIn("PROGRESS_UPDATED", acciones)


if __name__ == "__main__":
    unittest.main()
