"use client";

import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, Clock, Download, Loader2, Users } from "lucide-react";
import { proxyFetch } from "@/lib/proxy-fetch";
import { apiErrorMessage, NETWORK_ERROR_MESSAGE } from "@/lib/errors";
import { MonthCalendar } from "@/components/progress/MonthCalendar";
import { WeeklySummary } from "@/components/progress/WeeklySummary";

type Level = "green" | "amber" | "red";

interface Cell { day: string; hours: string | number; manual: boolean }
interface ProjectRef { project_id: string; code: string; name: string }
interface ProjectRow extends ProjectRef { days: Cell[] }
interface DayTotal { day: string; hours: string | number; over: boolean; holiday?: string | null }
interface Week { week_start: string; hours: string | number; level: Level; days: DayTotal[]; projects: ProjectRow[] }
interface Engineer { user_id: string; name: string; weekly_capacity: string | number; weeks: Week[]; overdue_items: number }
interface Workload {
  today: string;
  engineers: Engineer[];
  projects: ProjectRef[];
  alerts: {
    unassigned_projects: { project_code: string; project_name: string; missing: string[] }[];
    overdue_count: number;
    overdue_projects: { project_code: string; project_name: string; engineer: string | null; days_late: number; pending_count: number }[];
    behind_schedule: { project_code: string; project_name: string; progress: number; expected: number }[];
  };
}

const LEVEL_STYLE: Record<Level, { bar: string; text: string; label: string }> = {
  green: { bar: "bg-emerald-500", text: "text-emerald-700 dark:text-emerald-300", label: "Con holgura" },
  amber: { bar: "bg-amber-500", text: "text-amber-700 dark:text-amber-300", label: "Completo" },
  red: { bar: "bg-red-500", text: "text-red-700 dark:text-red-300", label: "Sobrecargado" },
};

const MONTHS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
const WEEKDAYS = ["Lun", "Mar", "Mié", "Jue", "Vie"];
function shortDate(iso: string) {
  const [, m, d] = iso.split("-").map(Number);
  return `${d} ${MONTHS[m - 1]}`;
}
const num = (v: string | number) => Number(Number(v).toFixed(1));
const h = (v: string | number) => `${num(v)} h`;

