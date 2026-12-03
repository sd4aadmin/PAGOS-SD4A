"use client";

import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, Clock, Loader2, Users } from "lucide-react";
import { proxyFetch } from "@/lib/proxy-fetch";
import { apiErrorMessage, NETWORK_ERROR_MESSAGE } from "@/lib/errors";

type Level = "green" | "amber" | "red";

interface Week { week_start: string; hours: string | number; level: Level }
interface Engineer { user_id: string; name: string; weekly_capacity: string | number; weeks: Week[]; overdue_items: number }
interface Workload {
  today: string;
  engineers: Engineer[];
  alerts: {
    unassigned_projects: { project_code: string; missing: string[] }[];
    overdue_count: number;
    behind_schedule: { project_code: string; progress: number; expected: number }[];
  };
}

const LEVEL_STYLE: Record<Level, { bar: string; text: string; label: string }> = {
  green: { bar: "bg-emerald-500", text: "text-emerald-700 dark:text-emerald-300", label: "Con holgura" },
  amber: { bar: "bg-amber-500", text: "text-amber-700 dark:text-amber-300", label: "Al límite" },
  red: { bar: "bg-red-500", text: "text-red-700 dark:text-red-300", label: "Sobrecargado" },
};

const MONTHS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
function shortDate(iso: string) {
  const [, m, d] = iso.split("-").map(Number);
  return `${d} ${MONTHS[m - 1]}`;
}
const h = (v: string | number) => `${Number(Number(v).toFixed(1))} h`;

