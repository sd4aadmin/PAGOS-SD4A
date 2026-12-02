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


class AdminChecklistTest(PgCase):
    def _admin(self):
        return self.login("admin@example.com")

    def _activar(self, project_id):
        return self.client.post(f"/api/v1/projects/{project_id}/progress/activate", headers=self._admin())

    def _items(self, project_id):
        r = self.client.get(f"/api/v1/projects/{project_id}/progress", headers=self._admin())
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def _id(self, project_id, name):
        return next(i["id"] for i in self._items(project_id)["items"] if i["name"] == name)

    def _stored(self, project_id):
        return self.sql("SELECT progress_checklist FROM projects WHERE id = :p", p=project_id)[0][0]

    def test_activar_crea_los_7_items_y_dos_veces_da_409(self):
        self.make_project("p_a1", "SD4A-2026-100")
        self.assertEqual(self._activar("p_a1").status_code, 200)
        self.assertEqual(len(self._items("p_a1")["items"]), 7)
        self.assertEqual(self._activar("p_a1").status_code, 409)

    def test_activar_un_proyecto_terminado_da_409(self):
        self.make_project("p_a2", "SD4A-2026-101", status="FINISHED")
        self.assertEqual(self._activar("p_a2").status_code, 409)

    def test_pesos_que_no_suman_100_dan_400_y_no_cambian_nada(self):
        self.make_project("p_a3", "SD4A-2026-102")
        self._activar("p_a3")
        raices = {i["name"]: i["id"] for i in self._items("p_a3")["items"] if i["parent_id"] is None}
        mal = [{"id": raices["Modelo de análisis"], "weight": 20}, {"id": raices["Planos"], "weight": 50},
               {"id": raices["Memorias"], "weight": 20}, {"id": raices["Cantidades"], "weight": 5}]
        r = self.client.put("/api/v1/projects/p_a3/progress/weights", headers=self._admin(),
                            json={"parent_id": None, "weights": mal})
        self.assertEqual(r.status_code, 400, r.text)
        self.assertIn("deben sumar 100", r.json()["detail"])
        self.assertEqual(self.sql("SELECT weight::int FROM project_progress_items WHERE id = :i",
                                  i=raices["Modelo de análisis"])[0][0], 25)
        bien = [dict(w, weight=25) if w["id"] == raices["Modelo de análisis"] else w for w in mal]
        r = self.client.put("/api/v1/projects/p_a3/progress/weights", headers=self._admin(),
                            json={"parent_id": None, "weights": bien})
        self.assertEqual(r.status_code, 200, r.text)

    def test_los_pesos_deben_cubrir_exactamente_los_hermanos_activos(self):
        self.make_project("p_a4", "SD4A-2026-103")
        self._activar("p_a4")
        modelo = self._id("p_a4", "Modelo de análisis")
        r = self.client.put("/api/v1/projects/p_a4/progress/weights", headers=self._admin(),
                            json={"parent_id": None, "weights": [{"id": modelo, "weight": 100}]})
        self.assertEqual(r.status_code, 400, r.text)

    def test_poner_percent_100_a_una_hoja_actualiza_el_total_guardado(self):
        self.make_project("p_a5", "SD4A-2026-104")
        self._activar("p_a5")
        item = self._id("p_a5", "Modelo de análisis")
        r = self.client.patch(f"/api/v1/projects/p_a5/progress/items/{item}", headers=self._admin(), json={"percent": 100})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self._stored("p_a5"), Decimal("25.00"))
        self.assertEqual(Decimal(str(self._items("p_a5")["total"])), Decimal("25"))

    def test_percent_sobre_una_fase_con_subfases_da_400(self):
        self.make_project("p_a6", "SD4A-2026-105")
        self._activar("p_a6")
        planos = self._id("p_a6", "Planos")
        r = self.client.patch(f"/api/v1/projects/p_a6/progress/items/{planos}", headers=self._admin(), json={"percent": 40})
        self.assertEqual(r.status_code, 400, r.text)

    def test_el_responsable_debe_ser_un_ingeniero_activo(self):
        self.make_project("p_a7", "SD4A-2026-106")
        self._activar("p_a7")
        item = self._id("p_a7", "Memorias")
        url = f"/api/v1/projects/p_a7/progress/items/{item}"
        self.assertEqual(self.client.patch(url, headers=self._admin(), json={"responsible_id": "cli"}).status_code, 400)
        self.assertEqual(self.client.patch(url, headers=self._admin(), json={"responsible_id": "adm"}).status_code, 400)
        self.assertEqual(self.client.patch(url, headers=self._admin(), json={"responsible_id": "ing"}).status_code, 200)
        self.assertEqual(self.client.patch(url, headers=self._admin(), json={"responsible_id": None}).status_code, 200)

    def test_dos_cambios_seguidos_dejan_el_total_igual_al_calculo_desde_cero(self):
        from core.progress_calc import Node, compute
        self.make_project("p_a8", "SD4A-2026-107")
        self._activar("p_a8")
        modelo = self._id("p_a8", "Modelo de análisis")
        self.client.patch(f"/api/v1/projects/p_a8/progress/items/{modelo}", headers=self._admin(), json={"percent": 60})
        raices = {i["name"]: i["id"] for i in self._items("p_a8")["items"] if i["parent_id"] is None}
        pesos = [{"id": raices["Modelo de análisis"], "weight": 30}, {"id": raices["Planos"], "weight": 50},
                 {"id": raices["Memorias"], "weight": 15}, {"id": raices["Cantidades"], "weight": 5}]
        r = self.client.put("/api/v1/projects/p_a8/progress/weights", headers=self._admin(),
                            json={"parent_id": None, "weights": pesos})
        self.assertEqual(r.status_code, 200, r.text)
        filas = self.sql("SELECT id, parent_id, weight, percent, active FROM project_progress_items WHERE project_id='p_a8'")
        esperado = compute([Node(f[0], f[1], Decimal(f[2]), f[3], f[4]) for f in filas]).total
        self.assertEqual(self._stored("p_a8"), esperado.quantize(Decimal("0.01")))
        self.assertEqual(self._stored("p_a8"), Decimal("18.00"))

    def test_cada_cambio_deja_historial_y_nada_en_activity_logs(self):
        self.make_project("p_a9", "SD4A-2026-108")
        self._activar("p_a9")
        item = self._id("p_a9", "Memorias")
        self.client.patch(f"/api/v1/projects/p_a9/progress/items/{item}", headers=self._admin(), json={"percent": 30})
        filas = self.sql("SELECT field, old_value, new_value, user_id FROM project_progress_history "
                         "WHERE project_id='p_a9' AND item_id = :i", i=item)
        self.assertEqual(filas, [("percent", "0", "30", "adm")])
        self.assertEqual(self.sql("SELECT count(*) FROM activity_logs WHERE project_id='p_a9'")[0][0], 0)
        r = self.client.get("/api/v1/projects/p_a9/progress/history", headers=self._admin())
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()[0]["new_value"], "30")

    def test_agregar_un_item_nuevo_nace_con_peso_0_y_se_puede_desactivar(self):
        self.make_project("p_b1", "SD4A-2026-109")
        self._activar("p_b1")
        r = self.client.post("/api/v1/projects/p_b1/progress/items", headers=self._admin(), json={"name": "Revisión externa"})
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual(Decimal(str(r.json()["weight"])), Decimal("0"))
        self.assertEqual(Decimal(str(self._items("p_b1")["total"])), Decimal("0"))
        r2 = self.client.patch(f"/api/v1/projects/p_b1/progress/items/{r.json()['id']}", headers=self._admin(), json={"active": False})
        self.assertEqual(r2.status_code, 200, r2.text)

    def test_la_plantilla_se_lista_y_se_edita_solo_la_plantilla(self):
        h = self._admin()
        r = self.client.get("/api/v1/progress/template", headers=h)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(len([i for i in r.json()["items"] if i["parent_id"] is None]), 4)
        nuevo = self.client.post("/api/v1/progress/template/items", headers=h, json={"name": "Auditoría"})
        self.assertEqual(nuevo.status_code, 201, nuevo.text)
        tid = nuevo.json()["id"]
        r = self.client.patch(f"/api/v1/progress/template/items/{tid}", headers=h, json={"active": False})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertFalse(r.json()["active"])

    def test_ingeniero_y_cliente_reciben_403_en_cada_ruta_de_administracion(self):
        rutas = [
            ("get", "/api/v1/progress/template", None),
            ("post", "/api/v1/progress/template/items", {"name": "X"}),
            ("patch", "/api/v1/progress/template/items/x", {"active": False}),
            ("put", "/api/v1/progress/template/weights", {"parent_id": None, "weights": []}),
            ("post", "/api/v1/projects/p1/progress/activate", None),
            ("get", "/api/v1/projects/p1/progress", None),
            ("post", "/api/v1/projects/p1/progress/items", {"name": "X"}),
            ("patch", "/api/v1/projects/p1/progress/items/x", {"active": False}),
            ("put", "/api/v1/projects/p1/progress/weights", {"parent_id": None, "weights": []}),
            ("get", "/api/v1/projects/p1/progress/history", None),
        ]
        for correo in ("ing@example.com", "cliente@example.com"):
            h = self.login(correo)
            for metodo, url, cuerpo in rutas:
                r = getattr(self.client, metodo)(url, headers=h, **({"json": cuerpo} if cuerpo is not None else {}))
                self.assertEqual(r.status_code, 403, f"{correo} {metodo} {url}: {r.status_code}")

    def test_el_historial_no_tiene_rutas_de_escritura(self):
        h = self._admin()
        for metodo in ("patch", "put", "delete"):
            r = getattr(self.client, metodo)("/api/v1/projects/p1/progress/history", headers=h)
            self.assertIn(r.status_code, (404, 405), f"{metodo}: {r.status_code}")


if __name__ == "__main__":
    unittest.main()
