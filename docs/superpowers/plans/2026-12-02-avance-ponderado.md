# Avance ponderado + carga por ingeniero — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Medir el avance real de cada proyecto con un checklist ponderado y mostrar la carga por ingeniero, dentro del portal.

**Architecture:** Cálculo y reparto de carga como funciones puras (`core/progress_calc.py`, `core/workload.py`) probadas aparte; tablas nuevas con migración inline idempotente; servicio `core/progress_service.py` que copia la plantilla, recalcula y audita; endpoints nuevos por rol; el cliente solo recibe `progress` entero a través del proyecto.

**Tech Stack:** FastAPI + SQLAlchemy async + PostgreSQL (psycopg3), `unittest` (sin pytest), Next.js 15 + TypeScript + Tailwind, `lucide-react`.

**Spec:** `docs/superpowers/specs/2026-12-02-avance-ponderado-design.md` (leerlo antes de empezar; manda sobre este plan).

## Global Constraints

- Rama de trabajo: `avance-ponderado` (ya existe, con el diseño). No tocar `main` hasta el cierre.
- Pesos base **25 / 50 / 20 / 5**; subfases de Planos **30 / 40 / 30**; nombres exactos: "Modelo de análisis", "Planos" (con "Geometría", "Despieces", "Conectores"), "Memorias", "Cantidades".
- Cada nivel activo debe sumar **100**; solo `PUT .../weights` lo exige; agregar/desactivar permite el desbalance y marca `weights_ok = false`.
- `percent` es entero 0–100 y solo las **hojas** lo guardan; el de una fase con subfases activas se deriva.
- Ítem nuevo: peso 0. Capacidad por defecto: **40 h** semanales. Semáforo: verde < 80 %, ámbar 80–100 %, rojo > 100 %. Avance atrasado: > **15** puntos por debajo del tiempo transcurrido. Días hábiles lunes–viernes, semana lunes–domingo, "hoy" en `America/Bogota`.
- Responsable de ítem = usuario activo con rol `ENGINEER` (no administradores).
- Nada se borra: ítems se desactivan; `project_progress_history` solo recibe inserciones. FK de usuario en historial y responsable: `ON DELETE SET NULL`.
- El cliente jamás recibe desglose, horas, responsables ni historial: todo endpoint de avance → 403 para `CLIENT`; los cambios de ítems **no** se escriben en `activity_logs`; `GET /activity/project/{id}` filtra acciones `PROGRESS_%`.
- Migraciones: modelos en `apps/api/models/` + `CREATE TABLE IF NOT EXISTS` en el lifespan de `apps/api/main.py` (sin Alembic). No usar `schema.prisma`.
- Textos de interfaz en español; errores con `apiErrorMessage`; modales con `useDialog`; borrados/desactivaciones con `ConfirmDeleteModal` solo donde ya aplica el patrón de 3 pasos.
- Pruebas: `unittest` desde `apps/api` con `venv/Scripts/python.exe -m unittest discover -s tests`. Commits con el trailer `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **Responsable que deja de ser válido** (usuario desactivado o cambiado de rol): sus ítems cuentan como "sin responsable" en las alertas y no cargan a nadie. → test en Task 6.
2. **% editado sobre una fase con subfases activas** (no hoja): debe rechazarse con 400, nunca guardarse. → test en Task 4.
3. **Ítem con horas 0, % 100 o fecha en fin de semana/pasada:** no divide por cero, no genera carga negativa; fecha sin días hábiles → semana actual. → tests en Task 5.
4. **Eliminar un proyecto o un usuario** con checklist/historial: no falla por llaves foráneas y el historial conserva las filas con `user_id` nulo. → tests en Task 2 (proyecto) y Task 6 (usuario). Borrar un proyecto elimina también su historial (el borrado de proyectos ya es físico hoy).
5. **Dos cambios seguidos sobre el mismo proyecto** (porcentaje y luego pesos): el total guardado siempre coincide con recalcular desde cero; el recálculo bloquea la fila del proyecto. → test en Task 4.

---

### Task 1: Cálculo del avance (función pura)

**Files:**
- Create: `apps/api/core/progress_calc.py`
- Test: `apps/api/tests/test_progress_calc.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class Node: id: str; parent_id: str | None; weight: Decimal; percent: int; active: bool`
  - `@dataclass(frozen=True) class ProgressResult: total: Decimal | None; percents: dict[str, Decimal]; weights_ok: dict[str | None, bool]` (`weights_ok` por `parent_id`; `None` = nivel superior; `total` es `None` si no hay fases activas).
  - `def compute(nodes: list[Node]) -> ProgressResult`
  - `def is_leaf(node_id: str, nodes: list[Node]) -> bool` (sin hijos activos)
  - `def display_progress(checklist_total: Decimal | None, status: str) -> int` (estado canónico Terminado/Entregado → 100; sin checklist → `core.project_status.progress_for(status)`; si no, redondeo half-up del total).

- [ ] **Step 1: Escribir las pruebas que fallan** en `test_progress_calc.py` con estos casos (valores exactos):
  - `test_plantilla_base_en_cero`: pesos 25/50/20/5, Planos con hijos 30/40/30, todo en 0 → `total == Decimal("0")`.
  - `test_ejemplo_del_spec`: Modelo 100, Planos hijos 100/50/0, Memorias 0, Cantidades 0 → Planos = `Decimal("50")` (30·100+40·50+30·0)/100 = 50; total = (25·100 + 50·50)/100 = `Decimal("50")`.
  - `test_fase_con_porcentaje_guardado_pero_con_hijos_se_ignora`: fase con `percent=90` y dos hijos activos al 0 → la fase vale 0.
  - `test_hijos_desactivados_la_fase_vuelve_a_ser_hoja_y_usa_su_porcentaje`.
  - `test_nivel_que_no_suma_100_normaliza_y_marca`: fases 30/30 al 100/0 → `total == Decimal("50")` y `weights_ok[None] is False`; nivel que suma 100 → `True`.
  - `test_inactivos_no_cuentan`.
  - `test_sin_fases_activas_total_none`.
  - `test_display_progress`: `display_progress(Decimal("49.5"), "IN_PROGRESS") == 50`; `display_progress(Decimal("70"), "FINISHED") == 100`; `display_progress(Decimal("70"), "DELIVERED") == 100`; `display_progress(None, "IN_PROGRESS") == 50`; `display_progress(None, "PENDING_ADVANCE") == 0`.
- [ ] **Step 2: Ejecutar** `venv/Scripts/python.exe -m unittest tests.test_progress_calc -v` → FALLA (módulo inexistente).
- [ ] **Step 3: Implementar** `progress_calc.py` con las firmas de arriba; un solo recorrido por padre; `Decimal` en todo; redondeo `ROUND_HALF_UP`.
- [ ] **Step 4: Ejecutar** las mismas pruebas → PASAN.
- [ ] **Step 5: Commit** `feat: calculo del avance ponderado (funcion pura)`.

---

### Task 2: Modelos, migración, plantilla base y servicio

**Files:**
- Create: `apps/api/models/progress.py`, `apps/api/core/progress_service.py`, `apps/api/tests/pg_base.py`, `apps/api/tests/test_progress_integration.py`
- Modify: `apps/api/models/project.py` (columna `progress_checklist`), `apps/api/main.py` (migración y siembra), `apps/api/requirements.txt` (agregar `tzdata>=2024.1`)

**Interfaces:**
- Produces (modelos en `models/progress.py`): `ProgressTemplateItem`, `ProjectProgressItem`, `ProjectProgressHistory`, `EngineerCapacity` con las columnas del §5 del spec; `Project.progress_checklist: Numeric(5,2) | None`.
- Produces (`core/progress_service.py`):
  - `async def ensure_template_seeded(db: AsyncSession) -> None` (solo siembra si la tabla está vacía)
  - `async def copy_template_to_project(db, project_id: str) -> int` (devuelve ítems creados; 0 y sin cambios si la plantilla no tiene fases activas; copia solo activos conservando `parent_id` remapeado y orden)
  - `async def recalc_project(db, project_id: str) -> Decimal | None` (bloquea la fila del proyecto con `FOR UPDATE`, usa `progress_calc.compute`, guarda `projects.progress_checklist`)
  - `async def log_change(db, *, project_id, item_id, user_id, field: str, old, new) -> None` (inserta en historial; valores como texto)
- Produces (`tests/pg_base.py`): `class PgCase(unittest.TestCase)` que **se salta** si falta la variable `PORTAL_TEST_DATABASE_URL` y **se niega a correr** si el nombre de la base no termina en `_test`; en `setUpClass` recrea el esquema (`DROP SCHEMA public CASCADE; CREATE SCHEMA public`), crea tablas con `Base.metadata.create_all`, siembra usuarios (`admin@example.com` ADMIN, `ing@example.com` ENGINEER, `cliente@example.com` CLIENT) y un proyecto `p1` (cliente `cli`, estado `IN_PROGRESS`), levanta `TestClient(app)` con lifespan y expone `login(email) -> dict` (cabecera Bearer).

- [ ] **Step 1: Escribir la prueba que falla** en `test_progress_integration.py` (`class TemplateSeedTest(PgCase)`): tras el arranque la plantilla tiene 4 fases activas con pesos `[25, 50, 20, 5]`, Planos tiene 3 hijos `[30, 40, 30]` con los nombres exactos; arrancar de nuevo no duplica.
- [ ] **Step 2: Ejecutar** con `PORTAL_TEST_DATABASE_URL=postgresql://sd4a_user:sd4a_password@127.0.0.1:5433/sd4a_avance_test` (crear antes la base vacía con `docker exec sd4a_postgres psql -U sd4a_user -d postgres -c "CREATE DATABASE sd4a_avance_test"`) → FALLA.
- [ ] **Step 3: Implementar** modelos, migración inline (`CREATE TABLE IF NOT EXISTS` para las 4 tablas, `ALTER TABLE projects ADD COLUMN IF NOT EXISTS progress_checklist NUMERIC(5,2)`, índices por `project_id`, `responsible_id`, `(project_id, item_id)` en historial) y llamada a `ensure_template_seeded` dentro del lifespan; `delete_project` (en `projects.py`) borra también `project_progress_history` e ítems del proyecto antes del proyecto.
- [ ] **Step 4: Escribir y pasar** pruebas del servicio: `copy_template_to_project` crea 7 ítems (4 fases + 3 hijos), peso/orden/jerarquía correctos y `recalc_project` deja `progress_checklist == 0`; con plantilla vacía devuelve 0 y deja `progress_checklist` nulo; borrar el proyecto con checklist no falla (Review Focus 4).
- [ ] **Step 5: Commit** `feat: modelos, migracion y servicio del checklist de avance`.

