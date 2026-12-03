"use client";

import { useCallback, useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, Loader2 } from "lucide-react";
import { proxyFetch } from "@/lib/proxy-fetch";
import { apiErrorMessage, NETWORK_ERROR_MESSAGE } from "@/lib/errors";

interface DayProject { project_id: string; code: string; name: string; hours: string | number; manual: boolean }
interface Cell { date: string; hours: string | number; over: boolean; projects: DayProject[] }
interface Person { user_id: string; name: string; daily_capacity: string | number; capacity: string | number; scheduled: string | number; free: string | number; days: Cell[] }
interface Month { month: string; today: string; days: { date: string; holiday: string | null }[]; engineers: Person[] }

const MONTH_NAMES = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"];
const LETTERS = ["D", "L", "M", "M", "J", "V", "S"];
const num = (v: string | number) => Number(Number(v).toFixed(1)).toLocaleString("es-CO");

const parse = (iso: string) => { const [y, m, d] = iso.split("-").map(Number); return { y, m, d, weekday: new Date(Date.UTC(y, m - 1, d)).getUTCDay() }; };
function shift(month: string, by: number) {
  const [y, m] = month.split("-").map(Number);
  const d = new Date(Date.UTC(y, m - 1 + by, 1));
  return `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, "0")}`;
}
const thisMonth = () => new Intl.DateTimeFormat("en-CA", { timeZone: "America/Bogota", year: "numeric", month: "2-digit" }).format(new Date()).slice(0, 7);

/** Ocupación del día: un solo color, más intenso cuanto más lleno; rojo solo si se pasa de la jornada. */
function fill(cell: Cell, daily: number) {
  if (cell.over) return { background: "rgba(220,38,38,0.28)" };
  const ratio = daily > 0 ? Math.min(1, Number(cell.hours) / daily) : 0;
  return ratio === 0 ? undefined : { background: `rgba(0,140,153,${(0.12 + ratio * 0.45).toFixed(2)})` };
}

