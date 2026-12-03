"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Download, Loader2, Wallet } from "lucide-react";
import { proxyFetch } from "@/lib/proxy-fetch";
import { apiErrorMessage, NETWORK_ERROR_MESSAGE } from "@/lib/errors";

type Level = "normal" | "amber" | "red";

interface Row {
  project_id: string; code: string; name: string; client_id: string; client_name: string;
  concept: "Anticipo" | "Saldo"; amount: string | number; since: string; days: number; level: Level; approx: boolean;
}
interface Data {
  today: string; rows: Row[]; clients: { client_id: string; name: string; due: string | number }[];
  due: string | number; advance_due: string | number; balance_due: string | number; not_due: string | number;
}

const COP = new Intl.NumberFormat("es-CO", { style: "currency", currency: "COP", minimumFractionDigits: 0, maximumFractionDigits: 0 });
const money = (v: string | number) => COP.format(Number(v));
const dayLabel = (iso: string) => iso.split("-").reverse().join("/");

const AGE: Record<Level, { chip: string; label: string }> = {
  normal: { chip: "bg-muted text-foreground", label: "Reciente (hasta 15 días)" },
  amber: { chip: "bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-300", label: "16 a 30 días" },
  red: { chip: "bg-red-100 text-red-700 dark:bg-red-900/40 dark:text-red-300", label: "Más de 30 días" },
};

/** CSV que Excel en español abre en columnas. Los textos que parecen fórmula se neutralizan. */
function toCsv(rows: Row[]): string {
  const cell = (v: string | number) => {
    let s = String(v);
    if (typeof v === "string" && /^[=+\-@\t\r]/.test(s)) s = "'" + s;
    return `"${s.replace(/"/g, '""')}"`;
  };
  const head = ["Cliente", "Código", "Proyecto", "Concepto", "Debe (COP)", "Desde", "Días", "Fecha aproximada"];
  const body = rows.map((r) => [r.client_name, r.code, r.name, r.concept, Math.round(Number(r.amount)), dayLabel(r.since), r.days, r.approx ? "sí" : "no"]);
  return "﻿" + [head, ...body].map((line) => line.map(cell).join(";")).join("\r\n");
}