/** Carga de cada ingeniero por semana (6 semanas) y alertas del equipo. Solo administrador. */
export function WorkloadBoard() {
  const [data, setData] = useState<Workload | null>(null);
  const [error, setError] = useState<string | null>(null);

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
    <div className="p-4 md:p-8 space-y-6 max-w-5xl mx-auto">
      <div>
        <h1 className="text-2xl font-black text-foreground flex items-center gap-2">
          <Users className="w-6 h-6" style={{ color: "#0A7881" }} aria-hidden="true" /> Carga del equipo
        </h1>
        <p className="text-sm text-muted-foreground mt-1">
          Horas pendientes de cada ingeniero, repartidas por semana hasta la fecha de entrega de cada proyecto.
        </p>
      </div>

      {error && <p role="alert" className="text-sm text-red-600 dark:text-red-400">{error}</p>}
      {!error && data === null && (
        <p className="text-sm text-muted-foreground flex items-center gap-2"><Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" /> Cargando…</p>
      )}

      {data && (
        <>
          <Alerts alerts={data.alerts} />

          {data.engineers.length === 0 && (
            <p className="text-sm text-muted-foreground">No hay ingenieros activos.</p>
          )}
          <div className="space-y-4">
            {data.engineers.map((e) => <EngineerRow key={e.user_id} engineer={e} onSaved={load} />)}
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
    </div>
  );
}

function Alerts({ alerts }: { alerts: Workload["alerts"] }) {
  const none = alerts.unassigned_projects.length === 0 && alerts.overdue_count === 0 && alerts.behind_schedule.length === 0;
  if (none) {
    return <p className="text-sm text-emerald-700 dark:text-emerald-300">Sin alertas: todo lo que está en curso tiene responsable, horas y entrega, y va al ritmo esperado.</p>;
  }
  return (
    <div className="grid gap-3 md:grid-cols-3">
      <section aria-label="Ítems sin completar" className="bg-card border border-border rounded-2xl p-4">
        <h2 className="text-sm font-bold text-foreground flex items-center gap-1.5">
          <AlertTriangle className="w-4 h-4 text-amber-500" aria-hidden="true" /> Sin responsable, horas o entrega
        </h2>
        {alerts.unassigned_projects.length === 0 ? (
          <p className="text-xs text-muted-foreground mt-2">Ninguno.</p>
        ) : (
          <ul className="mt-2 space-y-1.5 text-sm">
            {alerts.unassigned_projects.map((p) => (
              <li key={p.project_code}>
                <span className="font-mono text-xs px-1.5 py-0.5 rounded bg-muted mr-1.5">{p.project_code}</span>
                <span className="text-muted-foreground">falta: {p.missing.map((m) => (m === "fecha" ? "fecha de entrega del proyecto" : m)).join(", ")}</span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-label="Ítems vencidos" className="bg-card border border-border rounded-2xl p-4">
        <h2 className="text-sm font-bold text-foreground flex items-center gap-1.5">
          <Clock className="w-4 h-4 text-red-500" aria-hidden="true" /> Ítems vencidos
        </h2>
        <p className="mt-2 text-2xl font-black text-foreground tabular-nums">{alerts.overdue_count}</p>
        <p className="text-xs text-muted-foreground">La entrega del proyecto ya pasó y no están hechos.</p>
      </section>

      <section aria-label="Avance atrasado" className="bg-card border border-border rounded-2xl p-4">
        <h2 className="text-sm font-bold text-foreground flex items-center gap-1.5">
          <AlertTriangle className="w-4 h-4 text-red-500" aria-hidden="true" /> Avance atrasado
        </h2>
        {alerts.behind_schedule.length === 0 ? (
          <p className="text-xs text-muted-foreground mt-2">Ninguno.</p>
        ) : (
          <ul className="mt-2 space-y-1.5 text-sm">
            {alerts.behind_schedule.map((p) => (
              <li key={p.project_code}>
                <span className="font-mono text-xs px-1.5 py-0.5 rounded bg-muted mr-1.5">{p.project_code}</span>
                <span className="text-muted-foreground">avance {p.progress} % · esperado {p.expected} %</span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

function EngineerRow({ engineer, onSaved }: { engineer: Engineer; onSaved: () => void }) {
  const capacity = Number(engineer.weekly_capacity);
  const [value, setValue] = useState(String(capacity));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => { setValue(String(Number(engineer.weekly_capacity))); }, [engineer.weekly_capacity]);

  async function save() {
    const n = Number(value);
    if (n === capacity) return;
    if (!(n >= 1 && n <= 80)) { setError("La capacidad debe estar entre 1 y 80 horas."); setValue(String(capacity)); return; }
    setSaving(true);
    setError(null);
    try {
      const res = await proxyFetch(`/users/${engineer.user_id}/capacity`, {
        method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ weekly_hours: n }),
      });
      if (!res.ok) { setError(await apiErrorMessage(res, "No se pudo guardar la capacidad.")); setValue(String(capacity)); return; }
      onSaved();
    } catch {
      setError(NETWORK_ERROR_MESSAGE);
    } finally {
      setSaving(false);
    }
  }

  return (
    <section aria-label={engineer.name} className="bg-card border border-border rounded-2xl p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-bold text-foreground">{engineer.name}</h2>
          {engineer.overdue_items > 0 && (
            <p className="text-xs font-semibold text-red-600 dark:text-red-400">
              {engineer.overdue_items} {engineer.overdue_items === 1 ? "ítem vencido" : "ítems vencidos"}
            </p>
          )}
        </div>
        <label className="flex items-center gap-2 text-sm text-muted-foreground">
          Capacidad semanal
          <input
            type="number" min={1} max={80} step="0.5" inputMode="decimal" value={value} aria-label={`Capacidad semanal de ${engineer.name}`}
            onChange={(e) => setValue(e.target.value)} onBlur={save} onKeyDown={(e) => { if (e.key === "Enter") save(); }}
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
          return (
            <li key={w.week_start} className="text-center" aria-label={`Semana del ${shortDate(w.week_start)}: ${h(hours)} de ${h(capacity)}, ${style.label}`}>
              <div className="h-24 bg-muted rounded-lg flex items-end overflow-hidden" aria-hidden="true">
                <div className={`w-full ${style.bar}`} style={{ height: `${Math.min(100, pct)}%` }} />
              </div>
              <p className={`mt-1.5 text-sm font-bold tabular-nums ${style.text}`}>{h(hours)}</p>
              <p className="text-xs text-muted-foreground">{shortDate(w.week_start)}</p>
              <p className="text-[11px] text-muted-foreground tabular-nums">{Math.round(pct)} %</p>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
