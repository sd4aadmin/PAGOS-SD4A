# Avance ponderado por checklist + carga por ingeniero (Portal SD4A)

Fecha: 2026-12-02 · Estado: pendiente de aprobación del usuario · Alcance: `apps/api` (FastAPI) y `apps/web` (Next.js) del portal.

## 1. Intención y por qué

SD4A mide hoy el avance de un proyecto de forma gruesa: el portal lo deriva del **estado** (Anticipo 0 %, En curso 50 %, Terminado/Entregado 100 %) y la carga de cada ingeniero se llevaba en un Excel aparte (`PLANIFICADOR.xlsx`). El administrador quiere medir el **avance real** con un checklist de fases con pesos, y ver **cuánto trabajo tiene cada ingeniero**, todo dentro del portal, sobre los proyectos que ya existen. Cada ingeniero entra al portal con su propia cuenta y actualiza lo suyo.

## 2. Objetivos, no-objetivos y anti-objetivos

**Objetivos**
- Checklist por proyecto: fases y subfases con peso, responsable, horas estimadas, fecha objetivo y avance parcial de 0 a 100.
- Avance total del proyecto calculado en el servidor y guardado cada vez que cambia un ítem.
- Plantilla base editable que se copia a cada proyecto.
- Vista de carga por ingeniero (horas pendientes vs. capacidad) con alertas.
- Todo cambio auditado; nada se borra (los ítems se desactivan).

**No-objetivos (esta versión)**
- Importar `PLANIFICADOR.xlsx` (el archivo no se toca ni se lee).
- Integración con SD4A Control (Control podrá leer estas tablas después; ver §11).
- Festivos de Colombia en el cálculo de días hábiles.
- Correos o notificaciones por alertas.
- Más de una plantilla; registro de horas reales trabajadas.
- Cambiar la lógica de estados del proyecto.

**Anti-objetivos (sería un fracaso aunque "funcione")**
- Que un cliente vea algo más que el % total: ni desglose, ni horas, ni responsables, ni historial, ni mediante el historial de actividad.
- Que el avance cambie el estado del proyecto por sí solo.
- Que un proyecto Entregado o Terminado baje de 100 % al activar el módulo.
- Perder datos: sin borrados físicos.

## 3. Decisiones tomadas por el usuario

- Va en el **portal**, no en SD4A Control.
- Cada ingeniero entra con **su propia cuenta**; el **responsable de un ítem es un usuario con rol Ingeniero**.
- Estructura base: 1. Modelo de análisis; 2. Planos (Geometría, Despieces, Conectores); 3. Memorias; 4. Cantidades. Pesos sugeridos 25 / 50 (30-40-30) / 20 / 5; **se editan por proyecto** y **cada nivel debe sumar 100 %**. Fases y subfases se pueden agregar, renombrar o desactivar.
- El avance de cada ítem es **parcial** (0 a 100), no una casilla.
- **Cliente:** solo ve el % total de sus proyectos.
- **Ingeniero:** actualiza el % de sus propios ítems y ve su propia carga.
- **Administrador:** gestiona plantillas, pesos, responsables, horas y fechas; lo ve todo.
- Capacidad semanal de cada ingeniero: 40 h por defecto, editable.
- Los proyectos existentes se arman sobre lo que ya hay en el portal (no se importa Excel).
- **Al activar un proyecto En curso, el checklist arranca en 0 %** y el cliente ve el % del checklist desde ese momento; el diálogo de activar lo avisa y el administrador carga el avance real enseguida en la misma pestaña (decidido 2026-12-02).
- **Solo usuarios con rol Ingeniero** pueden ser responsables de un ítem, tener capacidad y aparecer en "Mis ítems" y en "Carga del equipo". Los administradores no (decidido 2026-12-02).
- Enfoque de datos elegido: **plantilla y checklist de proyecto en tablas separadas** (la plantilla se copia al activar; cambiarla después no mueve los proyectos en marcha).

## 4. Enfoques considerados