---

### Task 3: El proyecto muestra el avance correcto y el cliente no filtra nada

**Files:**
- Modify: `apps/api/api/v1/endpoints/projects.py` (`_build_out`: `progress=display_progress(project.progress_checklist, project.status)`; `create_project` llama a `copy_template_to_project` y `recalc_project` tras crear el proyecto), `apps/api/api/v1/endpoints/activity.py` (`project_activity` excluye `ActivityLog.action.like("PROGRESS_%")` cuando el rol es `CLIENT`)
- Test: `apps/api/tests/test_progress_integration.py`

**Interfaces:**
- Consumes: `display_progress` (Task 1), `copy_template_to_project`/`recalc_project` (Task 2).
- Produces: `ProjectOut.progress` ya refleja el checklist; proyectos nuevos nacen con checklist activado.

- [ ] **Step 1: Escribir pruebas que fallan** (`class ProjectProgressTest(PgCase)`): (a) crear un proyecto por `POST /api/v1/projects` como admin → existen 7 ítems y `progress == 0`; (b) con `progress_checklist = 70` en un proyecto `IN_PROGRESS`, el cliente ve `progress == 70` y las claves de la respuesta del cliente son exactamente `ProjectOut.model_fields` (ninguna del checklist); (c) el mismo proyecto en `FINISHED` muestra `progress == 100`; (d) proyecto sin checklist `IN_PROGRESS` muestra 50; (e) una fila `activity_logs` con acción `PROGRESS_X` no aparece en `GET /activity/project/p1` del cliente.
- [ ] **Step 2: Ejecutar** → FALLAN.
- [ ] **Step 3: Implementar** los cambios de arriba.
- [ ] **Step 4: Ejecutar** toda la suite (`unittest discover`) → PASA, incluidas las pruebas anteriores (los dobles de prueba de `test_project_update_endpoint.py` y `test_changes.py` pueden necesitar `progress_checklist=None` en el proyecto falso; ajustarlos).
- [ ] **Step 5: Commit** `feat: el proyecto muestra el avance del checklist; el cliente no ve el desglose`.

