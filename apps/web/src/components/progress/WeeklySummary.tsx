"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Loader2 } from "lucide-react";
import { proxyFetch } from "@/lib/proxy-fetch";
import { apiErrorMessage, NETWORK_ERROR_MESSAGE } from "@/lib/errors";

interface Day { day: string; hours: string | number; over: boolean; holiday: string | null }
interface Item { item_id: string; path: string }
interface SummaryProject { project_id: string; code: string; name: string; mine: boolean; hours: string | number; progress: number; end: string | null; overdue: boolean; items: Item[] }
interface Upcoming { project_id: string; code: string; name: string; end: string; days_left: number; progress: number }
interface Summary {
  user_id: string; name: string; week_start: string; week_end: string;
  hours: string | number; capacity: string | number; pending_count: number; overdue_count: number;
  days: Day[]; projects: SummaryProject[]; upcoming: Upcoming[];
  last_week: { start: string; end: string; items: { project_code: string; project_name: string; path: string }[]; changes: { project_code: string; project_name: string; description: string }[] };
}

const MONTHS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
const WEEKDAYS = ["Lun", "Mar", "Mié", "Jue", "Vie"];
// "2026-12-04" → "4 dic", sin pasar por Date (evita el corrimiento de zona horaria)
const shortDate = (iso: string) => { const [, m, d] = iso.split("-").map(Number); return `${d} ${MONTHS[m - 1]}`; };
const num = (v: string | number) => Number(Number(v).toFixed(1)).toLocaleString("es-CO");
const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

/**
 * Semana actual de un ingeniero. Sin `userId` es la propia (puede marcar ítems);
 * con `userId` es la vista del administrador, de solo lectura.
 */