/** Cartera: quién debe, cuánto y desde cuándo. No envía nada a los clientes. */
export function ReceivablesBoard() {
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [client, setClient] = useState("");

  const load = useCallback(async () => {
    try {
      const res = await proxyFetch("/payments/receivables");
      if (!res.ok) { setError(await apiErrorMessage(res, "No se pudo cargar la cartera.")); return; }
      setData(await res.json());
      setError(null);
    } catch {
      setError(NETWORK_ERROR_MESSAGE);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const rows = (data?.rows ?? []).filter((r) => !client || r.client_id === client);
  const shownTotal = rows.reduce((a, r) => a + Number(r.amount), 0);

  function download() {
    const url = URL.createObjectURL(new Blob([toCsv(rows)], { type: "text/csv;charset=utf-8" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `cartera-sd4a-${data?.today ?? ""}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="p-4 md:p-8 space-y-6 max-w-5xl mx-auto">
      <div>
        <h1 className="text-2xl font-black text-foreground flex items-center gap-2">
          <Wallet className="w-6 h-6" style={{ color: "#0A7881" }} aria-hidden="true" /> Cartera
        </h1>
        <p className="text-sm text-muted-foreground mt-1">
          Anticipos sin cubrir y saldos de proyectos terminados. Es solo informativo: no se envía nada a los clientes.
        </p>
      </div>

      {error && <p role="alert" className="text-sm text-red-600 dark:text-red-400">{error}</p>}
      {!error && data === null && (
        <p className="text-sm text-muted-foreground flex items-center gap-2"><Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" /> Cargando…</p>
      )}

      {data && (
        <>
          <dl className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            <Card label="Por cobrar ahora" value={money(data.due)} strong />
            <Card label="Anticipos pendientes" value={money(data.advance_due)} />
            <Card label="Saldos de terminados" value={money(data.balance_due)} />
            <Card label="Aún no exigible" value={money(data.not_due)} hint="Proyectos sin terminar" />
          </dl>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <label className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
              Cliente
              <select value={client} onChange={(e) => setClient(e.target.value)}
                className="px-3 py-2 border border-border rounded-xl text-sm bg-background text-foreground max-w-full">
                <option value="">Todos ({money(data.due)})</option>
                {data.clients.map((c) => <option key={c.client_id} value={c.client_id}>{c.name} — {money(c.due)}</option>)}
              </select>
            </label>
            <button onClick={download} disabled={rows.length === 0}
              className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-sm font-semibold border border-border text-foreground hover:bg-muted disabled:opacity-40">
              <Download className="w-4 h-4" aria-hidden="true" /> Descargar para Excel
            </button>
          </div>

          <section aria-label="Deudas" className="bg-card border border-border rounded-2xl overflow-x-auto">
            {rows.length === 0 ? (
              <p className="p-6 text-sm text-muted-foreground">No hay nada por cobrar{client ? " a este cliente" : ""}.</p>
            ) : (
              <table className="w-full min-w-[36rem] text-sm">
                <thead>
                  <tr className="text-xs text-muted-foreground text-left">
                    <th scope="col" className="py-3 px-4">Cliente y proyecto</th>
                    <th scope="col" className="py-3 px-2">Concepto</th>
                    <th scope="col" className="py-3 px-2 text-right">Debe</th>
                    <th scope="col" className="py-3 px-4 text-right">Antigüedad</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.project_id} className="border-t border-border align-top">
                      <td className="py-3 px-4">
                        <p className="font-semibold text-foreground">{r.client_name}</p>
                        <Link href={`/dashboard/projects/${r.project_id}`} className="text-xs text-muted-foreground hover:underline">
                          <span className="font-mono">{r.code}</span> · <span className="line-clamp-1 inline">{r.name.slice(0, 70)}{r.name.length > 70 ? "…" : ""}</span>
                        </Link>
                      </td>
                      <td className="py-3 px-2 text-foreground">{r.concept}</td>
                      <td className="py-3 px-2 text-right font-bold text-foreground tabular-nums">{money(r.amount)}</td>
                      <td className="py-3 px-4 text-right">
                        <span className={`inline-block px-2 py-0.5 rounded-full text-xs font-bold tabular-nums ${AGE[r.level].chip}`}>
                          {r.days} {r.days === 1 ? "día" : "días"}
                        </span>
                        <p className="text-[11px] text-muted-foreground mt-1">desde {dayLabel(r.since)}{r.approx ? " (aproximada)" : ""}</p>
                      </td>
                    </tr>
                  ))}
                </tbody>
                <tfoot>
                  <tr className="border-t-2 border-border">
                    <th scope="row" colSpan={2} className="py-3 px-4 text-left text-muted-foreground text-xs">Total mostrado</th>
                    <td className="py-3 px-2 text-right font-black text-foreground tabular-nums">{money(shownTotal)}</td>
                    <td />
                  </tr>
                </tfoot>
              </table>
            )}
          </section>

          <p className="text-xs text-muted-foreground flex flex-wrap gap-x-4 gap-y-1" aria-label="Leyenda">
            {(Object.keys(AGE) as Level[]).map((l) => (
              <span key={l} className={`px-2 py-0.5 rounded-full ${AGE[l].chip}`}>{AGE[l].label}</span>
            ))}
          </p>
        </>
      )}
    </div>
  );
}

function Card({ label, value, hint, strong }: { label: string; value: string; hint?: string; strong?: boolean }) {
  return (
    <div className={"bg-card border rounded-2xl p-4 " + (strong ? "border-[#0A7881]" : "border-border")}>
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="mt-1 text-lg md:text-xl font-black text-foreground tabular-nums break-words">{value}</dd>
      {hint && <dd className="text-[11px] text-muted-foreground">{hint}</dd>}
    </div>
  );
}