---

### Task 4: Plantilla y checklist de proyecto (endpoints de administrador)

**Files:**
- Create: `apps/api/schemas/progress.py`, `apps/api/api/v1/endpoints/progress.py`
- Modify: `apps/api/api/v1/router.py` (registrar el router)
- Test: `apps/api/tests/test_progress_integration.py`

**Interfaces:**
- Produces (rutas, todas bajo `/api/v1`, solo `ADMIN`): `GET /progress/template`; `POST /progress/template/items`; `PATCH /progress/template/items/{id}`; `PUT /progress/template/weights`; `POST /projects/{id}/progress/activate`; `GET /projects/{id}/progress`; `POST /projects/{id}/progress/items`; `PATCH /projects/{id}/progress/items/{item_id}`; `PUT /projects/{id}/progress/weights`; `GET /projects/{id}/progress/history`.
- Esquemas: `WeightsUpdate(parent_id: str | None, weights: list[WeightEntry])`, `WeightEntry(id: str, weight: Decimal)`, `ItemPatch(name?, responsible_id?, estimated_hours?, target_date?, active?, percent?)` (`percent` 0–100, `estimated_hours` 0–9999.9), `ChecklistOut(items: list[ItemOut], total: Decimal | None, weights_ok: dict[str, bool])` (la clave del nivel superior se serializa como `"root"`; las demás son el `id` del padre), `ItemOut` con `percent` calculado y `is_leaf`.
- Reglas: `activate` → 409 si el estado no es Anticipo/En curso o ya está activo, 400 si la plantilla no tiene fases activas; `PUT weights` → 400 con "Los pesos de este nivel deben sumar 100 (suman X)" y exige cubrir exactamente los hermanos activos; `PATCH` con `percent` sobre una no-hoja → 400; `responsible_id` debe ser usuario activo `ENGINEER` o `null`; cada cambio llama a `log_change` y luego `recalc_project`; **ninguno escribe en `activity_logs`**.

