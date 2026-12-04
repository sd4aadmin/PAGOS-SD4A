# Excel de la carga del equipo y lista de proyectos vencidos

Aprobado el 2026-12-04.

## Pantalla
- Las alertas de Carga del equipo (y «semana pasada» del Resumen) muestran el nombre del proyecto; el código queda al pasar el mouse.
- «Pendientes vencidos» lista debajo del total cada proyecto en curso con entrega vencida: nombre, ingeniero, días de
  atraso y etapas sin marcar; el más atrasado primero.
- Botón «Descargar Excel» (solo administrador).

## Excel
Hojas (sin valores ni pagos):
- **Proyectos** (en curso o en anticipo): proyecto, código, cliente, ingeniero, estado, inicio, entrega, avance,
  avance esperado, etapas pendientes, alerta.
- **Carga semanal**: ingeniero, capacidad y horas de 6 semanas; en rojo las sobrecargadas o con un día excedido.
- **Horas por proyecto**: ingeniero, proyecto, código, horas por semana y total.
- **Pendientes**: proyecto, código, etapa sin marcar, ingeniero, entrega, días de atraso.

## Enfoques
1. `.xlsx` generado en el servidor con `openpyxl` (elegido): hojas, filtros, fechas y colores.
2. CSV como Cartera: una sola tabla sin formato, habría que bajar varios archivos.

## Técnica
- `core/workload.py`: la alerta de vencidos incluye la lista por proyecto.
- `core/workload_export.py` (puro) arma el libro; los textos nunca se guardan como fórmula.
- `GET /api/v1/progress/workload/download` (ADMIN). La ruta contiene `/download` para que el proxy web pase el binario.