/** Calendario del mes por persona: horas programadas en cada día hábil. */
export function MonthCalendar() {
  const [month, setMonth] = useState(thisMonth);
  const [data, setData] = useState<Month | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<{ user: string; date: string } | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await proxyFetch(`/progress/workload/month?month=${month}`);
      if (!res.ok) { setError(await apiErrorMessage(res, "No se pudo cargar el calendario.")); return; }
      setData(await res.json());
      setError(null);
    } catch {
      setError(NETWORK_ERROR_MESSAGE);
    }
  }, [month]);

  useEffect(() => { setData(null); setOpen(null); load(); }, [load]);

  const [y, m] = month.split("-").map(Number);
  const holidays = data?.days.filter((d) => d.holiday) ?? [];
  const person = data?.engineers.find((e) => e.user_id === open?.user);
  const cell = person?.days.find((c) => c.date === open?.date);

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2">
        <button type="button" onClick={() => setMonth((v) => shift(v, -1))} aria-label="Mes anterior" className="p-2 rounded-lg border border-border hover:bg-muted"><ChevronLeft className="w-4 h-4" /></button>
        <h2 className="font-bold text-foreground min-w-[10rem] text-center" aria-live="polite">{MONTH_NAMES[m - 1]} {y}</h2>
        <button type="button" onClick={() => setMonth((v) => shift(v, 1))} aria-label="Mes siguiente" className="p-2 rounded-lg border border-border hover:bg-muted"><ChevronRight className="w-4 h-4" /></button>
        {month !== thisMonth() && <button type="button" onClick={() => setMonth(thisMonth())} className="px-3 py-1.5 text-xs font-semibold rounded-lg border border-border hover:bg-muted">Hoy</button>}
      </div>

      {error && <p role="alert" className="text-sm text-red-600 dark:text-red-400">{error}</p>}
      {!error && data === null && <p className="text-sm text-muted-foreground flex items-center gap-2"><Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" /> Cargando…</p>}
      {data && data.engineers.length === 0 && <p className="text-sm text-muted-foreground">No hay ingenieros activos.</p>}

      {data && data.engineers.length > 0 && (
        <div className="relative bg-card border border-border rounded-2xl overflow-x-auto">
          <table className="text-xs border-separate border-spacing-0.5 p-2 min-w-full">
            <caption className="sr-only">Horas programadas por persona y día, {MONTH_NAMES[m - 1]} {y}</caption>
            <thead>
              <tr>
                <th scope="col" className="sticky left-0 z-10 bg-card text-left px-2 py-1 min-w-[6.5rem] sm:min-w-[9.5rem] text-muted-foreground">Profesional</th>
                {data.days.map((d) => {
                  const p = parse(d.date);
                  return (
                    <th key={d.date} scope="col" title={d.holiday ?? undefined}
                      className={"px-0 py-1 w-9 min-w-[2.25rem] rounded-md font-semibold " +
                        (d.holiday ? "bg-muted text-muted-foreground " : "text-muted-foreground ") +
                        (d.date === data.today ? "ring-2 ring-[#008C99] text-foreground" : "")}>
                      <span className="block text-[10px] font-normal">{LETTERS[p.weekday]}</span>{p.d}
                      {d.holiday && <span className="sr-only"> festivo: {d.holiday}</span>}
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody>
              {data.engineers.map((e) => (
                <tr key={e.user_id}>
                  <th scope="row" className="sticky left-0 z-10 bg-card text-left px-2 py-1 align-middle">
                    <span className="block font-semibold text-foreground text-sm sm:whitespace-nowrap">{e.name}</span>
                    <span className="block font-normal text-muted-foreground sm:whitespace-nowrap">{num(e.scheduled)} de {num(e.capacity)} h · libres {num(e.free)}</span>
                  </th>
                  {e.days.map((c, i) => {
                    const holiday = data.days[i].holiday;
                    const selected = open?.user === e.user_id && open.date === c.date;
                    return (
                      <td key={c.date} className="p-0">
                        <button type="button" onClick={() => setOpen(selected ? null : { user: e.user_id, date: c.date })}
                          aria-pressed={selected} aria-label={`${e.name}, día ${parse(c.date).d}: ${num(c.hours)} horas${c.over ? ", excedido" : ""}${holiday ? ", festivo" : ""}`}
                          style={fill(c, Number(e.daily_capacity))}
                          className={"w-9 h-10 rounded-md tabular-nums text-foreground border " +
                            (selected ? "border-foreground font-black" : "border-transparent hover:border-border") +
                            (holiday && Number(c.hours) === 0 ? " bg-muted text-muted-foreground" : "") + (c.over ? " font-black" : "")}>
                          {Number(c.hours) > 0 ? num(c.hours) : holiday ? "F" : "·"}{c.over ? "!" : ""}
                        </button>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {person && cell && (
        <section aria-label="Detalle del día" className="bg-card border border-border rounded-2xl p-4">
          <h3 className="font-bold text-foreground text-sm">{person.name} · {parse(cell.date).d} de {MONTH_NAMES[m - 1].toLowerCase()}: {num(cell.hours)} h de {num(person.daily_capacity)}</h3>
          {cell.projects.length === 0 ? (
            <p className="mt-2 text-sm text-muted-foreground">Sin proyectos programados este día.</p>
          ) : (
            <ul className="mt-2 divide-y divide-border text-sm">
              {cell.projects.map((p) => (
                <li key={p.project_id} className="py-2 flex items-baseline justify-between gap-3">
                  <span className="min-w-0"><span className="font-mono text-xs text-muted-foreground mr-2">{p.code}</span><span className="text-foreground">{p.name}</span></span>
                  <span className="shrink-0 font-bold text-foreground tabular-nums">{num(p.hours)} h{p.manual ? " (manual)" : ""}</span>
                </li>
              ))}
            </ul>
          )}
          <p className="mt-2 text-xs text-muted-foreground">Para cambiar horas, usa la vista «Semanas».</p>
        </section>
      )}

      {data && (
        <p className="text-xs text-muted-foreground">
          Más intenso = día más lleno · rojo con «!» = pasa de la jornada · F = festivo
          {holidays.length > 0 && <> ({holidays.map((d) => `${parse(d.date).d}: ${d.holiday}`).join(" · ")})</>}.
          Muestra lo que falta por hacer; lo ya marcado como terminado no ocupa horas.
        </p>
      )}
    </div>
  );
}