- [ ] **Step 1: Escribir pruebas que fallan** (`class AdminChecklistTest(PgCase)`): activar `p1` crea los 7 ítems; activar dos veces → 409; activar un proyecto `FINISHED` → 409; `PUT weights` con pesos 20/50/20/5 → 400 y nada cambia; con 25/50/20/5 → 200; poner `percent=100` a "Modelo de análisis" → total guardado 25; `PATCH percent=40` sobre "Planos" (no hoja) → 400 (Review Focus 2); asignar responsable a un usuario `CLIENT` → 400; dos cambios seguidos (percent y luego pesos) dejan `projects.progress_checklist` igual a `compute()` desde cero (Review Focus 5); cada cambio crea una fila de historial con valor anterior/nuevo y ninguna en `activity_logs`; **ingeniero y cliente reciben 403 en cada ruta de esta lista**; el historial no tiene rutas de escritura (`PATCH`/`PUT`/`DELETE` sobre `.../progress/history` → 404 o 405).
- [ ] **Step 2: Ejecutar** → FALLAN.
- [ ] **Step 3: Implementar** esquemas y endpoints con los nombres de arriba, reutilizando `require_roles(Role.ADMIN)`.
- [ ] **Step 4: Ejecutar** la suite → PASA.
- [ ] **Step 5: Commit** `feat: endpoints de plantilla y checklist de proyecto (admin)`.

---

### Task 5: Carga por ingeniero (reparto de horas, función pura)