1. **Plantilla y checklist en tablas separadas (elegido).** Una tabla de plantilla; al activar un proyecto se copia a una tabla de ítems del proyecto. Aísla "modelo" de "en curso" y permite consultar la carga con una consulta simple por responsable y fecha.
2. Una sola tabla en árbol con la plantilla como filas sin proyecto: menos código, pero mezcla modelo y datos en curso; editar la plantilla puede tocar proyectos por error.
3. Checklist como bloque JSON dentro del proyecto: descartado; no permite calcular la carga por ingeniero ni auditar bien.

## 5. Modelo de datos

Las migraciones siguen el patrón existente: modelos SQLAlchemy en `apps/api/models/` y `CREATE TABLE IF NOT EXISTS` idempotentes en el arranque (`main.py`), sin Alembic. No se usa `schema.prisma` (desactualizado).

- **`progress_template_items`**: `id`, `parent_id` (nulo = fase), `name`, `weight` (Numeric 5,2), `sort_order`, `active`. Se siembra la plantilla base al arrancar si la tabla está vacía.
- **`project_progress_items`**: `id`, `project_id`, `template_item_id` (opcional, `SET NULL`), `parent_id`, `name`, `weight`, `sort_order`, `active`, `responsible_id` (usuario, `SET NULL`), `estimated_hours` (Numeric 6,1, opcional), `target_date` (fecha, opcional), `percent` (entero 0–100, por defecto 0), `created_at`, `updated_at`.
- **`project_progress_history`**: `id`, `project_id`, `item_id`, `user_id`, `field`, `old_value`, `new_value`, `created_at`. Solo se inserta, nunca se actualiza ni borra.
- **`engineer_capacity`**: `user_id` (clave), `weekly_hours` (por defecto 40). Si no hay fila, aplican 40 h.
- **`projects.progress_checklist`** (Numeric 5,2, **nulo** = checklist sin activar): el avance ponderado guardado.

Un ítem **hoja** es el que no tiene hijos activos; solo las hojas guardan `percent` editable. El % de una fase con subfases se **deriva**.

## 6. Cálculo (función pura, probada aparte)

- % de una fase con subfases = Σ (peso de la subfase × % de la subfase) / 100, sobre las subfases activas.
- Avance del proyecto = Σ (peso de la fase × % de la fase) / 100, sobre las fases activas.
- Si los pesos activos de un nivel no suman 100, el cálculo normaliza por la suma y la API marca `weights_ok = false`; el guardado de pesos **rechaza** cualquier nivel que no sume exactamente 100.
- El backend recalcula y guarda `projects.progress_checklist` en la misma transacción que cualquier cambio que lo afecte (porcentaje, peso, activar/desactivar, alta de ítem).
- **Qué muestra el portal como avance del proyecto:** si `progress_checklist` no es nulo, su valor redondeado; si es nulo, el avance fijo por estado actual (0/50/100/100). Esto es lo único que ve el cliente.

## 7. Permisos

| Rol | Puede |
|---|---|
| Administrador | Todo: plantilla, activar, pesos, responsables, horas, fechas, %, historial, carga del equipo, capacidades. |
| Ingeniero | Ver sus ítems (los suyos, con el nombre del proyecto y la fase) y cambiar **solo el %** de ellos; ver su carga. No ve ítems de otros ni el checklist completo. |
| Cliente | Solo `progress` (entero) dentro de los datos del proyecto. Todo endpoint de avance responde 403. |

Puntos de seguridad que el diseño debe cubrir:
- **El historial de actividad del proyecto lo puede leer el cliente** (`GET /activity/project/{id}`). Los cambios de ítems **no** se escriben ahí; van solo a `project_progress_history` (solo administrador). Como defensa extra, ese endpoint filtra cualquier acción cuyo código empiece por `PROGRESS_`.
- Las respuestas de proyecto para el cliente no incluyen ningún campo del checklist.
- Las pruebas verifican explícitamente que un cliente no recibe desglose, horas ni responsables por ningún camino.

## 8. API (prefijo `/api/v1`)

