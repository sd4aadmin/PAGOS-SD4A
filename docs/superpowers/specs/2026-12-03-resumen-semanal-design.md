# Resumen semanal por ingeniero (pantalla del portal)

## Para qué
Que cada ingeniero sepa al entrar qué le toca esta semana, y que el administrador pueda ver lo mismo
de cada uno. Aprobado el 2026-12-03 (opción 1). No se envían correos.

## Enfoques considerados
1. **Inicio del ingeniero + pestaña «Resumen» en Carga del equipo** (elegida): se ve sin abrir nada más.
2. Sección nueva «Mi semana»: no reemplaza nada, pero agrega una entrada que puede no abrirse.
3. Solo administrador: el ingeniero no vería su propio resumen.

## Contenido
- Cifras: horas de la semana / capacidad (sin festivos), pendientes de la semana, entregas en 14 días, atrasados.
- Barra de lunes a viernes con las horas de cada día y los festivos.
- Proyectos de la semana: los que tienen horas, más los asignados con pendientes que estén vencidos o sin
  fecha de entrega. Cada uno con horas, avance, entrega y sus ítems sin hacer.
- Próximas entregas (hoy a +14 días) de los proyectos asignados con pendientes.
- Semana pasada: ítems que esa persona marcó como terminados (y siguen terminados) y solicitudes de cambio
  que registró.

## Reglas
- El ingeniero ve solo lo suyo; sin valores ni pagos. Si el administrador le puso horas manuales en un
  proyecto que no tiene asignado, ve código, nombre y horas, sin ítems ni enlace.
- El ingeniero marca ítems desde el resumen con las mismas reglas del checklist (cambia el estado y, al 100 %,
  avisa al cliente). La vista del administrador es de solo lectura: para cambiar algo abre el proyecto.
- Solo semana actual (la carga calcula trabajo pendiente, no guarda historia) más lo hecho la semana anterior.

## Técnica
- `core/weekly_summary.py` (puro) sobre `compute_workload` de una semana.
- `GET /api/v1/progress/summary` — ENGINEER: el propio; ADMIN: `?user_id=` obligatorio.
- Web: `components/progress/WeeklySummary.tsx`.