export function WeeklySummary({ userId }: { userId?: string }) {
  const own = !userId;
  const [data, setData] = useState<Summary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState<string[]>([]);
  const [notice, setNotice] = useState("");
  const request = useRef(0);

  const load = useCallback(async () => {
    const mine = ++request.current;
    try {
      const res = await proxyFetch(`/progress/summary${userId ? `?user_id=${encodeURIComponent(userId)}` : ""}`);
      const body = res.ok ? await res.json() : null;
      const message = res.ok ? null : await apiErrorMessage(res, "No se pudo cargar el resumen.");
      if (mine !== request.current) return; // llegó tarde: ya se pidió otro
      if (body) setData(body);
      setError(message);
    } catch {
      if (mine === request.current) setError(NETWORK_ERROR_MESSAGE);
    }
  }, [userId]);

  useEffect(() => { setData(null); setError(null); setNotice(""); load(); }, [load]);

  async function tick(item: Item) {
    setSaving((s) => [...s, item.item_id]);
    setNotice("");
    try {
      const res = await proxyFetch(`/progress/items/${item.item_id}/percent`, {
        method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ percent: 100 }),
      });
      if (!res.ok) { setError(await apiErrorMessage(res, "No se pudo marcar el ítem.")); }
      else { setNotice(`Marcado como hecho: ${item.path}`); await load(); }
    } catch {
      setError(NETWORK_ERROR_MESSAGE);
    } finally {
      setSaving((s) => s.filter((id) => id !== item.item_id));
    }
  }

  if (!data) {
    return error
      ? <p role="alert" className="text-sm text-red-600 dark:text-red-400">{error}</p>
      : <p className="text-sm text-muted-foreground flex items-center gap-2"><Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" /> Cargando…</p>;
  }

  const last = data.last_week;
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">Semana del {shortDate(data.week_start)} al {shortDate(data.week_end)}</p>
      {error && <p role="alert" className="text-sm text-red-600 dark:text-red-400">{error}</p>}
      <p role="status" className={notice ? "text-sm text-emerald-700 dark:text-emerald-300" : "sr-only"}>{notice}</p>

      <dl className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <Figure label="Horas esta semana" value={`${num(data.hours)} h`} note={`de ${num(data.capacity)} h disponibles`} />
        <Figure label="Pendientes" value={String(data.pending_count)} note="ítems de la semana" />
        <Figure label="Entregas en 14 días" value={String(data.upcoming.length)} />
        <Figure label="Atrasados" value={String(data.overdue_count)} note={data.overdue_count ? "entrega vencida" : "al día"} alert={data.overdue_count > 0} />
      </dl>

      <ul aria-label="Horas por día" className="grid grid-cols-5 gap-2">
        {data.days.map((d, i) => (
          <li key={d.day} title={d.holiday ?? undefined}
            className={"rounded-xl border p-2 text-center " + (d.over ? "border-red-500 bg-red-500/10" : d.holiday ? "border-border bg-muted" : "border-border bg-card")}>
            <span className="block text-xs text-muted-foreground">{WEEKDAYS[i]} {shortDate(d.day).split(" ")[0]}</span>
            <span className="block text-lg font-black text-foreground tabular-nums">{num(d.hours)} h</span>
            <span className="block text-[10px] text-muted-foreground truncate">{d.over ? "excedido" : d.holiday ? "festivo" : " "}</span>
          </li>
        ))}
      </ul>

      <section aria-label="Proyectos de la semana" className="space-y-3">
        <h2 className="font-bold text-foreground">{own ? "Mis proyectos de la semana" : "Proyectos de la semana"}</h2>
        {data.projects.length === 0 && (
          <p className="bg-card border border-border rounded-2xl p-5 text-sm text-muted-foreground">No hay trabajo programado esta semana.</p>
        )}
        {data.projects.map((p) => (
          <article key={p.project_id} className="bg-card border border-border rounded-2xl p-4">
            <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
              <h3 className="min-w-0 text-sm font-semibold text-foreground">
                <span className="font-mono text-xs text-muted-foreground mr-2">{p.code}</span>
                {p.mine ? <Link href={`/dashboard/projects/${p.project_id}`} className="hover:underline">{p.name}</Link> : p.name}
              </h3>
              <p className="text-xs text-muted-foreground">
                <strong className="text-foreground tabular-nums">{num(p.hours)} h</strong> · avance {p.progress} % ·{" "}
                {p.end === null ? "sin fecha de entrega" : p.overdue
                  ? <span className="font-semibold text-red-600 dark:text-red-400">vencido el {shortDate(p.end)}</span>
                  : `entrega ${shortDate(p.end)}`}
              </p>
            </div>
            {!p.mine ? (
              <p className="mt-2 text-xs text-muted-foreground">Horas programadas a mano; el proyecto tiene otro responsable.</p>
            ) : p.items.length === 0 ? (
              <p className="mt-2 text-xs text-muted-foreground">Sin checklist activo.</p>
            ) : (
              <ul className="mt-2 divide-y divide-border">
                {p.items.map((i) => (
                  <li key={i.item_id} className="py-1.5 text-sm text-foreground">
                    {own ? (
                      <label className="flex items-center gap-2.5 cursor-pointer">
                        <input type="checkbox" className="w-4 h-4 accent-[#0A7881]" checked={saving.includes(i.item_id)}
                          disabled={saving.includes(i.item_id)} onChange={() => tick(i)} />
                        {i.path}
                      </label>
                    ) : (
                      <span className="flex items-center gap-2.5"><span aria-hidden="true" className="w-1.5 h-1.5 rounded-full bg-muted-foreground shrink-0" />{i.path}</span>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </article>
        ))}
      </section>

      <div className="grid gap-4 md:grid-cols-2">
        <section aria-label="Próximas entregas" className="bg-card border border-border rounded-2xl p-4">
          <h2 className="text-sm font-bold text-foreground">Próximas entregas (14 días)</h2>
          {data.upcoming.length === 0 ? <p className="mt-2 text-sm text-muted-foreground">Ninguna.</p> : (
            <ul className="mt-2 divide-y divide-border text-sm">
              {data.upcoming.map((u) => (
                <li key={u.project_id} className="py-2 flex items-baseline justify-between gap-3">
                  <Link href={`/dashboard/projects/${u.project_id}`} className="min-w-0 hover:underline text-foreground">
                    <span className="font-mono text-xs text-muted-foreground mr-2">{u.code}</span>{u.name}
                  </Link>
                  <span className="shrink-0 text-xs text-muted-foreground">
                    {shortDate(u.end)} · <strong className="text-foreground">{u.days_left === 0 ? "es hoy" : plural(u.days_left, "día", "días")}</strong> · {u.progress} %
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section aria-label="Semana pasada" className="bg-card border border-border rounded-2xl p-4">
          <h2 className="text-sm font-bold text-foreground">{own ? "Lo que hice la semana pasada" : "Lo que hizo la semana pasada"}</h2>
          <p className="text-xs text-muted-foreground">
            Del {shortDate(last.start)} al {shortDate(last.end)} · {plural(last.items.length, "ítem terminado", "ítems terminados")} · {plural(last.changes.length, "solicitud de cambio", "solicitudes de cambio")}
          </p>
          <ul className="mt-2 space-y-1 text-sm text-foreground">
            {last.items.map((i, n) => (
              <li key={`i${n}`} title={i.project_code}><span className="font-semibold mr-2">{i.project_name}</span><span className="text-muted-foreground">{i.path}</span></li>
            ))}
            {last.changes.map((c, n) => (
              <li key={`c${n}`} title={c.project_code} className="line-clamp-2"><span className="font-semibold mr-2">{c.project_name}</span><span className="text-muted-foreground">Cambio: {c.description}</span></li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  );
}

function Figure({ label, value, note, alert }: { label: string; value: string; note?: string; alert?: boolean }) {
  return (
    <div className="bg-card border border-border rounded-2xl p-4">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className={"mt-0.5 text-2xl font-black tabular-nums " + (alert ? "text-red-600 dark:text-red-400" : "text-foreground")}>{value}</dd>
      {note && <dd className="text-[11px] text-muted-foreground">{note}</dd>}
    </div>
  );
}
