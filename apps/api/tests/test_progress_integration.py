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


class EngineerAndLoadTest(PgCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from models.user import User
        from core.security import hash_password
        from tests.pg_base import PASSWORD

        async def go(s):
            for uid, email in (("ing2", "ing2@example.com"), ("ing3", "ing3@example.com"), ("ing_off", "off@example.com")):
                s.add(User(id=uid, email=email, name=uid, password_hash=hash_password(PASSWORD), role="ENGINEER"))
        cls.with_session(go)

    def _admin(self):
        return self.login("admin@example.com")

    def _preparar(self, project_id, code, ingeniero="ing"):
        """Proyecto con checklist e ingeniero asignado (que responde por todos los ítems)."""
        self.make_project(project_id, code)
        self.sql("UPDATE projects SET assigned_engineer_id = :u WHERE id = :p", u=ingeniero, p=project_id)
        self.client.post(f"/api/v1/projects/{project_id}/progress/activate", headers=self._admin())
        items = self.client.get(f"/api/v1/projects/{project_id}/progress", headers=self._admin()).json()["items"]
        return {i["name"]: i["id"] for i in items}

    def test_el_ingeniero_ve_los_items_hoja_de_sus_proyectos(self):
        mio = self._preparar("p_e1", "SD4A-2026-110")
        ajeno = self._preparar("p_e1b", "SD4A-2026-111", "ing2")
        r = self.client.get("/api/v1/progress/mine", headers=self.login("ing@example.com"))
        self.assertEqual(r.status_code, 200, r.text)
        mios = {x["item_id"]: x for x in r.json()}
        self.assertIn(mio["Memorias"], mios)
        self.assertNotIn(ajeno["Memorias"], mios)
        self.assertNotIn(mio["Planos"], mios)  # una fase con subfases no se marca
        self.assertEqual(mios[mio["Geometría"]]["path"], "Planos › Geometría")
        self.assertFalse(mios[mio["Geometría"]]["overdue"])

    def test_actualizar_el_percent_recalcula_y_audita_y_otro_ingeniero_recibe_403(self):
        ids = self._preparar("p_e2", "SD4A-2026-112")
        url = f"/api/v1/progress/items/{ids['Memorias']}/percent"
        self.assertEqual(self.client.patch(url, headers=self.login("ing2@example.com"), json={"percent": 50}).status_code, 403)
        r = self.client.patch(url, headers=self.login("ing@example.com"), json={"percent": 50})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.sql("SELECT progress_checklist FROM projects WHERE id='p_e2'")[0][0], Decimal("10.00"))
        self.assertEqual(self.sql("SELECT field, old_value, new_value, user_id FROM project_progress_history "
                                  "WHERE item_id = :i AND field = 'percent'", i=ids["Memorias"]), [("percent", "0", "50", "ing")])

    def test_percent_fuera_de_rango_da_422_y_una_fase_con_subfases_da_400(self):
        ids = self._preparar("p_e3", "SD4A-2026-113")
        self.assertEqual(self.client.patch(f"/api/v1/progress/items/{ids['Memorias']}/percent", headers=self.login("ing@example.com"),
                                           json={"percent": 101}).status_code, 422)
        self.assertEqual(self.client.patch(f"/api/v1/progress/items/{ids['Planos']}/percent",
                                           headers=self._admin(), json={"percent": 10}).status_code, 400)

    def test_el_administrador_tambien_puede_actualizar_el_percent(self):
        ids = self._preparar("p_e4", "SD4A-2026-114")
        r = self.client.patch(f"/api/v1/progress/items/{ids['Memorias']}/percent", headers=self._admin(), json={"percent": 100})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.sql("SELECT progress_checklist FROM projects WHERE id='p_e4'")[0][0], Decimal("20.00"))

    def test_el_cliente_recibe_403_en_mine_workload_y_percent(self):
        h = self.login("cliente@example.com")
        self.assertEqual(self.client.get("/api/v1/progress/mine", headers=h).status_code, 403)
        self.assertEqual(self.client.get("/api/v1/progress/workload", headers=h).status_code, 403)
        self.assertEqual(self.client.patch("/api/v1/progress/items/x/percent", headers=h, json={"percent": 5}).status_code, 403)

    def test_la_carga_solo_la_ve_el_administrador(self):
        self.assertEqual(self.client.get("/api/v1/progress/workload", headers=self.login("ing@example.com")).status_code, 403)
        self.assertEqual(self.client.get("/api/v1/progress/workload", headers=self._admin()).status_code, 200)

    def test_los_administradores_no_usan_mine(self):
        self.assertEqual(self.client.get("/api/v1/progress/mine", headers=self._admin()).status_code, 403)

    def test_un_ingeniero_desactivado_no_carga_y_su_proyecto_cuenta_como_sin_responsable(self):
        self._preparar("p_e5", "SD4A-2026-115", "ing_off")
        self.sql("UPDATE users SET is_active = false WHERE id = 'ing_off'")
        r = self.client.get("/api/v1/progress/workload", headers=self._admin())
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertNotIn("ing_off", [e["user_id"] for e in body["engineers"]])
        alerta = next(a for a in body["alerts"]["unassigned_projects"] if a["project_code"] == "SD4A-2026-115")
        self.assertIn("responsable", alerta["missing"])

    def test_la_capacidad_fijada_se_refleja_en_la_carga(self):
        h = self._admin()
        r = self.client.put("/api/v1/users/ing/capacity", headers=h, json={"weekly_hours": 30})
        self.assertEqual(r.status_code, 200, r.text)
        eng = next(e for e in self.client.get("/api/v1/progress/workload", headers=h).json()["engineers"] if e["user_id"] == "ing")
        self.assertEqual(Decimal(str(eng["weekly_capacity"])), Decimal("30"))
        self.assertEqual(len(eng["weeks"]), 6)
        self.assertEqual(self.client.put("/api/v1/users/cli/capacity", headers=h, json={"weekly_hours": 30}).status_code, 400)
        self.assertEqual(self.client.put("/api/v1/users/ing/capacity", headers=h, json={"weekly_hours": 0}).status_code, 422)
        self.assertEqual(self.client.put("/api/v1/users/ing/capacity", headers=self.login("ing@example.com"),
                                         json={"weekly_hours": 30}).status_code, 403)

    def test_eliminar_a_un_ingeniero_deja_su_rastro_en_nulo_sin_fallar(self):
        ids = self._preparar("p_e6", "SD4A-2026-116", "ing3")
        self.sql("INSERT INTO engineer_capacity (user_id, weekly_hours) VALUES ('ing3', 20)")
        self.client.patch(f"/api/v1/progress/items/{ids['Memorias']}/percent", headers=self.login("ing3@example.com"),
                          json={"percent": 25})
        r = self.client.delete("/api/v1/users/ing3", headers=self._admin())
        self.assertEqual(r.status_code, 204, r.text)
        self.assertIsNone(self.sql("SELECT assigned_engineer_id FROM projects WHERE id = 'p_e6'")[0][0])
        filas = self.sql("SELECT user_id FROM project_progress_history WHERE item_id = :i AND field = 'percent'", i=ids["Memorias"])
        self.assertEqual(filas, [(None,)])