**Files:**
- Create: `apps/api/core/workload.py`
- Test: `apps/api/tests/test_workload.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class WorkItem: item_id: str; responsible_id: str | None; estimated_hours: Decimal | None; percent: int; target_date: date | None; project_code: str; project_status: str; project_start: date | None; project_end: date | None; progress: int`
  - `def business_days(start: date, end: date) -> list[date]` (lunes–viernes, ambos extremos incluidos; vacío si `end < start`)
  - `def week_start(d: date) -> date` (lunes)
  - `def level(hours: Decimal, capacity: Decimal) -> str` (`"green"`, `"amber"`, `"red"`; capacidad ≤ 0 → `"red"` si hay horas)
  - `def compute_workload(items: list[WorkItem], capacities: dict[str, Decimal], today: date, weeks: int = 6) -> WorkloadResult`
  - `WorkloadResult(engineers: list[EngineerLoad], alerts: Alerts)`; `EngineerLoad(user_id, weekly_capacity, weeks: list[WeekLoad(week_start, hours, level)], overdue_items: int)`; `Alerts(unassigned_projects: list[...], overdue_count: int, behind_schedule: list[...])`.

- [ ] **Step 1: Escribir pruebas que fallan** (`today = date(2026, 12, 2)`, miércoles): horas pendientes `10 h al 50 %` → 5 h; reparto de 5 h entre miércoles 2 y viernes 4 (3 días) → semana del 30/11 recibe 5 h; ítem con fecha el lunes 14/12 reparte entre días hábiles del 2 al 14 (9 días) y las horas se dividen entre las semanas por número de días; ítem **vencido** (fecha 25/11, `percent 20`) → sus horas pendientes van a la semana actual y `overdue_items == 1`; horas `0` o `None`, o `percent 100` → sin carga (Review Focus 3); fecha sábado 5/12 → días hábiles hasta esa fecha (2–4 dic) funcionan; fecha **hoy sábado** (`today = date(2026,12,5)`) sin días hábiles → semana actual; `level(Decimal("10"), Decimal("40")) == "green"`, `level(Decimal("31"), …) == "green"` (77,5 %), `level(Decimal("32"), …) == "amber"` (exactamente 80 %), `level(Decimal("40"), …) == "amber"` (exactamente 100 %), `level(Decimal("40.5"), …) == "red"`, `level(Decimal("1"), Decimal("0")) == "red"`; ítems sin responsable/horas/fecha aparecen en `unassigned_projects` **solo** si el proyecto está `IN_PROGRESS`; avance atrasado: inicio 1/11, entrega 31/12 (tiempo transcurrido ≈ 51 %), `progress=30` → alerta; `progress=40` → sin alerta (el umbral es 15 puntos); entrega ≤ inicio o sin fechas → sin alerta; hoy posterior a la entrega → tiempo 100 %.
- [ ] **Step 2: Ejecutar** `unittest tests.test_workload -v` → FALLA.
- [ ] **Step 3: Implementar** `workload.py`; reparto uniforme por día hábil y suma por semana; sin acceso a base de datos.
- [ ] **Step 4: Ejecutar** → PASA.
- [ ] **Step 5: Commit** `feat: calculo de carga por ingeniero (funcion pura)`.

---

### Task 6: Endpoints del ingeniero y de la carga del equipo

**Files:**
- Modify: `apps/api/api/v1/endpoints/progress.py`, `apps/api/api/v1/endpoints/users.py` (`PUT /users/{id}/capacity`), `apps/api/schemas/progress.py`
- Test: `apps/api/tests/test_progress_integration.py`

**Interfaces:**
- Consumes: `workload.compute_workload`, `progress_service.recalc_project`/`log_change`.
- Produces: `GET /progress/mine` (rol `ENGINEER`; solo ítems hoja activos de checklist donde `responsible_id == yo`; cada elemento: `item_id`, `project_code`, `project_name`, `path` ("Planos › Geometría"), `percent`, `estimated_hours`, `pending_hours`, `target_date`, `overdue`); `PATCH /progress/items/{item_id}/percent` (cuerpo `{percent: int 0..100}`; administrador o responsable del ítem; hoja activa; recalcula y audita); `GET /progress/workload?weeks=6` (solo `ADMIN`; usa `America/Bogota` para "hoy"); `PUT /users/{id}/capacity` (solo `ADMIN`; cuerpo `{weekly_hours: Decimal 1..80}`; el usuario destino debe ser `ENGINEER`).

