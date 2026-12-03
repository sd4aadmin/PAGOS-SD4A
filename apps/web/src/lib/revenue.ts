/** Recaudo confirmado por periodo, comparado con el periodo anterior (funciones puras). */

export type RevenueRange = "90d" | "6m" | "12m";

export interface PaymentLite { amount: string | number; status: string; confirmed_at: string | null }
export interface RevenuePoint { label: string; title: string; value: number; previous: number }
export interface Revenue {
  points: RevenuePoint[];
  unit: "semana" | "mes";
  total: number;
  previousTotal: number;
  average: number;
  best: RevenuePoint | null;
  change: number | null; // % frente al periodo anterior; null si antes no hubo recaudo
}

const MONTHS = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"];
const DAY = 86400000;

/** Día calendario de Bogotá (número de días desde 1970). La API guarda UTC sin zona. */
export function bogotaDay(iso: string): number {
  const zoned = /(Z|[+-]\d\d:?\d\d)$/.test(iso) ? iso : `${iso}Z`;
  return Math.floor((new Date(zoned).getTime() - 5 * 3600000) / DAY);
}

const parts = (day: number) => {
  const d = new Date(day * DAY);
  return { y: d.getUTCFullYear(), m: d.getUTCMonth(), d: d.getUTCDate(), weekday: (d.getUTCDay() + 6) % 7 };
};

export function revenue(payments: PaymentLite[], range: RevenueRange, now: Date = new Date()): Revenue {
  const today = bogotaDay(now.toISOString());
  const confirmed = payments
    .filter((p) => p.status === "CONFIRMED" && p.confirmed_at)
    .map((p) => ({ day: bogotaDay(p.confirmed_at as string), amount: Number(p.amount) }));

  let size: number;
  let bucketOf: (day: number) => number; // índice del periodo: crece con el tiempo
  let describe: (index: number) => { label: string; title: string };
  if (range === "90d") {
    size = 13;
    const monday = (day: number) => day - parts(day).weekday;
    bucketOf = (day) => monday(day) / 7;
    describe = (index) => {
      const start = parts(Math.round(index * 7));
      const label = `${start.d} ${MONTHS[start.m]}`;
      return { label, title: `Semana del ${label} ${start.y}` };
    };
  } else {
    size = range === "6m" ? 6 : 12;
    bucketOf = (day) => parts(day).y * 12 + parts(day).m;
    describe = (index) => {
      const y = Math.floor(index / 12);
      const m = index - y * 12;
      return { label: MONTHS[m], title: `${MONTHS[m]} ${y}` };
    };
  }

  const current = bucketOf(today);
  const points: RevenuePoint[] = [];
  for (let i = size - 1; i >= 0; i--) points.push({ ...describe(current - i), value: 0, previous: 0 });
  for (const p of confirmed) {
    const ago = Math.round(current - bucketOf(p.day));
    if (ago >= 0 && ago < size) points[size - 1 - ago].value += p.amount;
    else if (ago >= size && ago < size * 2) points[size * 2 - 1 - ago].previous += p.amount;
  }

  const total = points.reduce((a, p) => a + p.value, 0);
  const previousTotal = points.reduce((a, p) => a + p.previous, 0);
  const best = total > 0 ? points.reduce((a, p) => (p.value > a.value ? p : a)) : null;
  return {
    points, unit: range === "90d" ? "semana" : "mes", total, previousTotal, average: total / size, best,
    change: previousTotal > 0 ? ((total - previousTotal) / previousTotal) * 100 : null,
  };
}

/** Curva suave que nunca se sale de los datos (interpolación cúbica monótona): un recaudo no baja de cero. */
export function monotonePath(points: { x: number; y: number }[]): string {
  const n = points.length;
  if (n === 0) return "";
  if (n === 1) return `M ${points[0].x} ${points[0].y}`;
  const slopes = points.slice(1).map((p, i) => (p.y - points[i].y) / (p.x - points[i].x));
  const tangents = points.map((_, i) => {
    if (i === 0) return slopes[0];
    if (i === n - 1) return slopes[n - 2];
    return slopes[i - 1] * slopes[i] <= 0 ? 0 : (slopes[i - 1] + slopes[i]) / 2;
  });
  slopes.forEach((s, i) => {
    if (s === 0) { tangents[i] = 0; tangents[i + 1] = 0; return; }
    const a = tangents[i] / s;
    const b = tangents[i + 1] / s;
    const h = Math.hypot(a, b);
    if (h > 3) { tangents[i] = (3 / h) * a * s; tangents[i + 1] = (3 / h) * b * s; }
  });
  let d = `M ${points[0].x} ${points[0].y}`;
  for (let i = 0; i < n - 1; i++) {
    const dx = (points[i + 1].x - points[i].x) / 3;
    d += ` C ${points[i].x + dx} ${points[i].y + tangents[i] * dx}, ${points[i + 1].x - dx} ${points[i + 1].y - tangents[i + 1] * dx}, ${points[i + 1].x} ${points[i + 1].y}`;
  }
  return d;
}