class ReviewFixesTest(PgCase):
    def _admin(self):
        return self.login("admin@example.com")

    def _preparar(self, project_id, code):
        self.make_project(project_id, code)
        self.client.post(f"/api/v1/projects/{project_id}/progress/activate", headers=self._admin())
        items = self.client.get(f"/api/v1/projects/{project_id}/progress", headers=self._admin()).json()["items"]
        return {i["name"]: i["id"] for i in items}

    def test_la_carga_no_falla_con_proyectos_que_tienen_fecha_de_inicio_y_entrega(self):
        ids = self._preparar("p_f1", "SD4A-2026-120")
        self.sql("UPDATE projects SET assigned_engineer_id = 'ing' WHERE id = 'p_f1'")
        self.sql("UPDATE projects SET start_date = '2026-11-01 05:00+00', estimated_date = '2026-12-31 05:00+00' WHERE id = 'p_f1'")
        r = self.client.get("/api/v1/progress/workload", headers=self._admin())
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIn("SD4A-2026-120", [b["project_code"] for b in r.json()["alerts"]["behind_schedule"]])

    def test_los_hijos_de_una_fase_desactivada_no_cuentan_como_trabajo_vivo(self):
        ids = self._preparar("p_f2", "SD4A-2026-121")
        h = self._admin()
        self.sql("UPDATE projects SET assigned_engineer_id = 'ing' WHERE id = 'p_f2'")
        mine = lambda: [x["item_id"] for x in self.client.get("/api/v1/progress/mine", headers=self.login("ing@example.com")).json()]
        self.assertIn(ids["Geometría"], mine())
        self.client.patch(f"/api/v1/projects/p_f2/progress/items/{ids['Planos']}", headers=h, json={"active": False})
        self.assertNotIn(ids["Geometría"], mine())
        r = self.client.patch(f"/api/v1/progress/items/{ids['Geometría']}/percent", headers=self.login("ing@example.com"),
                              json={"percent": 50})
        self.assertEqual(r.status_code, 400, r.text)

    def test_pesos_con_mas_de_dos_decimales_se_rechazan(self):
        ids = self._preparar("p_f3", "SD4A-2026-122")
        raices = [i for i in self.client.get("/api/v1/projects/p_f3/progress", headers=self._admin()).json()["items"]
                  if i["parent_id"] is None]
        pesos = [{"id": raices[0]["id"], "weight": "33.333"}, {"id": raices[1]["id"], "weight": "33.333"},
                 {"id": raices[2]["id"], "weight": "33.334"}, {"id": raices[3]["id"], "weight": "0"}]
        r = self.client.put("/api/v1/projects/p_f3/progress/weights", headers=self._admin(),
                            json={"parent_id": None, "weights": pesos})
        self.assertEqual(r.status_code, 422, r.text)
        r = self.client.put("/api/v1/users/ing/capacity", headers=self._admin(), json={"weekly_hours": "30.55"})
        self.assertEqual(r.status_code, 422, r.text)