- [ ] **Step 1: Escribir pruebas que fallan** (`class EngineerAndLoadTest(PgCase)`): el ingeniero con un ítem asignado lo ve en `/progress/mine` y no ve ítems de otro; `PATCH percent` ajeno → 403; propio → 200 con total recalculado e historial (`field="percent"`); percent 101 → 422; cliente → 403 en `/progress/mine`, `/progress/workload` y `PATCH percent`; `/progress/workload` solo ADMIN; usuario responsable **desactivado** deja de cargar y su ítem cuenta como "sin responsable" (Review Focus 1); capacidad: ADMIN fija 30 h a un ingeniero y se refleja en la carga; fijar capacidad a un cliente → 400; **eliminar un usuario** responsable (admin `DELETE /users/{id}`) no falla y deja `responsible_id` e historial `user_id` en nulo (Review Focus 4).
- [ ] **Step 2: Ejecutar** → FALLAN.
- [ ] **Step 3: Implementar** las rutas con los nombres de arriba; el servicio arma `WorkItem` desde ítems hoja activos de proyectos con checklist; "hoy" = `datetime.now(ZoneInfo("America/Bogota")).date()`.
- [ ] **Step 4: Ejecutar** la suite completa → PASA.
- [ ] **Step 5: Commit** `feat: endpoints del ingeniero y carga del equipo`.

---

### Task 7: Pestaña "Avance" del proyecto (administrador) y aviso al cliente

**Files:**
- Create: `apps/web/src/components/progress/ProgressTree.tsx` (árbol editable reutilizable: filas con peso, responsable, horas, fecha, %; aviso rojo si `weights_ok` es falso), `apps/web/src/components/progress/ProgressTab.tsx`, `apps/web/src/components/progress/ActivateProgressModal.tsx`
- Modify: `apps/web/src/components/projects/ProjectDetailClient.tsx` (para ADMIN: barra de pestañas "Resumen | Avance"; el resto del rol no cambia), `apps/web/src/types/project.ts` (tipos `ChecklistItem`, `Checklist`)

**Interfaces:**
- Consumes: rutas de Task 4 y la lista de ingenieros (`GET /users?role=ENGINEER&is_active=true&limit=200`).
- Produces: `ProgressTree` (props: `items`, `engineers`, `readOnlyFields?`, `onChange(itemId, patch)`, `onSaveWeights(parentId, weights)`), `ProgressTab({ projectId, status })`, `ActivateProgressModal({ projectCode, onClose, onActivated })`.

- [ ] **Step 1: Implementar** la pestaña: si el checklist no está activo y el estado es Anticipo/En curso, muestra "Activar avance" (el modal avisa: "El cliente verá el % del checklist desde este momento; carga el avance real enseguida"); si está activo, muestra el árbol, barras por fase y total, y un historial plegable (`GET .../history`); guardar pesos de un nivel con botón "Guardar pesos" que envía `PUT weights` y muestra el error del servidor.
- [ ] **Step 2: Texto del cliente:** en la tarjeta "Avance del proyecto" cambiar "Se actualiza solo según el estado del proyecto." por "Avance total del proyecto." solo para `role === "CLIENT"`.
- [ ] **Step 3: Verificar** `npx tsc --noEmit -p apps/web` sin errores.
- [ ] **Step 4: Verificar en el navegador** (API local contra la base `_test` sembrada, ver Task 11): activar, editar un % hoja, ver el total y la barra por fase; con pesos 20/50/20/5 aparece el aviso rojo.
- [ ] **Step 5: Commit** `feat: pestana Avance del proyecto (administrador)`.

---

### Task 8: Editor de plantilla

**Files:**
- Create: `apps/web/src/app/(dashboard)/admin/progress-template/page.tsx`
- Modify: `apps/web/src/components/layout/SidebarNav.tsx` (entrada "Plantilla de avance", `href: "/admin/progress-template"`, `roles: ["ADMIN"]`, `group: "admin"`)

**Interfaces:**
- Consumes: `ProgressTree` (Task 7) con rutas `/progress/template*` (Task 4).