/** Carga de cada ingeniero: reparto automático de su jornada entre sus proyectos, ajustable día por día. */
export function WorkloadBoard() {
  const [data, setData] = useState<Workload | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [view, setView] = useState<"weeks" | "month" | "summary">("weeks");
  const [person, setPerson] = useState("");

  const load = useCallback(async () => {
    try {
      const res = await proxyFetch("/progress/workload?weeks=6");
      if (!res.ok) { setError(await apiErrorMessage(res, "No se pudo cargar la carga del equipo.")); return; }
      setData(await res.json());
      setError(null);
    } catch {
      setError(NETWORK_ERROR_MESSAGE);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  return (
    <div className="p-4 md:p-8 space-y-6 max-w-6xl mx-auto">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-black text-foreground flex items-center gap-2">
            <Users className="w-6 h-6" style={{ color: "#0A7881" }} aria-hidden="true" /> Carga del equipo
          </h1>
          <p className="text-sm text-muted-foreground mt-1">
            La jornada de cada ingeniero se reparte sola entre sus proyectos, de la fecha de inicio a la de entrega.
            Abre una semana para ajustar horas a mano.
          </p>
        </div>
        <DownloadExcel />
      </div>

      <div role="group" aria-label="Vista" className="inline-flex bg-muted rounded-full p-0.5">
        {([["weeks", "Semanas"], ["month", "Mes"], ["summary", "Resumen"]] as const).map(([id, label]) => (
          <button key={id} type="button" aria-pressed={view === id} onClick={() => { setView(id); if (id === "weeks") load(); }}
            className={"px-4 py-1.5 rounded-full text-sm font-semibold " + (view === id ? "bg-card text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground")}>
            {label}
          </button>
        ))}
      </div>

      {view === "month" && <MonthCalendar />}

      {view === "summary" && data && (data.engineers.length === 0 ? (
        <p className="text-sm text-muted-foreground">No hay ingenieros activos.</p>
      ) : (
        <div className="space-y-4">
          <label className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
            Ingeniero
            <select value={person || data.engineers[0].user_id} onChange={(e) => setPerson(e.target.value)}
              className="rounded-lg border border-border bg-card text-foreground px-3 py-1.5 text-sm">
              {data.engineers.map((e) => <option key={e.user_id} value={e.user_id}>{e.name}</option>)}
            </select>
          </label>
          <WeeklySummary userId={person || data.engineers[0].user_id} />
        </div>
      ))}
      {view === "summary" && !data && (error
        ? <p role="alert" className="text-sm text-red-600 dark:text-red-400">{error}</p>
        : <p className="text-sm text-muted-foreground">Cargando…</p>)}

      {view === "weeks" && <>
      {error && <p role="alert" className="text-sm text-red-600 dark:text-red-400">{error}</p>}
      {!error && data === null && (
        <p className="text-sm text-muted-foreground flex items-center gap-2"><Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" /> Cargando…</p>
      )}

      {data && (
        <>
          <Alerts alerts={data.alerts} />

          {data.engineers.length === 0 && <p className="text-sm text-muted-foreground">No hay ingenieros activos.</p>}
          <div className="space-y-4">
            {data.engineers.map((e) => <EngineerRow key={e.user_id} engineer={e} projects={data.projects} onSaved={load} />)}
          </div>

          <p className="text-xs text-muted-foreground flex flex-wrap gap-x-4 gap-y-1" aria-label="Leyenda">
            {(Object.keys(LEVEL_STYLE) as Level[]).map((l) => (
              <span key={l} className="flex items-center gap-1.5">
                <span className={`inline-block w-3 h-3 rounded-sm ${LEVEL_STYLE[l].bar}`} aria-hidden="true" />
                {LEVEL_STYLE[l].label}{l === "green" ? " (menos de 80 %)" : l === "amber" ? " (80 % a 100 %)" : " (más de 100 %)"}
              </span>
            ))}
          </p>
        </>
      )}
      </>}
    </div>
  );
}

/** Baja el Excel de la carga (lo mismo que se ve aquí, sin valores ni pagos). */
function DownloadExcel() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function download() {
    setBusy(true);
    setError(null);
    try {
      const res = await proxyFetch("/progress/workload/download");
      if (!res.ok) { setError(await apiErrorMessage(res, "No se pudo generar el Excel.")); return; }
      const name = res.headers.get("content-disposition")?.match(/filename="([^"]+)"/)?.[1] ?? "carga-equipo-sd4a.xlsx";
      const url = URL.createObjectURL(await res.blob());
      const a = document.createElement("a");
      a.href = url;
      a.download = name;
      a.click();
      URL.revokeObjectURL(url);
    } catch {
      setError(NETWORK_ERROR_MESSAGE);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col items-start sm:items-end gap-1">
      <button type="button" onClick={download} disabled={busy}
        className="inline-flex items-center gap-2 rounded-xl px-4 py-2 text-sm font-semibold text-white bg-[#0A7881] hover:bg-[#086068] disabled:opacity-60">
        {busy ? <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" /> : <Download className="w-4 h-4" aria-hidden="true" />}
        {busy ? "Generando…" : "Descargar Excel"}
      </button>
      {error && <p role="alert" className="text-sm text-red-600 dark:text-red-400">{error}</p>}
    </div>
  );
}

function Alerts({ alerts }: { alerts: Workload["alerts"] }) {
  const none = alerts.unassigned_projects.length === 0 && alerts.overdue_count === 0 && alerts.behind_schedule.length === 0;
  if (none) {
    return <p className="text-sm text-emerald-700 dark:text-emerald-300">Sin alertas: todo lo que está en curso tiene ingeniero y fecha de entrega, y va al ritmo esperado.</p>;
  }
  return (
    <div className="grid gap-3 md:grid-cols-3">
      <section aria-label="Proyectos incompletos" className="bg-card border border-border rounded-2xl p-4">
        <h2 className="text-sm font-bold text-foreground flex items-center gap-1.5">
          <AlertTriangle className="w-4 h-4 text-amber-500" aria-hidden="true" /> Sin ingeniero o entrega
        </h2>
        {alerts.unassigned_projects.length === 0 ? (
          <p className="text-xs text-muted-foreground mt-2">Ninguno.</p>
        ) : (
          <ul className="mt-2 space-y-2 text-sm">
            {alerts.unassigned_projects.map((p) => (
              <li key={p.project_code} title={p.project_code}>
                <span className="block font-semibold text-foreground">{p.project_name}</span>
                <span className="block text-xs text-muted-foreground">falta: {p.missing.map((m) => (m === "fecha" ? "fecha de entrega" : "ingeniero")).join(", ")}</span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-label="Pendientes vencidos" className="bg-card border border-border rounded-2xl p-4">
        <h2 className="text-sm font-bold text-foreground flex items-center gap-1.5">
          <Clock className="w-4 h-4 text-red-500" aria-hidden="true" /> Pendientes vencidos
        </h2>
        <p className="mt-2 text-2xl font-black text-foreground tabular-nums">{alerts.overdue_count}</p>
        <p className="text-xs text-muted-foreground">Etapas sin marcar en proyectos cuya entrega ya pasó.</p>
        {alerts.overdue_projects.length > 0 && (
          <ul className="mt-3 space-y-2 text-sm border-t border-border pt-3">
            {alerts.overdue_projects.map((p) => (
              <li key={p.project_code} title={p.project_code}>
                <span className="block font-semibold text-foreground">{p.project_name}</span>
                <span className="block text-xs text-muted-foreground">
                  {p.engineer ?? "Sin ingeniero"} ·{" "}
                  <span className="font-semibold text-red-600 dark:text-red-400">{p.days_late} {p.days_late === 1 ? "día" : "días"} de atraso</span>
                  {" "}· {p.pending_count} {p.pending_count === 1 ? "etapa" : "etapas"}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-label="Avance atrasado" className="bg-card border border-border rounded-2xl p-4">
        <h2 className="text-sm font-bold text-foreground flex items-center gap-1.5">
          <AlertTriangle className="w-4 h-4 text-red-500" aria-hidden="true" /> Avance atrasado
        </h2>
        {alerts.behind_schedule.length === 0 ? (
          <p className="text-xs text-muted-foreground mt-2">Ninguno.</p>
        ) : (
          <ul className="mt-2 space-y-2 text-sm">
            {alerts.behind_schedule.map((p) => (
              <li key={p.project_code} title={p.project_code}>
                <span className="block font-semibold text-foreground">{p.project_name}</span>
                <span className="block text-xs text-muted-foreground">avance {p.progress} % · esperado {p.expected} %</span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

function EngineerRow({ engineer, projects, onSaved }: { engineer: Engineer; projects: ProjectRef[]; onSaved: () => Promise<void> }) {
  const capacity = Number(engineer.weekly_capacity);
  const [value, setValue] = useState(String(capacity));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null); // lunes de la semana abierta

  useEffect(() => { setValue(String(Number(engineer.weekly_capacity))); }, [engineer.weekly_capacity]);

  async function send(path: string, body: unknown, fallback: string): Promise<boolean> {
    setSaving(true);
    setError(null);
    try {
      const res = await proxyFetch(path, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      if (!res.ok) { setError(await apiErrorMessage(res, fallback)); return false; }
      await onSaved();
      return true;
    } catch {
      setError(NETWORK_ERROR_MESSAGE);
      return false;
    } finally {
      setSaving(false);
    }
  }

  async function saveCapacity() {
    const n = Number(value);
    if (n === capacity) return;
    if (!(n >= 1 && n <= 80)) { setError("La capacidad debe estar entre 1 y 80 horas."); setValue(String(capacity)); return; }
    if (!(await send(`/users/${engineer.user_id}/capacity`, { weekly_hours: n }, "No se pudo guardar la capacidad."))) setValue(String(capacity));
  }

  const week = engineer.weeks.find((w) => w.week_start === open) ?? null;

  return (
    <section aria-label={engineer.name} className="bg-card border border-border rounded-2xl p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-bold text-foreground">{engineer.name}</h2>
          {engineer.overdue_items > 0 && (
            <p className="text-xs font-semibold text-red-600 dark:text-red-400">
              {engineer.overdue_items} {engineer.overdue_items === 1 ? "pendiente vencido" : "pendientes vencidos"}
            </p>
          )}
        </div>
        <label className="flex items-center gap-2 text-sm text-muted-foreground">
          Capacidad semanal
          <input
            type="number" min={1} max={80} step="0.5" inputMode="decimal" value={value} aria-label={`Capacidad semanal de ${engineer.name}`}
            onChange={(e) => setValue(e.target.value)} onBlur={saveCapacity} onKeyDown={(e) => { if (e.key === "Enter") saveCapacity(); }}
            disabled={saving}
            className="w-20 px-2 py-1.5 border border-border rounded-lg text-sm bg-background text-foreground tabular-nums"
          />
          h {saving && <Loader2 className="w-4 h-4 animate-spin" aria-label="Guardando" />}
        </label>
      </div>
      {error && <p role="alert" className="mt-1 text-sm text-red-600 dark:text-red-400">{error}</p>}

      <ol className="mt-4 grid grid-cols-3 sm:grid-cols-6 gap-3" aria-label={`Semanas de ${engineer.name}`}>
        {engineer.weeks.map((w) => {
          const hours = Number(w.hours);
          const pct = capacity > 0 ? (hours / capacity) * 100 : hours > 0 ? 100 : 0;
          const style = LEVEL_STYLE[w.level];
          const selected = open === w.week_start;
          return (
            <li key={w.week_start}>
              <button
                type="button" onClick={() => setOpen(selected ? null : w.week_start)} aria-expanded={selected}
                aria-label={`Semana del ${shortDate(w.week_start)}: ${h(hours)} de ${h(capacity)}, ${style.label}. Ver detalle`}
                className={"w-full text-center rounded-xl p-1 border transition-colors " + (selected ? "border-[#0A7881] bg-[#0A7881]/5" : "border-transparent hover:border-border")}
              >
                <span className="h-24 bg-muted rounded-lg flex items-end overflow-hidden" aria-hidden="true">
                  <span className={`block w-full ${style.bar}`} style={{ height: `${Math.min(100, pct)}%` }} />
                </span>
                <span className={`block mt-1.5 text-sm font-bold tabular-nums ${style.text}`}>{h(hours)}</span>
                <span className="block text-xs text-muted-foreground">{shortDate(w.week_start)}</span>
                {w.days.some((d) => d.over) && <span className="block text-[11px] font-semibold text-red-600 dark:text-red-400">día excedido</span>}
              </button>
            </li>
          );
        })}
      </ol>

      {week && (
        <WeekDetail
          key={week.week_start} week={week} projects={projects} dailyCapacity={capacity / 5} saving={saving}
          onSet={(projectId, day, hours) =>
            send("/progress/workload/override", { user_id: engineer.user_id, project_id: projectId, day, hours }, "No se pudieron guardar las horas.")}
        />
      )}
    </section>
  );
}

function WeekDetail({
  week, projects, dailyCapacity, saving, onSet,
}: {
  week: Week; projects: ProjectRef[]; dailyCapacity: number; saving: boolean;
  onSet: (projectId: string, day: string, hours: number | null) => Promise<boolean>;
}) {
  const [extra, setExtra] = useState<string[]>([]); // proyectos agregados a mano que aún no tienen horas
  const shown = new Set(week.projects.map((p) => p.project_id));
  const empty = (p: ProjectRef): ProjectRow => ({ ...p, days: week.days.map((d) => ({ day: d.day, hours: 0, manual: false })) });
  const rows = [...week.projects, ...projects.filter((p) => extra.includes(p.project_id) && !shown.has(p.project_id)).map(empty)];
  const available = projects.filter((p) => !shown.has(p.project_id) && !extra.includes(p.project_id));

  function commit(row: ProjectRow, cell: Cell, raw: string, input: HTMLInputElement) {
    const text = raw.trim().replace(",", ".");
    if (text === "") { if (cell.manual) onSet(row.project_id, cell.day, null); return; }
    const n = Math.round(Number(text) * 10) / 10;
    if (!(n >= 0 && n <= 24)) { input.value = cell.manual ? String(num(cell.hours)) : ""; return; }
    if (!cell.manual || n !== num(cell.hours)) onSet(row.project_id, cell.day, n);
  }

  return (
    <div className="mt-4 border-t border-border pt-4">
      <p className="text-xs text-muted-foreground mb-2">
        En gris, el reparto automático. Escribe un número para fijar las horas a mano (se resalta); bórralo para volver a automático.
      </p>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[34rem] text-sm">
          <caption className="sr-only">Horas por proyecto y día, semana del {shortDate(week.week_start)}</caption>
          <thead>
            <tr className="text-xs text-muted-foreground">
              <th scope="col" className="text-left font-semibold py-1.5 pr-2">Proyecto</th>
              {week.days.map((d, i) => (
                <th key={d.day} scope="col" title={d.holiday ?? undefined} className={"font-semibold px-1 w-20 " + (d.holiday ? "bg-muted rounded-t-lg" : "")}>{WEEKDAYS[i]}<span className="block font-normal">{shortDate(d.day)}</span>{d.holiday && <span className="block text-[10px] font-normal">festivo</span>}</th>
              ))}
              <th scope="col" className="font-semibold px-1 text-right">Total</th>
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 && (
              <tr><td colSpan={7} className="py-3 text-muted-foreground">No hay proyectos programados esta semana.</td></tr>
            )}
            {rows.map((row) => (
              <tr key={row.project_id} className="border-t border-border">
                <th scope="row" className="text-left font-medium text-foreground py-1.5 pr-2">
                  <span className="font-mono text-xs text-muted-foreground block">{row.code}</span>
                  <span className="block max-w-[14rem] truncate">{row.name}</span>
                </th>
                {row.days.map((c) => (
                  <td key={c.day} className="px-1 text-center">
                    <input
                      key={`${c.day}-${c.manual}-${c.hours}`}
                      type="text" inputMode="decimal" disabled={saving}
                      defaultValue={c.manual ? String(num(c.hours)) : ""}
                      placeholder={String(num(c.hours))}
                      aria-label={`Horas de ${row.code} el ${shortDate(c.day)}${c.manual ? " (manual)" : " (automático)"}`}
                      onBlur={(e) => commit(row, c, e.target.value, e.target)}
                      onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }}
                      className={"w-14 text-center px-1 py-1.5 rounded-lg border text-sm tabular-nums bg-background text-foreground " +
                        (c.manual ? "border-[#0A7881] bg-[#0A7881]/10 font-bold" : "border-border")}
                    />
                  </td>
                ))}
                <td className="px-1 text-right font-bold text-foreground tabular-nums">{h(row.days.reduce((a, c) => a + Number(c.hours), 0))}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr className="border-t-2 border-border">
              <th scope="row" className="text-left py-2 pr-2 text-xs text-muted-foreground">Total del día (tope {h(dailyCapacity)})</th>
              {week.days.map((d) => (
                <td key={d.day} className={"px-1 text-center font-bold tabular-nums " + (d.over ? "text-red-600 dark:text-red-400" : "text-foreground")}>
                  {h(d.hours)}{d.over && <span className="sr-only"> excedido</span>}
                </td>
              ))}
              <td className="px-1 text-right font-black text-foreground tabular-nums">{h(week.hours)}</td>
            </tr>
          </tfoot>
        </table>
      </div>
      {available.length > 0 && (
        <label className="mt-3 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          Programar a mano otro proyecto:
          <select
            value="" onChange={(e) => { if (e.target.value) setExtra((x) => [...x, e.target.value]); }}
            className="px-2 py-1.5 border border-border rounded-lg text-sm bg-background text-foreground max-w-full"
          >
            <option value="">Elegir…</option>
            {available.map((p) => <option key={p.project_id} value={p.project_id}>{p.code} — {p.name}</option>)}
          </select>
        </label>
      )}
    </div>
  );
}