- Plantilla (admin): `GET /progress/template`; `POST /progress/template/items`; `PATCH /progress/template/items/{id}` (nombre, orden, activo); `PUT /progress/template/weights` (reemplaza los pesos de un nivel, valida suma 100).
- Checklist de proyecto (admin): `POST /projects/{id}/progress/activate`; `GET /projects/{id}/progress` (árbol con % calculados, total y alertas); `POST /projects/{id}/progress/items`; `PATCH /projects/{id}/progress/items/{item_id}` (nombre, responsable, horas, fecha, activo, %); `PUT /projects/{id}/progress/weights`; `GET /projects/{id}/progress/history`.
- Ingeniero: `GET /progress/mine`; `PATCH /progress/items/{item_id}/percent` (administrador o responsable del ítem).
- Carga (admin): `GET /progress/workload`; `PUT /users/{id}/capacity`.

Un ingeniero que intenta tocar un ítem ajeno recibe 403 (no 404, porque el id no es secreto para él); todo cambio de percent/peso/responsable/horas/fecha/estado de un ítem escribe una fila de historial con valor anterior y nuevo.

## 9. Pantallas

- **Pestaña "Avance"** en el detalle del proyecto (solo administrador): se agrega una barra de pestañas "Resumen | Avance" al detalle. Árbol editable de fases y subfases con peso, responsable, horas, fecha y %; barra por fase y total; botón "Activar avance" si aún no está activo; aviso en rojo si un nivel no suma 100; historial.
- **Editor de plantilla** (administrador): página propia, mismo árbol con pesos y validación de suma 100.
- **"Mis ítems"** (ingeniero): lista de sus ítems agrupados por proyecto, con control deslizante y campo numérico para el %, fecha objetivo y horas pendientes.
- **Cliente:** en su proyecto, la barra de avance existente con el % total; sin cambios de estructura. Se ajusta el texto de ayuda, que hoy dice que el avance sale del estado.
- **"Carga del equipo"** (administrador): una fila por ingeniero con semáforo y barras por semana (próximas 6), ítems vencidos/sin responsable/sin horas y proyectos con avance atrasado.

## 10. Carga por ingeniero

- Para cada ítem hoja activo con responsable, horas y fecha objetivo: **horas pendientes = horas estimadas × (1 − %/100)**.
- Se reparten en partes iguales entre los **días hábiles (lunes a viernes)** desde hoy hasta la fecha objetivo (incluida). Ítems vencidos (fecha pasada y % < 100): sus horas pendientes cuentan en la **semana actual**.
- Capacidad diaria = capacidad semanal / 5. Semáforo por semana: verde por debajo de 80 % de la capacidad, ámbar de 80 a 100 %, rojo por encima. Los umbrales son una decisión mía (coinciden con los de Control).
- Alertas: exceso de carga (semana en rojo); ítems vencidos; ítems sin responsable; ítems sin horas; **avance atrasado**: proyecto con fecha de inicio y de entrega estimada cuyo avance está más de 15 puntos por debajo del porcentaje de tiempo transcurrido.
- Se calcula en el momento de la consulta; no se guarda.

## 11. Puesta en marcha y compatibilidad

- **Proyectos nuevos:** reciben el checklist al crearse (copia de la plantilla activa).
- **Proyectos existentes:** botón "Activar avance" por proyecto, solo para los que están en **Anticipo** o **En curso** (el avance arranca en 0 % y el diálogo avisa que el cliente verá el % del checklist desde ese momento). Los **Terminado/Entregado** no se activan y siguen mostrando 100 %.
- **Estados:** no cambian por el avance. "Terminado" lo sigue marcando una persona; la pestaña puede mostrar una pista cuando el avance llegue a 100 %.
- **Edición de proyecto:** el campo `progress` antiguo sigue ignorado; el avance mostrado sale de la regla de §6.
- **SD4A Control** lee el portal con un rol de solo lectura con permisos por columna; las tablas nuevas no son visibles para Control hasta que el usuario le otorgue el permiso. Fuera de alcance aquí.
- **Respaldos:** punto de restauración ya creado (`respaldo-2026-12-02-antes-avance` en los dos repos y copia local). Antes de desplegar la migración se pide un respaldo fresco de producción (Actions → "Run workflow").
- **Despliegue:** API en Railway y web en Vercel, ambos al hacer push a `main`.

