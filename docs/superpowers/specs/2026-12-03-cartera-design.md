# Tablero de cartera (solo administrador)

Aprobado por el usuario el 2026-12-03. Primera de tres piezas (siguen: calendario mensual de carga y
resumen semanal de cada ingeniero).

## Intención
Saber de un vistazo quién le debe a SD4A, cuánto y desde cuándo, separando anticipos y saldos.

## Reglas
| Situación | Exigible | Los días cuentan desde |
|---|---|---|
| Anticipo sin cubrir (proyecto sin terminar) | % pactado menos lo pagado | creación del proyecto |
| Proyecto Terminado sin pagar por completo | todo el saldo | fecha en que quedó Terminado |
| Proyecto sin terminar | el resto (valor − pagado − anticipo pendiente) es "aún no exigible" | — |
| Entregado o pagado por completo | nada | — |

- Días: hasta 15 normal, 16–30 ámbar, más de 30 rojo. "Hoy" = America/Bogota.
- `projects.finished_at` se guarda al pasar a Terminado y se borra al reabrir. Para los que ya estaban
  terminados se usa la última modificación y se marca **aproximada**.
- Tarjetas: por cobrar ahora, anticipos pendientes, saldos de terminados, aún no exigible.
- Filtro por cliente con su total, descarga CSV para Excel (protegido contra fórmulas).
- No envía ningún correo. Sin botón "Recordar pago" (no se pidió).
- Solo ADMIN (API y pantalla). Ingenieros y clientes no acceden.

## Enfoques
Calcular en el servidor con una función pura (elegido: se prueba sin base de datos) frente a calcularlo en
el navegador a partir de proyectos y pagos (duplicaría la regla de estados).