class EngineerAccountTest(PgCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from models.user import User
        from core.security import hash_password
        from tests.pg_base import PASSWORD

        async def go(s):
            s.add(User(id="ing2", email="ing2@example.com", name="Otro Ingeniero", password_hash=hash_password(PASSWORD), role="ENGINEER"))
        cls.with_session(go)

    def _admin(self):
        return self.login("admin@example.com")

    def _crear(self, **extra):
        from unittest import mock
        body = {"name": "Proyecto con ingeniero", "client_id": "cli", "total_value": 3000000, "advance_percent": 30}
        body.update(extra)
        with mock.patch("core.email.fire"):
            return self.client.post("/api/v1/projects", headers=self._admin(), json=body)

    def test_solo_una_cuenta_de_ingeniero_activa_puede_asignarse(self):
        self.assertEqual(self._crear(assigned_engineer_id="cli").status_code, 400)
        self.assertEqual(self._crear(assigned_engineer_id="no-existe").status_code, 400)
        self.sql("UPDATE users SET is_active = false WHERE id = 'ing2'")
        try:
            self.assertEqual(self._crear(assigned_engineer_id="ing2").status_code, 400)
        finally:
            self.sql("UPDATE users SET is_active = true WHERE id = 'ing2'")

    def test_el_administrador_cambia_y_quita_el_ingeniero_y_el_ingeniero_no(self):
        pid = self._crear().json()["id"]
        url = f"/api/v1/projects/{pid}"
        self.assertEqual(self.client.patch(url, headers=self.login("ing@example.com"), json={"assigned_engineer_id": "ing"}).status_code, 403)
        r = self.client.patch(url, headers=self._admin(), json={"assigned_engineer_id": "ing"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["assigned_engineer_id"], "ing")
        self.assertEqual(self.client.patch(url, headers=self._admin(), json={"assigned_engineer_id": "cli"}).status_code, 400)
        r = self.client.patch(url, headers=self._admin(), json={"assigned_engineer_id": None})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIsNone(r.json()["assigned_engineer_id"])

    def test_los_perfiles_se_enlazan_por_correo_con_la_cuenta_de_ingeniero(self):
        from core.engineer_link import link_projects_to_engineers
        self.sql("INSERT INTO engineer_profiles (id, name, email) VALUES ('ep1', 'Esteban', 'ING@example.com'), ('ep2', 'Sin cuenta', 'nadie@example.com'), ('ep3', 'Sin correo', NULL)")
        for pid, code, ep in (("p_l1", "SD4A-2026-130", "ep1"), ("p_l2", "SD4A-2026-131", "ep2"), ("p_l3", "SD4A-2026-132", "ep3")):
            self.make_project(pid, code)
            self.sql("UPDATE projects SET engineer_profile_id = :e WHERE id = :p", e=ep, p=pid)
        self.make_project("p_l4", "SD4A-2026-133")
        self.sql("UPDATE projects SET engineer_profile_id = 'ep1', assigned_engineer_id = 'ing2' WHERE id = 'p_l4'")

        async def go(s):
            return await link_projects_to_engineers(s)
        self.assertEqual(self.with_session(go), 1)
        got = dict(self.sql("SELECT id, assigned_engineer_id FROM projects WHERE id IN ('p_l1', 'p_l2', 'p_l3', 'p_l4')"))
        self.assertEqual(got, {"p_l1": "ing", "p_l2": None, "p_l3": None, "p_l4": "ing2"})
        self.assertEqual(self.with_session(go), 0)

    def test_crear_la_cuenta_de_un_ingeniero_enlaza_sus_proyectos(self):
        self.sql("INSERT INTO engineer_profiles (id, name, email) VALUES ('ep9', 'Nuevo', 'nuevo@example.com')")
        self.make_project("p_l9", "SD4A-2026-139")
        self.sql("UPDATE projects SET engineer_profile_id = 'ep9' WHERE id = 'p_l9'")
        from unittest import mock
        with mock.patch("core.email.fire"):
            r = self.client.post("/api/v1/users", headers=self._admin(),
                                 json={"name": "Nuevo", "email": "nuevo@example.com", "password": "Clave-segura-1", "role": "ENGINEER"})
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual(self.sql("SELECT assigned_engineer_id FROM projects WHERE id = 'p_l9'")[0][0], r.json()["id"])


    def test_el_endpoint_de_enlace_solo_lo_usa_el_administrador_y_enlaza_por_correo(self):
        self.sql("INSERT INTO engineer_profiles (id, name, email) VALUES ('ep8', 'Con correo nuevo', 'ing2@example.com')")
        self.make_project("p_l8", "SD4A-2026-138")
        self.sql("UPDATE projects SET engineer_profile_id = 'ep8' WHERE id = 'p_l8'")
        self.assertEqual(self.client.post("/api/v1/engineer-profiles/link", headers=self.login("ing@example.com")).status_code, 403)
        r = self.client.post("/api/v1/engineer-profiles/link", headers=self._admin())
        self.assertEqual(r.status_code, 200, r.text)
        self.assertGreaterEqual(r.json()["linked"], 1)
        self.assertEqual(self.sql("SELECT assigned_engineer_id FROM projects WHERE id = 'p_l8'")[0][0], "ing2")


    def test_eliminar_la_cuenta_de_un_ingeniero_con_proyectos_y_entregables(self):
        from models.user import User
        from models.deliverable import Deliverable
        from core.security import hash_password

        async def go(s):
            s.add(User(id="ing_del", email="borrar@example.com", name="Por borrar", password_hash=hash_password("Prueba-12345"), role="ENGINEER"))
        self.with_session(go)
        pid = self._crear(assigned_engineer_id="ing_del").json()["id"]

        async def entregable(s):
            s.add(Deliverable(id="d_del", project_id=pid, uploaded_by="ing_del", name="Plano"))
        self.with_session(entregable)
        r = self.client.delete("/api/v1/users/ing_del", headers=self._admin())
        self.assertEqual(r.status_code, 204, r.text)
        self.assertIsNone(self.sql("SELECT assigned_engineer_id FROM projects WHERE id = :p", p=pid)[0][0])
        self.assertEqual(self.sql("SELECT uploaded_by FROM deliverables WHERE id = 'd_del'"), [(None,)])


class EngineerOnProjectTest(PgCase):
    """El ingeniero asignado registra cambios y consulta el checklist de SU proyecto, sin modificar sus valores."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from models.user import User
        from core.security import hash_password
        from tests.pg_base import PASSWORD

        async def go(s):
            s.add(User(id="ing2", email="ing2@example.com", name="Otro Ingeniero", password_hash=hash_password(PASSWORD), role="ENGINEER"))
        cls.with_session(go)

    def _proyecto(self, pid, code):
        self.make_project(pid, code)
        self.sql("UPDATE projects SET assigned_engineer_id = 'ing' WHERE id = :p", p=pid)
        self.client.post(f"/api/v1/projects/{pid}/progress/activate", headers=self.login("admin@example.com"))
        return pid

    def _cambio(self, pid, correo, responsable="CLIENT", valor=500000):
        from unittest import mock
        with mock.patch("core.email.fire"):
            return self.client.post(f"/api/v1/projects/{pid}/changes", headers=self.login(correo),
                                    json={"description": "Se agregó un piso", "responsible": responsable, "amount": valor})

    def _total(self, pid):
        return self.sql("SELECT total_value FROM projects WHERE id = :p", p=pid)[0][0]

    def test_el_ingeniero_asignado_registra_cambios_y_queda_a_su_nombre(self):
        pid = self._proyecto("p_x1", "SD4A-2026-140")
        r = self._cambio(pid, "ing@example.com")
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual(r.json()["created_by_name"], "Engineer")
        self.assertEqual(self._total(pid), Decimal("1500000"))
        r = self._cambio(pid, "ing@example.com", responsable="SD4A", valor=0)
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual(self._total(pid), Decimal("1500000"))

    def test_otro_ingeniero_y_el_cliente_no_registran_cambios(self):
        pid = self._proyecto("p_x2", "SD4A-2026-141")
        self.assertEqual(self._cambio(pid, "ing2@example.com").status_code, 403)
        self.assertEqual(self._cambio(pid, "cliente@example.com").status_code, 403)
        self.assertEqual(self._total(pid), Decimal("1000000"))

    def test_eliminar_un_cambio_sigue_siendo_solo_del_administrador(self):
        pid = self._proyecto("p_x3", "SD4A-2026-142")
        cid = self._cambio(pid, "ing@example.com").json()["id"]
        r = self.client.delete(f"/api/v1/projects/{pid}/changes/{cid}", headers=self.login("ing@example.com"))
        self.assertEqual(r.status_code, 403, r.text)
        self.assertEqual(self._total(pid), Decimal("1500000"))

    def test_el_ingeniero_asignado_consulta_el_checklist_y_los_demas_no(self):
        pid = self._proyecto("p_x4", "SD4A-2026-143")
        url = f"/api/v1/projects/{pid}/progress"
        r = self.client.get(url, headers=self.login("ing@example.com"))
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(len(r.json()["items"]), 7)
        self.assertEqual(self.client.get(url, headers=self.login("ing2@example.com")).status_code, 403)
        self.assertEqual(self.client.get(url, headers=self.login("cliente@example.com")).status_code, 403)
        self.assertEqual(self.client.get("/api/v1/projects/no-existe/progress", headers=self.login("ing@example.com")).status_code, 404)

    def test_el_ingeniero_asignado_no_modifica_los_valores_del_checklist(self):
        pid = self._proyecto("p_x5", "SD4A-2026-144")
        h = self.login("ing@example.com")
        item = self.client.get(f"/api/v1/projects/{pid}/progress", headers=h).json()["items"][0]["id"]
        base = f"/api/v1/projects/{pid}/progress"
        intentos = [
            self.client.put(f"{base}/weights", headers=h, json={"parent_id": None, "weights": []}),
            self.client.patch(f"{base}/items/{item}", headers=h, json={"active": False}),
            self.client.post(f"{base}/items", headers=h, json={"name": "X"}),
            self.client.post(f"{base}/activate", headers=h),
            self.client.get(f"{base}/history", headers=h),
        ]
        self.assertEqual([r.status_code for r in intentos], [403] * 5)


class StageDatesTest(PgCase):
    """Las fechas son de la etapa del proyecto; los ítems del checklist no llevan fecha propia."""

    def _preparar(self, pid, code, inicio, entrega):
        self.make_project(pid, code)
        self.sql(f"UPDATE projects SET start_date = {inicio}, estimated_date = {entrega} WHERE id = :p", p=pid)
        h = self.login("admin@example.com")
        self.client.post(f"/api/v1/projects/{pid}/progress/activate", headers=h)
        items = self.client.get(f"/api/v1/projects/{pid}/progress", headers=h).json()["items"]
        ids = {i["name"]: i["id"] for i in items}
        self.sql("UPDATE projects SET assigned_engineer_id = 'ing' WHERE id = :p", p=pid)
        return ids, items

    def test_los_items_no_exponen_fecha_propia(self):
        _, items = self._preparar("p_s1", "SD4A-2026-150", "NULL", "NULL")
        self.assertNotIn("target_date", items[0])

    def test_mis_items_muestra_la_etapa_del_proyecto_y_vence_con_su_entrega(self):
        ids, _ = self._preparar("p_s2", "SD4A-2026-151", "'2020-01-02 00:00+00'", "'2020-01-31 00:00+00'")
        mios = {x["item_id"]: x for x in self.client.get("/api/v1/progress/mine", headers=self.login("ing@example.com")).json()}
        it = mios[ids["Memorias"]]
        self.assertEqual((it["project_start"], it["project_end"]), ("2020-01-02", "2020-01-31"))
        self.assertTrue(it["overdue"])
        self.client.patch(f"/api/v1/progress/items/{ids['Memorias']}/percent", headers=self.login("ing@example.com"), json={"percent": 100})
        mios = {x["item_id"]: x for x in self.client.get("/api/v1/progress/mine", headers=self.login("ing@example.com")).json()}
        self.assertFalse(mios[ids["Memorias"]]["overdue"])

    def test_la_alerta_de_fecha_sale_cuando_el_proyecto_no_tiene_entrega(self):
        self._preparar("p_s3", "SD4A-2026-152", "NULL", "NULL")
        w = self.client.get("/api/v1/progress/workload", headers=self.login("admin@example.com")).json()
        falta = next(a["missing"] for a in w["alerts"]["unassigned_projects"] if a["project_code"] == "SD4A-2026-152")
        self.assertIn("fecha", falta)
        self.sql("UPDATE projects SET estimated_date = '2030-01-31 00:00+00' WHERE id = 'p_s3'")
        w = self.client.get("/api/v1/progress/workload", headers=self.login("admin@example.com")).json()
        # con ingeniero y fecha de entrega ya no le falta nada
        self.assertNotIn("SD4A-2026-152", [a["project_code"] for a in w["alerts"]["unassigned_projects"]])


    def test_editar_fechas_y_valor_del_proyecto_no_falla_y_queda_en_la_actividad(self):
        self.make_project("p_s4", "SD4A-2026-153")
        from unittest import mock
        with mock.patch("core.email.fire"):
            r = self.client.patch("/api/v1/projects/p_s4", headers=self.login("admin@example.com"),
                                  json={"start_date": "2026-12-01T00:00:00.000Z", "estimated_date": "2026-12-31T00:00:00.000Z",
                                        "total_value": 2500000})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["estimated_date"].startswith("2026-12-31"))
        self.assertEqual(self.sql("SELECT count(*) FROM activity_logs WHERE project_id = 'p_s4' AND action = 'PROJECT_UPDATED'")[0][0], 1)


    def test_mis_items_salen_en_el_orden_del_checklist(self):
        self.make_project("p_s5", "SD4A-2026-154")
        h = self.login("admin@example.com")
        self.sql("UPDATE projects SET assigned_engineer_id = 'ing' WHERE id = 'p_s5'")
        self.client.post("/api/v1/projects/p_s5/progress/activate", headers=h)
        mios = self.client.get("/api/v1/progress/mine", headers=self.login("ing@example.com")).json()
        self.assertEqual([x["path"] for x in mios if x["project_id"] == "p_s5"],
                         ["Modelo de análisis", "Planos › Geometría", "Planos › Despieces", "Planos › Conectores",
                          "Memorias", "Cantidades"])


class EngineerSeesOwnProjectsTest(PgCase):
    """Un ingeniero ve solo sus proyectos: los asignados y aquellos donde es miembro."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        for pid, code in (("p_mio", "SD4A-2026-170"), ("p_miembro", "SD4A-2026-171"), ("p_ajeno", "SD4A-2026-173")):
            cls.make_project(pid, code)
        cls.sql("UPDATE projects SET assigned_engineer_id = 'ing' WHERE id = 'p_mio'")
        cls.sql("INSERT INTO project_members (project_id, user_id) VALUES ('p_miembro', 'ing')")
        for aid, pid in (("lm", "p_mio"), ("la", "p_ajeno")):
            cls.sql("INSERT INTO activity_logs (id, project_id, user_id, action, description) VALUES (:a, :p, 'adm', 'PROJECT_UPDATED', 'x')", a=aid, p=pid)

    def _ing(self):
        return self.login("ing@example.com")

    def test_la_lista_trae_solo_sus_proyectos(self):
        ids = {p["id"] for p in self.client.get("/api/v1/projects", headers=self._ing()).json()}
        self.assertEqual(ids, {"p_mio", "p_miembro"})
        admin = {p["id"] for p in self.client.get("/api/v1/projects", headers=self.login("admin@example.com")).json()}
        self.assertIn("p_ajeno", admin)

    def test_no_abre_ni_modifica_un_proyecto_ajeno(self):
        h = self._ing()
        self.assertEqual(self.client.get("/api/v1/projects/p_mio", headers=h).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/projects/p_ajeno", headers=h).status_code, 403)
        self.assertEqual(self.client.patch("/api/v1/projects/p_ajeno", headers=h, json={"description": "hola"}).status_code, 403)

    def test_las_secciones_de_un_proyecto_ajeno_estan_cerradas(self):
        h = self._ing()
        for seccion in ("changes", ):
            self.assertEqual(self.client.get(f"/api/v1/projects/p_ajeno/{seccion}", headers=h).status_code, 403, seccion)
            self.assertEqual(self.client.get(f"/api/v1/projects/p_mio/{seccion}", headers=h).status_code, 200, seccion)
        for base in ("files/project", "deliverables/project", "payments/project", "activity/project"):
            self.assertEqual(self.client.get(f"/api/v1/{base}/p_ajeno", headers=h).status_code, 403, base)
            self.assertEqual(self.client.get(f"/api/v1/{base}/p_mio", headers=h).status_code, 200, base)

    def test_la_actividad_general_solo_muestra_sus_proyectos(self):
        proyectos = {a["project_id"] for a in self.client.get("/api/v1/activity?limit=200", headers=self._ing()).json()}
        self.assertIn("p_mio", proyectos)
        self.assertNotIn("p_ajeno", proyectos)


def habiles(lunes):
    """Días de la semana (lun–vie) que no son festivo en Colombia."""
    from datetime import timedelta
    from core.holidays import colombian_holidays
    dias = [lunes + timedelta(days=n) for n in range(5)]
    return [d for d in dias if d not in colombian_holidays(d.year)]


def por_dia(lunes, horas):
    from datetime import timedelta
    laborables = habiles(lunes)
    return [Decimal(horas) if lunes + timedelta(days=n) in laborables else Decimal("0") for n in range(5)]


class AutoHoursTest(PgCase):
    """8 horas diarias repartidas entre los proyectos del ingeniero, con ajuste manual por día."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from datetime import date, datetime, timedelta
        from zoneinfo import ZoneInfo
        today = datetime.now(ZoneInfo("America/Bogota")).date()
        cls.lunes = today - timedelta(days=today.weekday()) + timedelta(days=7)  # el lunes que viene
        viernes = cls.lunes + timedelta(days=4)
        for pid, code in (("p_h1", "SD4A-2026-180"), ("p_h2", "SD4A-2026-181")):
            cls.make_project(pid, code)
            cls.sql("UPDATE projects SET assigned_engineer_id = 'ing', start_date = :i, estimated_date = :f WHERE id = :p",
                    p=pid, i=datetime(cls.lunes.year, cls.lunes.month, cls.lunes.day),
                    f=datetime(viernes.year, viernes.month, viernes.day))

    def _admin(self):
        return self.login("admin@example.com")

    def _semana(self):
        w = self.client.get("/api/v1/progress/workload", headers=self._admin())
        self.assertEqual(w.status_code, 200, w.text)
        eng = next(e for e in w.json()["engineers"] if e["user_id"] == "ing")
        return next(s for s in eng["weeks"] if s["week_start"] == self.lunes.isoformat())

    def _horas(self, semana, pid):
        fila = next((p for p in semana["projects"] if p["project_id"] == pid), None)
        return [] if fila is None else [Decimal(str(c["hours"])) for c in fila["days"]]

    def _ajustar(self, horas, correo="admin@example.com", dia=None, user="ing", pid="p_h1"):
        return self.client.put("/api/v1/progress/workload/override", headers=self.login(correo),
                               json={"user_id": user, "project_id": pid, "day": (dia or self.lunes).isoformat(), "hours": horas})

    def test_1_dos_proyectos_se_reparten_las_8_horas_sin_escribir_nada(self):
        s = self._semana()
        self.assertEqual(Decimal(str(s["hours"])), Decimal(8 * len(habiles(self.lunes))))
        self.assertEqual(self._horas(s, "p_h1"), por_dia(self.lunes, "4"))
        self.assertEqual(self._horas(s, "p_h2"), por_dia(self.lunes, "4"))

    def test_2_el_ajuste_manual_manda_y_se_puede_quitar(self):
        self.assertEqual(habiles(self.lunes)[0], self.lunes, "la prueba necesita un lunes laborable")
        r = self._ajustar(6)
        self.assertEqual(r.status_code, 204, r.text)
        s = self._semana()
        self.assertEqual(self._horas(s, "p_h1")[0], Decimal("6"))
        self.assertEqual(self._horas(s, "p_h2")[0], Decimal("2"))
        self.assertTrue(next(p for p in s["projects"] if p["project_id"] == "p_h1")["days"][0]["manual"])
        self.assertEqual(self._ajustar(7).status_code, 204)  # reescribir el mismo día
        self.assertEqual(self._horas(self._semana(), "p_h1")[0], Decimal("7"))
        self.assertEqual(self._ajustar(None).status_code, 204)
        self.assertEqual(self._horas(self._semana(), "p_h1")[0], Decimal("4"))

    def test_3_validaciones_y_permisos_del_ajuste(self):
        from datetime import timedelta
        self.assertEqual(self._ajustar(5, correo="ing@example.com").status_code, 403)
        self.assertEqual(self._ajustar(5, correo="cliente@example.com").status_code, 403)
        self.assertEqual(self._ajustar(25).status_code, 422)
        self.assertEqual(self._ajustar(5, dia=self.lunes + timedelta(days=5)).status_code, 400)  # sábado
        self.assertEqual(self._ajustar(5, user="cli").status_code, 400)
        self.assertEqual(self._ajustar(5, pid="no-existe").status_code, 404)

    def test_4_marcar_todo_como_hecho_libera_las_horas_del_proyecto(self):
        h = self._admin()
        self.client.post("/api/v1/projects/p_h2/progress/activate", headers=h)
        for it in self.client.get("/api/v1/projects/p_h2/progress", headers=h).json()["items"]:
            if it["is_leaf"]:
                self.client.patch(f"/api/v1/progress/items/{it['id']}/percent", headers=h, json={"percent": 100})
        s = self._semana()
        self.assertEqual(self._horas(s, "p_h1"), por_dia(self.lunes, "8"))
        self.assertEqual(self._horas(s, "p_h2"), [])

    def test_5_borrar_un_proyecto_con_horas_manuales_no_falla(self):
        self.assertEqual(self._ajustar(3, pid="p_h2").status_code, 204)
        r = self.client.delete("/api/v1/projects/p_h2", headers=self._admin())
        self.assertEqual(r.status_code, 204, r.text)
        self.assertEqual(self.sql("SELECT count(*) FROM workload_overrides WHERE project_id = 'p_h2'")[0][0], 0)


class ChecklistMovesStatusTest(PgCase):
    """Marcar etapas mueve el estado: la primera pasa a En curso; completar el checklist, a Terminado."""

    def _preparar(self, pid, code, status="PENDING_ADVANCE"):
        from unittest import mock
        h = self.login("admin@example.com")
        self.make_project(pid, code, status=status)
        self.sql("UPDATE projects SET assigned_engineer_id = 'ing' WHERE id = :p", p=pid)
        self.client.post(f"/api/v1/projects/{pid}/progress/activate", headers=h)
        items = self.client.get(f"/api/v1/projects/{pid}/progress", headers=h).json()["items"]
        return [i["id"] for i in items if i["is_leaf"]]

    def _marcar(self, item, percent=100, correo="ing@example.com"):
        from unittest import mock
        with mock.patch("core.email.fire") as fire:
            r = self.client.patch(f"/api/v1/progress/items/{item}/percent", headers=self.login(correo), json={"percent": percent})
        self.assertEqual(r.status_code, 200, r.text)
        return fire

    def _estado(self, pid):
        return self.sql("SELECT status FROM projects WHERE id = :p", p=pid)[0][0]

    def test_la_primera_etapa_marcada_pasa_el_proyecto_a_en_curso(self):
        hojas = self._preparar("p_c1x", "SD4A-2026-190")
        self.assertEqual(self._estado("p_c1x"), "PENDING_ADVANCE")
        self._marcar(hojas[0])
        self.assertEqual(self._estado("p_c1x"), "IN_PROGRESS")
        self._marcar(hojas[0], 0)
        self.assertEqual(self._estado("p_c1x"), "IN_PROGRESS")  # el trabajo ya empezó

    def test_desmarcar_una_etapa_reabre_el_proyecto(self):
        hojas = self._preparar("p_c3x", "SD4A-2026-192")
        for i in hojas:
            self._marcar(i)
        self._marcar(hojas[-1], 0)
        self.assertEqual(self._estado("p_c3x"), "IN_PROGRESS")

    def test_completo_y_pagado_pasa_directo_a_entregado(self):
        hojas = self._preparar("p_c4x", "SD4A-2026-193", status="IN_PROGRESS")
        self.sql("INSERT INTO payments (id, project_id, user_id, amount, type, status, created_at, updated_at) "
                 "VALUES ('pay_c4', 'p_c4x', 'cli', 1000000, 'FINAL', 'CONFIRMED', now(), now())")
        for i in hojas:
            self._marcar(i, correo="admin@example.com")
        self.assertEqual(self._estado("p_c4x"), "DELIVERED")

    def test_un_terminado_a_mano_no_se_reabre_por_marcar_otra_etapa(self):
        hojas = self._preparar("p_c5x", "SD4A-2026-194", status="IN_PROGRESS")
        self.sql("UPDATE projects SET status = 'FINISHED' WHERE id = 'p_c5x'")
        self._marcar(hojas[0], correo="admin@example.com")
        self.assertEqual(self._estado("p_c5x"), "FINISHED")

    def test_la_casilla_del_administrador_en_la_pestana_tambien_mueve_el_estado(self):
        hojas = self._preparar("p_c6x", "SD4A-2026-195")
        r = self.client.patch(f"/api/v1/projects/p_c6x/progress/items/{hojas[0]}", headers=self.login("admin@example.com"), json={"percent": 100})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self._estado("p_c6x"), "IN_PROGRESS")


class OneEngineerPerProjectTest(PgCase):
    """El ingeniero asignado responde por todo el proyecto; no hay responsable por ítem."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from models.user import User
        from core.security import hash_password
        from tests.pg_base import PASSWORD

        async def go(s):
            s.add(User(id="ing2", email="ing2@example.com", name="Otro Ingeniero", password_hash=hash_password(PASSWORD), role="ENGINEER"))
        cls.with_session(go)

    def test_el_checklist_no_expone_responsables_y_la_ruta_de_asignarlos_no_existe(self):
        h = self.login("admin@example.com")
        self.client.post("/api/v1/projects/p1/progress/activate", headers=h)
        items = self.client.get("/api/v1/projects/p1/progress", headers=h).json()["items"]
        self.assertNotIn("responsible_id", items[0])
        self.assertIn(self.client.post("/api/v1/projects/p1/progress/assign-engineer", headers=h).status_code, (404, 405))

    def test_un_responsable_antiguo_en_la_base_no_manda_sobre_el_ingeniero_del_proyecto(self):
        h = self.login("admin@example.com")
        self.make_project("p_o1", "SD4A-2026-200")
        self.sql("UPDATE projects SET assigned_engineer_id = 'ing' WHERE id = 'p_o1'")
        self.client.post("/api/v1/projects/p_o1/progress/activate", headers=h)
        self.sql("UPDATE project_progress_items SET responsible_id = 'ing2' WHERE project_id = 'p_o1'")
        item = self.sql("SELECT id FROM project_progress_items WHERE project_id = 'p_o1' AND name = 'Memorias'")[0][0]
        url = f"/api/v1/progress/items/{item}/percent"
        self.assertEqual(self.client.patch(url, headers=self.login("ing2@example.com"), json={"percent": 100}).status_code, 403)
        mios = [x["item_id"] for x in self.client.get("/api/v1/progress/mine", headers=self.login("ing@example.com")).json()]
        self.assertIn(item, mios)
        self.assertEqual(self.client.patch(url, headers=self.login("ing@example.com"), json={"percent": 100}).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/projects/p_o1", headers=self.login("ing2@example.com")).status_code, 403)


class ClientNotificationsTest(PgCase):
    """Al cliente solo se le avisa del avance cuando el checklist queda 100 % completo."""

    def _admin(self):
        return self.login("admin@example.com")

    def _correos(self, accion):
        """Ejecuta `accion` y devuelve los nombres de los correos que el sistema intentó enviar."""
        from unittest import mock
        with mock.patch("core.email.fire") as fire:
            r = accion()
        self.assertLess(r.status_code, 300, r.text)
        nombres = []
        for call in fire.call_args_list:
            coro = call.args[0]
            nombres.append(coro.cr_code.co_name)
            coro.close()
        return nombres

    def _preparar(self, pid, code):
        self.make_project(pid, code)
        self.sql("UPDATE projects SET assigned_engineer_id = 'ing' WHERE id = :p", p=pid)
        h = self._admin()
        self.client.post(f"/api/v1/projects/{pid}/progress/activate", headers=h)
        return {i["name"]: i["id"] for i in self.client.get(f"/api/v1/projects/{pid}/progress", headers=h).json()["items"] if i["is_leaf"]}

    def _marcar(self, item, percent=100):
        h = self.login("ing@example.com")
        return self._correos(lambda: self.client.patch(f"/api/v1/progress/items/{item}/percent", headers=h, json={"percent": percent}))

    def _cambio(self, pid):
        h = self._admin()
        return self._correos(lambda: self.client.post(f"/api/v1/projects/{pid}/changes", headers=h,
                                                      json={"description": "Se agregó un piso", "responsible": "CLIENT", "amount": 100000}))

    def test_editar_el_proyecto_cambiar_el_estado_a_mano_o_registrar_un_cambio_no_envia_correo(self):
        self.make_project("p_n1", "SD4A-2026-210")
        h = self._admin()
        url = "/api/v1/projects/p_n1"
        self.assertEqual(self._correos(lambda: self.client.patch(url, headers=h, json={"estimated_date": "2026-12-30T00:00:00Z", "total_value": 1500000})), [])
        self.assertEqual(self._correos(lambda: self.client.patch(url, headers=h, json={"status": "FINISHED"})), [])
        self.assertEqual(self._correos(lambda: self.client.patch(url, headers=h, json={"status": "IN_PROGRESS"})), [])
        self.assertEqual(self._cambio("p_n1"), [])

    def test_solo_la_ultima_etapa_avisa_y_no_se_repite(self):
        ids = list(self._preparar("p_n2", "SD4A-2026-211").values())
        enviados = [self._marcar(i) for i in ids]
        self.assertEqual(enviados, [[]] * 5 + [["send_project_completed"]])
        self.assertEqual(self.sql("SELECT status FROM projects WHERE id = 'p_n2'")[0][0], "FINISHED")
        self.assertEqual(self._marcar(ids[-1], 0), [])
        self.assertEqual(self._marcar(ids[-1]), [])  # marcar y desmarcar no vuelve a escribirle

    def test_tras_un_cambio_nuevo_completar_otra_vez_vuelve_a_avisar(self):
        ids = list(self._preparar("p_n3", "SD4A-2026-212").values())
        for i in ids:
            self._marcar(i)
        self._cambio("p_n3")
        self._marcar(ids[0], 0)
        self.assertEqual(self._marcar(ids[0]), ["send_project_completed"])

    def test_completar_un_checklist_de_un_proyecto_terminado_a_mano_tambien_avisa(self):
        ids = list(self._preparar("p_n4", "SD4A-2026-213").values())
        self.sql("UPDATE projects SET status = 'FINISHED' WHERE id = 'p_n4'")
        enviados = [self._marcar(i) for i in ids]
        self.assertEqual(enviados[-1], ["send_project_completed"])

    def test_desactivar_la_ultima_etapa_pendiente_tambien_termina_el_proyecto(self):
        ids = self._preparar("p_n5", "SD4A-2026-214")
        for nombre, i in ids.items():
            if nombre != "Cantidades":
                self._marcar(i)
        h = self._admin()
        enviados = self._correos(lambda: self.client.patch(f"/api/v1/projects/p_n5/progress/items/{ids['Cantidades']}",
                                                           headers=h, json={"active": False}))
        self.assertEqual(enviados, ["send_project_completed"])
        self.assertEqual(self.sql("SELECT status FROM projects WHERE id = 'p_n5'")[0][0], "FINISHED")


class FullFlowTest(PgCase):
    """Recorrido completo: administrador, ingeniero y cliente, de la creación a la entrega."""

    def test_flujo_completo(self):
        from unittest import mock
        from datetime import date, timedelta
        c = self.client
        admin = self.login("admin@example.com")
        correos = []

        def anotar(coro, *a, **k):
            correos.append(coro.cr_code.co_name)
            coro.close()

        with mock.patch("core.email.fire", side_effect=anotar):
            # 1. el administrador crea las cuentas del ingeniero y del cliente
            ing = c.post("/api/v1/users", headers=admin, json={"name": "Ana Ingeniera", "email": "ana@example.com",
                                                              "password": "Clave-segura-1", "role": "ENGINEER"})
            cli = c.post("/api/v1/users", headers=admin, json={"name": "Carlos Cliente", "email": "carlos@example.com",
                                                              "password": "Clave-segura-1", "role": "CLIENT"})
            self.assertEqual((ing.status_code, cli.status_code), (201, 201), ing.text + cli.text)
            lunes = date.today() - timedelta(days=date.today().weekday()) + timedelta(days=7)
            # 2. crea el proyecto con ingeniero y fechas
            p = c.post("/api/v1/projects", headers=admin, json={
                "name": "Edificio de prueba", "client_id": cli.json()["id"], "total_value": 2000000, "advance_percent": 40,
                "assigned_engineer_id": ing.json()["id"], "start_date": f"{lunes}T00:00:00Z",
                "estimated_date": f"{lunes + timedelta(days=4)}T00:00:00Z"})
            self.assertEqual(p.status_code, 201, p.text)
            pid = p.json()["id"]
            self.assertEqual((p.json()["status"], p.json()["progress"]), ("PENDING_ADVANCE", 0))
            # 3. la carga del ingeniero se llena sola: 40 h esa semana
            carga = c.get("/api/v1/progress/workload", headers=admin).json()
            eng = next(e for e in carga["engineers"] if e["user_id"] == ing.json()["id"])
            semana = next(w for w in eng["weeks"] if w["week_start"] == lunes.isoformat())
            self.assertEqual(Decimal(str(semana["hours"])), Decimal(8 * len(habiles(lunes))))

            def entrar(email):
                r = c.post("/api/v1/auth/login", json={"email": email, "password": "Clave-segura-1"})
                self.assertEqual(r.status_code, 200, r.text)
                return {"Authorization": "Bearer " + r.json()["access_token"]}

            h_ing, h_cli = entrar("ana@example.com"), entrar("carlos@example.com")
            # 4. el ingeniero ve solo su proyecto, consulta el checklist y marca la primera etapa
            self.assertEqual([x["id"] for x in c.get("/api/v1/projects", headers=h_ing).json()], [pid])
            self.assertEqual(c.get(f"/api/v1/projects/{pid}/progress", headers=h_ing).status_code, 200)
            mios = c.get("/api/v1/progress/mine", headers=h_ing).json()
            self.assertEqual(len(mios), 6)
            correos.clear()
            r = c.patch(f"/api/v1/progress/items/{mios[0]['item_id']}/percent", headers=h_ing, json={"percent": 100})
            self.assertEqual(r.status_code, 200, r.text)
            visto = c.get(f"/api/v1/projects/{pid}", headers=h_cli).json()
            self.assertEqual((visto["status"], visto["progress"]), ("IN_PROGRESS", 25))
            # 5. el ingeniero registra un cambio a cargo del cliente: suma al valor, sin correo
            r = c.post(f"/api/v1/projects/{pid}/changes", headers=h_ing,
                       json={"description": "Se agregó una escalera", "responsible": "CLIENT", "amount": 500000})
            self.assertEqual(r.status_code, 201, r.text)
            visto = c.get(f"/api/v1/projects/{pid}", headers=h_cli).json()
            self.assertEqual(Decimal(visto["total_value"]), Decimal("2500000"))
            self.assertEqual(len(c.get(f"/api/v1/projects/{pid}/changes", headers=h_cli).json()), 1)
            self.assertEqual(correos, [])
            # 6. el cliente no ve el checklist ni la carga
            for url in (f"/api/v1/projects/{pid}/progress", "/api/v1/progress/mine", "/api/v1/progress/workload"):
                self.assertEqual(c.get(url, headers=h_cli).status_code, 403, url)
            # 7. el ingeniero completa: Terminado y un único aviso al cliente
            for it in mios[1:]:
                c.patch(f"/api/v1/progress/items/{it['item_id']}/percent", headers=h_ing, json={"percent": 100})
            self.assertEqual(correos, ["send_project_completed"])
            visto = c.get(f"/api/v1/projects/{pid}", headers=h_cli).json()
            self.assertEqual((visto["status"], visto["progress"], visto["fully_paid"]), ("FINISHED", 100, False))
            carga = c.get("/api/v1/progress/workload", headers=admin).json()
            eng = next(e for e in carga["engineers"] if e["user_id"] == ing.json()["id"])
            self.assertEqual(sum(Decimal(str(w["hours"])) for w in eng["weeks"]), Decimal("0"))
            # 8. el cliente paga y el administrador confirma: Pago total y Entregado
            pago = c.post("/api/v1/payments", headers=admin, json={"project_id": pid, "type": "FINAL", "amount": 2500000})
            self.assertEqual(pago.status_code, 201, pago.text)
            r = c.post(f"/api/v1/payments/{pago.json()['id']}/confirm", headers=admin)
            self.assertEqual(r.status_code, 200, r.text)
            visto = c.get(f"/api/v1/projects/{pid}", headers=h_cli).json()
            self.assertEqual((visto["status"], visto["fully_paid"]), ("DELIVERED", True))
            for url in (f"/api/v1/files/project/{pid}", f"/api/v1/deliverables/project/{pid}", f"/api/v1/payments/project/{pid}"):
                self.assertEqual(c.get(url, headers=h_cli).status_code, 200, url)


class ReceivablesTest(PgCase):
    """Cartera: solo administrador; la fecha de terminado se guarda sola."""

    def _admin(self):
        return self.login("admin@example.com")

    def _cartera(self):
        r = self.client.get("/api/v1/payments/receivables", headers=self._admin())
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_solo_la_ve_el_administrador(self):
        for correo in ("ing@example.com", "cliente@example.com"):
            self.assertEqual(self.client.get("/api/v1/payments/receivables", headers=self.login(correo)).status_code, 403, correo)

    def test_terminar_guarda_la_fecha_y_el_saldo_pasa_a_ser_exigible(self):
        self.make_project("p_r1", "SD4A-2026-220", status="IN_PROGRESS")
        r = self.client.patch("/api/v1/projects/p_r1", headers=self._admin(), json={"status": "FINISHED"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIsNotNone(self.sql("SELECT finished_at FROM projects WHERE id = 'p_r1'")[0][0])
        fila = next(x for x in self._cartera()["rows"] if x["project_id"] == "p_r1")
        self.assertEqual((fila["concept"], Decimal(fila["amount"]), fila["days"], fila["approx"]), ("Saldo", Decimal("1000000"), 0, False))
        self.assertEqual(fila["client_name"], "Client")
        self.client.patch("/api/v1/projects/p_r1", headers=self._admin(), json={"status": "IN_PROGRESS"})
        self.assertIsNone(self.sql("SELECT finished_at FROM projects WHERE id = 'p_r1'")[0][0])

    def test_un_terminado_sin_fecha_guardada_usa_la_ultima_modificacion_y_lo_avisa(self):
        self.make_project("p_r2", "SD4A-2026-221", status="IN_PROGRESS")
        self.sql("UPDATE projects SET status = 'FINISHED', updated_at = now() - interval '40 days' WHERE id = 'p_r2'")
        fila = next(x for x in self._cartera()["rows"] if x["project_id"] == "p_r2")
        self.assertTrue(fila["approx"])
        self.assertIn(fila["days"], (39, 40))
        self.assertEqual(fila["level"], "red")

    def test_los_totales_suman_las_filas_y_descuentan_lo_pagado(self):
        self.make_project("p_r3", "SD4A-2026-222", status="PENDING_ADVANCE")
        self.sql("INSERT INTO payments (id, project_id, user_id, amount, type, status, created_at, updated_at) "
                 "VALUES ('pay_r3', 'p_r3', 'cli', 100000, 'ADVANCE', 'CONFIRMED', now(), now())")
        c = self._cartera()
        fila = next(x for x in c["rows"] if x["project_id"] == "p_r3")
        self.assertEqual(Decimal(fila["amount"]), Decimal("200000"))  # anticipo 30 % de 1.000.000 menos 100.000
        self.assertEqual(Decimal(c["due"]), sum(Decimal(x["amount"]) for x in c["rows"]))
        self.assertEqual(Decimal(c["due"]), Decimal(c["advance_due"]) + Decimal(c["balance_due"]))
        self.assertEqual(Decimal(c["clients"][0]["due"]), Decimal(c["due"]))


class MonthCalendarTest(PgCase):
    """Calendario mensual por persona."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.sql("UPDATE projects SET assigned_engineer_id = 'ing', start_date = '2026-12-07 00:00+00', "
                "estimated_date = '2026-12-11 00:00+00' WHERE id = 'p1'")

    def _mes(self, mes="2026-12", correo="admin@example.com"):
        return self.client.get(f"/api/v1/progress/workload/month?month={mes}", headers=self.login(correo))

    def test_devuelve_los_dias_habiles_del_mes_con_festivos_y_detalle_por_proyecto(self):
        r = self._mes()
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        dias = {d["date"]: d["holiday"] for d in body["days"]}
        self.assertEqual((len(dias), min(dias), max(dias)), (23, "2026-12-01", "2026-12-31"))
        self.assertEqual(dias["2026-12-08"], "Inmaculada Concepción")
        eng = next(e for e in body["engineers"] if e["user_id"] == "ing")
        celdas = {c["date"]: c for c in eng["days"]}
        self.assertEqual(Decimal(str(celdas["2026-12-07"]["hours"])), Decimal("8"))
        self.assertEqual(celdas["2026-12-07"]["projects"][0]["code"], "SD4A-2026-001")
        self.assertEqual(Decimal(str(celdas["2026-12-08"]["hours"])), Decimal("0"))
        # 23 días hábiles menos 2 festivos = 21 días × 8 h; programadas 4 días (7, 9, 10 y 11)
        self.assertEqual(Decimal(str(eng["capacity"])), Decimal("168"))
        self.assertEqual(Decimal(str(eng["scheduled"])), Decimal("32"))
        self.assertEqual(Decimal(str(eng["free"])), Decimal("136"))

    def test_solo_el_administrador_y_el_mes_debe_ser_valido(self):
        self.assertEqual(self._mes(correo="ing@example.com").status_code, 403)
        self.assertEqual(self._mes(correo="cliente@example.com").status_code, 403)
        for malo in ("2026-13", "hola", "1990-01"):
            self.assertEqual(self._mes(malo).status_code, 422, malo)


class WeeklySummaryTest(PgCase):
    """Resumen semanal del ingeniero."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from datetime import datetime, timedelta
        from zoneinfo import ZoneInfo
        from models.user import User
        from core.security import hash_password
        from tests.pg_base import PASSWORD

        async def go(s):
            s.add(User(id="ing2", email="ing2@example.com", name="ing2", password_hash=hash_password(PASSWORD), role="ENGINEER"))
        cls.with_session(go)
        today = datetime.now(ZoneInfo("America/Bogota")).date()
        cls.lunes = today - timedelta(days=today.weekday())
        admin = cls.login("admin@example.com")
        for pid, code, who in (("p_w1", "SD4A-2026-200", "ing"), ("p_w2", "SD4A-2026-201", "ing2")):
            cls.make_project(pid, code)
            cls.sql("UPDATE projects SET assigned_engineer_id = :u WHERE id = :p", u=who, p=pid)
            cls.client.post(f"/api/v1/projects/{pid}/progress/activate", headers=admin)
        items = cls.client.get("/api/v1/projects/p_w1/progress", headers=admin).json()["items"]
        cls.hojas = [i["id"] for i in items if i["is_leaf"]]

    def _resumen(self, correo="ing@example.com", query=""):
        return self.client.get("/api/v1/progress/summary" + query, headers=self.login(correo))

    def test_1_el_ingeniero_ve_solo_sus_proyectos_con_sus_pendientes_y_sin_valores(self):
        r = self._resumen()
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(body["week_start"], self.lunes.isoformat())
        self.assertEqual([p["project_id"] for p in body["projects"]], ["p_w1"])  # sin fecha de entrega: sale igual
        self.assertEqual({i["item_id"] for i in body["projects"][0]["items"]}, set(self.hojas))
        self.assertEqual(body["pending_count"], len(self.hojas))
        self.assertNotIn("total_value", r.text)

    def test_2_permisos(self):
        self.assertEqual(self._resumen(query="?user_id=ing2").status_code, 403)
        self.assertEqual(self._resumen("cliente@example.com").status_code, 403)
        self.assertEqual(self._resumen("admin@example.com").status_code, 400)
        self.assertEqual(self._resumen("admin@example.com", "?user_id=cli").status_code, 404)
        r = self._resumen("admin@example.com", "?user_id=ing2")
        self.assertEqual([p["project_id"] for p in r.json()["projects"]], ["p_w2"])

    def test_3_la_semana_pasada_cuenta_lo_que_marco_y_sus_cambios(self):
        from unittest import mock
        h = self.login("ing@example.com")
        with mock.patch("core.email.fire"):
            for item in self.hojas[:3]:
                self.assertEqual(self.client.patch(f"/api/v1/progress/items/{item}/percent", headers=h,
                                                   json={"percent": 100}).status_code, 200)
            self.client.patch(f"/api/v1/progress/items/{self.hojas[2]}/percent", headers=h, json={"percent": 0})  # se arrepintió
            self.assertEqual(self.client.post("/api/v1/projects/p_w1/changes", headers=h, json={
                "description": "Se agregó un piso", "responsible": "SD4A", "amount": 0}).status_code, 201)
        # lo de hoy no es de la semana pasada
        self.assertEqual(self._resumen().json()["last_week"]["items"], [])
        from datetime import datetime, timedelta
        martes = datetime(self.lunes.year, self.lunes.month, self.lunes.day, 15) - timedelta(days=6)
        self.sql("UPDATE project_progress_history SET created_at = :t WHERE project_id = 'p_w1'", t=martes)
        self.sql("UPDATE project_changes SET created_at = :t WHERE project_id = 'p_w1'", t=martes)
        ultima = self._resumen().json()["last_week"]
        self.assertEqual(len(ultima["items"]), 2)
        self.assertEqual(ultima["items"][0]["project_code"], "SD4A-2026-200")
        self.assertEqual(ultima["items"][0]["project_name"], "Proyecto p_w1")
        self.assertEqual(ultima["changes"][0]["project_name"], "Proyecto p_w1")
        self.assertEqual([c["description"] for c in ultima["changes"]], ["Se agregó un piso"])


class WorkloadExportTest(PgCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        admin = cls.login("admin@example.com")
        cls.make_project("p_x1", "SD4A-2026-300")
        cls.sql("UPDATE projects SET assigned_engineer_id = 'ing', start_date = '2020-01-01', "
                "estimated_date = '2020-02-01' WHERE id = 'p_x1'")
        cls.client.post("/api/v1/projects/p_x1/progress/activate", headers=admin)

    def test_la_alerta_de_vencidos_trae_proyecto_ingeniero_y_atraso(self):
        r = self.client.get("/api/v1/progress/workload", headers=self.login("admin@example.com"))
        fila = next(o for o in r.json()["alerts"]["overdue_projects"] if o["project_code"] == "SD4A-2026-300")
        self.assertEqual(fila["project_name"], "Proyecto p_x1")
        self.assertEqual(fila["engineer"], "Engineer")
        self.assertGreater(fila["days_late"], 1000)
        self.assertEqual(fila["pending_count"], 6)

    def test_el_excel_lo_baja_solo_el_administrador(self):
        from io import BytesIO
        from openpyxl import load_workbook
        for correo in ("ing@example.com", "cliente@example.com"):
            self.assertEqual(self.client.get("/api/v1/progress/workload/download",
                                             headers=self.login(correo)).status_code, 403)
        r = self.client.get("/api/v1/progress/workload/download", headers=self.login("admin@example.com"))
        self.assertEqual(r.status_code, 200, r.text[:300])
        self.assertIn(".xlsx", r.headers["content-disposition"])
        libro = load_workbook(BytesIO(r.content))
        self.assertEqual(libro.sheetnames, ["Proyectos", "Carga semanal", "Horas por proyecto", "Pendientes"])
        pendientes = [f for f in libro["Pendientes"].iter_rows(min_row=2, values_only=True) if f[1] == "SD4A-2026-300"]
        self.assertEqual(len(pendientes), 6)
        proyecto = next(f for f in libro["Proyectos"].iter_rows(min_row=2, values_only=True) if f[1] == "SD4A-2026-300")
        self.assertEqual(proyecto[2:5], ("Client", "Engineer", "En curso"))


if __name__ == "__main__":
    unittest.main()