## 12. Pruebas

- Cálculo (pura): pesos 25/50/20/5 con subfases 30/40/30; hojas inactivas; normalización cuando no suma 100; redondeo.
- Permisos: cliente recibe 403 en todos los endpoints de avance y solo `progress` entero en el proyecto; ingeniero solo toca sus ítems; administrador todo; actividad del proyecto no filtra datos del checklist.
- Auditoría: cada cambio escribe historial con valor anterior y nuevo; el historial no se puede modificar por la API.
- Migración e integración contra Postgres real en una base temporal, con proyectos en los estados actuales (incluidos Entregado y Terminado).
- Navegador con un usuario de cada rol (administrador, ingeniero, cliente).

## 13. Lo que queda a criterio de quien construye

Nombres exactos de tablas y rutas, estructura de componentes web, estilo visual (se reutilizan los patrones del portal: modales con `useDialog`, `ConfirmDeleteModal`, errores con `apiErrorMessage`), detalles del control deslizante, orden de las alertas y mensajes de error en español.

## 14. Llamadas mías (corregibles)

- Activación por botón en proyectos existentes y automática en los nuevos; no activar Terminado/Entregado.
- El avance no cambia el estado del proyecto.
- El ingeniero no ve los ítems de otros.
- Auditoría solo en tabla propia (no en la actividad que lee el cliente).
- Días hábiles lunes a viernes, sin festivos.
- Umbrales del semáforo 80/100 %; avance atrasado con 15 puntos de tolerancia.
- Ítems vencidos cargan su pendiente en la semana actual.

Resueltas tras la revisión (también llamadas mías):
- **Estado manda sobre el checklist en lo que ve el cliente:** si el proyecto está **Terminado o Entregado**, el avance mostrado es 100 % aunque el checklist esté por debajo; los valores del checklist no se tocan.
- **Fase que recibe su primera subfase:** su `percent` guardado se conserva pero se ignora mientras tenga subfases activas; si todas se desactivan, vuelve a ser hoja y recupera ese valor. Ninguna operación pone % en cero.
- **Agregar o desactivar un ítem:** se permite aunque el nivel deje de sumar 100; el nivel queda marcado `weights_ok = false` (aviso rojo) y el cálculo normaliza. Solo `PUT weights` exige suma exacta de 100. Un ítem nuevo entra con peso 0.
- **Plantilla vacía o toda desactivada al crear un proyecto:** `progress_checklist` queda nulo y el avance sigue saliendo del estado.
- **Alertas "sin responsable / sin horas / sin fecha":** solo cuentan en proyectos con checklist activado y estado **En curso** (no en Anticipo), y se muestran agrupadas por proyecto, no ítem por ítem, para no llenar la pantalla de ruido.
- **Semana:** lunes a domingo. **"Hoy" y vencimientos:** zona horaria America/Bogota; `target_date` es una fecha. Si no quedan días hábiles hasta la fecha (fin de semana o ya pasó), las horas caen en la semana actual.
- **Avance atrasado:** solo proyectos con checklist activado, con inicio y entrega válidos y entrega posterior al inicio; si hoy supera la entrega, el tiempo transcurrido es 100 %; sin fechas, sin alerta.
- **Ingeniero:** ve en "Mis ítems" la fecha objetivo y las horas en solo lectura; solo el % es editable. Sigue viendo los demás datos de proyecto que ya ve hoy; no cambia nada de eso.
- **Historial:** `user_id` es clave foránea con `SET NULL` (nunca CASCADE).
- **Correos:** el correo de cambios de proyecto no se toca; como el campo `progress` ya no se edita a mano, no puede filtrar nada del checklist.