- [ ] **Step 1: Implementar** la página (cliente) con el árbol de la plantilla: renombrar, reordenar, agregar fase/subfase, activar/desactivar, "Guardar pesos" por nivel; texto fijo: "Los cambios afectan solo a proyectos nuevos".
- [ ] **Step 2: Verificar** `tsc` y en el navegador que un cambio de pesos que no suma 100 muestra el error del servidor y no se guarda.
- [ ] **Step 3: Commit** `feat: editor de plantilla de avance`.

---

### Task 9: "Mis ítems" del ingeniero

**Files:**
- Create: `apps/web/src/app/(dashboard)/dashboard/my-items/page.tsx` (servidor: `redirect("/dashboard")` si el rol no es `ENGINEER`), `apps/web/src/components/progress/MyItems.tsx`
- Modify: `SidebarNav.tsx` (entrada "Mis ítems", `href: "/dashboard/my-items"`, `roles: ["ENGINEER"]`)

**Interfaces:**
- Consumes: `GET /progress/mine`, `PATCH /progress/items/{id}/percent` (Task 6).

- [ ] **Step 1: Implementar** `MyItems` agrupado por proyecto: control deslizante + campo numérico (0–100) que guarda al soltar/confirmar con `proxyFetch`; fecha objetivo, horas estimadas y pendientes de solo lectura; marca "Vencido" en rojo.
- [ ] **Step 2: Verificar** `tsc` y en el navegador como ingeniero: cambiar un % y recargar conserva el valor; no hay forma de editar fecha ni horas.
- [ ] **Step 3: Commit** `feat: Mis items del ingeniero`.

---

### Task 10: "Carga del equipo" (administrador)

**Files:**
- Create: `apps/web/src/app/(dashboard)/admin/workload/page.tsx`, `apps/web/src/components/progress/WorkloadBoard.tsx`
- Modify: `SidebarNav.tsx` (entrada "Carga del equipo", `href: "/admin/workload"`, `roles: ["ADMIN"]`, `group: "admin"`)

**Interfaces:**
- Consumes: `GET /progress/workload`, `PUT /users/{id}/capacity`.

- [ ] **Step 1: Implementar** una fila por ingeniero con capacidad editable (campo numérico, guarda con `PUT capacity`), barras por semana (6) coloreadas por `level`, contador de vencidos; debajo, paneles de alertas: proyectos con ítems sin responsable/horas/fecha (agrupados), proyectos con avance atrasado.
- [ ] **Step 2: Verificar** `tsc` y en el navegador con datos sembrados (ingeniero con carga > 100 % sale en rojo).
- [ ] **Step 3: Commit** `feat: pantalla Carga del equipo`.

---

### Task 11: Cierre, verificación por rol y despliegue

**Files:**
- Modify: `apps/api/Dockerfile` (solo si `tzdata` no resuelve `America/Bogota` en la imagen; la dependencia ya está en `requirements.txt`), `CLAUDE.md` del portal (sección breve "Avance ponderado")

- [ ] **Step 1: Suite completa:** `unittest discover -s tests` (con `PORTAL_TEST_DATABASE_URL` apuntando a una base `*_test`) → todo pasa; `tsc --noEmit` sin errores.
- [ ] **Step 2: Migración sobre una copia con proyectos reales de ejemplo** (Anticipo, En curso, Terminado, Entregado): aplicar el arranque y comprobar que ninguno cambia de avance mostrado salvo los activados.
- [ ] **Step 3: Navegador con los tres roles** (API y web locales contra la base `_test`): administrador (pestaña, plantilla, carga), ingeniero ("Mis ítems"), cliente (solo la barra con el % total; abrir la red del navegador y confirmar que ninguna respuesta trae desglose, horas ni responsables).
- [ ] **Step 4: Respaldo y despliegue:** pedir al usuario un respaldo fresco de producción (Actions → "Run workflow"; avisar que también envía el aviso de vencidos); fusionar con `main` solo con su OK; esperar éxito de Railway y Vercel y comprobar `/login` y que `GET /projects` de un cliente solo trae `progress` entero.
- [ ] **Step 5: Commit final** de la documentación y reporte al usuario con lo verificado y lo que no.
