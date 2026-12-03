"use client";

import { useEffect, useId, useRef, useState } from "react";
import { ArrowDownRight, ArrowUpRight } from "lucide-react";
import { monotonePath, revenue, type PaymentLite, type RevenueRange } from "@/lib/revenue";

const COP = new Intl.NumberFormat("es-CO", { style: "currency", currency: "COP", minimumFractionDigits: 0, maximumFractionDigits: 0 });
function compact(v: number) {
  if (v >= 1_000_000) return `$ ${(v / 1_000_000).toLocaleString("es-CO", { maximumFractionDigits: 2 })} M`;
  if (v >= 1_000) return `$ ${Math.round(v / 1_000)} mil`;
  return `$ ${Math.round(v)}`;
}
/** Tope "redondo" del eje para que las marcas sean legibles. */
function niceMax(v: number) {
  if (v <= 0) return 1;
  const base = 10 ** Math.floor(Math.log10(v));
  return [1, 2, 2.5, 4, 5, 8, 10].map((m) => m * base).find((m) => m >= v) as number;
}

const RANGES: { id: RevenueRange; label: string }[] = [
  { id: "90d", label: "90 días" }, { id: "6m", label: "6 meses" }, { id: "12m", label: "12 meses" },
];
const H = 220;
const PAD = { top: 12, right: 12, bottom: 26, left: 58 };

/** Recaudo confirmado: cifras clave, línea del periodo y, punteado, el periodo anterior. */
export function RevenueChart({ payments }: { payments: PaymentLite[] }) {
  const [range, setRange] = useState<RevenueRange>("6m");
  const [hover, setHover] = useState<number | null>(null);
  const [width, setWidth] = useState(640);
  const box = useRef<HTMLDivElement>(null);
  const gradient = useId();
  const data = revenue(payments, range);

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.max(260, entry.contentRect.width)));
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const n = data.points.length;
  const max = niceMax(Math.max(...data.points.map((p) => Math.max(p.value, p.previous))));
  const innerW = width - PAD.left - PAD.right;
  const innerH = H - PAD.top - PAD.bottom;
  const x = (i: number) => PAD.left + (n > 1 ? (i * innerW) / (n - 1) : innerW / 2);
  const y = (v: number) => PAD.top + innerH * (1 - v / max);
  const line = monotonePath(data.points.map((p, i) => ({ x: x(i), y: y(p.value) })));
  const before = monotonePath(data.points.map((p, i) => ({ x: x(i), y: y(p.previous) })));
  const every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor(innerW / 64))));
  const empty = data.total === 0 && data.previousTotal === 0;
  const tip = hover === null ? null : data.points[hover];
  const unit = data.unit === "mes" ? "mes" : "semana";

  function move(clientX: number, left: number) {
    const i = Math.round(((clientX - left - PAD.left) / innerW) * (n - 1));
    setHover(Math.max(0, Math.min(n - 1, i)));
  }

  return (
    <section aria-labelledby="revenue-title" className="bg-card rounded-2xl border border-border card-elevated p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 id="revenue-title" className="font-bold text-foreground text-sm">Recaudo confirmado</h2>
          <p className="text-xs text-muted-foreground">Pagos confirmados, comparados con el periodo anterior</p>
        </div>
        <div role="group" aria-label="Periodo" className="flex bg-muted rounded-full p-0.5">
          {RANGES.map((r) => (
            <button key={r.id} type="button" aria-pressed={range === r.id} onClick={() => { setRange(r.id); setHover(null); }}
              className={"px-3 py-1 rounded-full text-xs font-semibold transition-colors " +
                (range === r.id ? "bg-card text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground")}>
              {r.label}
            </button>
          ))}
        </div>
      </div>

      <dl className="grid grid-cols-2 md:grid-cols-4 gap-x-4 gap-y-3 mt-4">
        <Stat label="Recaudado" value={COP.format(data.total)} />
        <Stat label={`Promedio por ${unit}`} value={COP.format(data.average)} />
        <Stat label={data.unit === "mes" ? "Mejor mes" : "Mejor semana"} value={data.best ? compact(data.best.value) : "—"} note={data.best?.title} />
        <div>
          <dt className="text-xs text-muted-foreground">Frente al periodo anterior</dt>
          <dd className="mt-0.5 flex items-center gap-1 text-lg font-black text-foreground tabular-nums">
            {data.change === null ? "—" : (
              <>
                {data.change >= 0
                  ? <ArrowUpRight className="w-4 h-4 text-emerald-600" aria-hidden="true" />
                  : <ArrowDownRight className="w-4 h-4 text-red-600" aria-hidden="true" />}
                {data.change >= 0 ? "+" : ""}{Math.round(data.change)} %
              </>
            )}
          </dd>
          <dd className="text-[11px] text-muted-foreground">{data.change === null ? "Sin recaudo antes" : `Antes: ${compact(data.previousTotal)}`}</dd>
        </div>
      </dl>

      <div ref={box} className="relative mt-3 text-[#008C99] dark:text-[#22A5AF]">
        {empty ? (
          <p className="text-sm text-muted-foreground text-center py-16">Todavía no hay pagos confirmados en este periodo.</p>
        ) : (
          <svg
            width={width} height={H} role="img" tabIndex={0} className="block max-w-full outline-none focus-visible:ring-2 focus-visible:ring-[#008C99] rounded-lg"
            aria-label={`Recaudo por ${unit}: ${COP.format(data.total)} en el periodo. Usa las flechas para recorrerlo.`}
            onPointerMove={(e) => move(e.clientX, e.currentTarget.getBoundingClientRect().left)}
            onPointerLeave={() => setHover(null)}
            onKeyDown={(e) => {
              if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
              e.preventDefault();
              setHover((h) => Math.max(0, Math.min(n - 1, (h ?? n - 1) + (e.key === "ArrowRight" ? 1 : -1))));
            }}
            onBlur={() => setHover(null)}
          >
            <defs>
              <linearGradient id={gradient} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="currentColor" stopOpacity="0.24" />
                <stop offset="100%" stopColor="currentColor" stopOpacity="0.02" />
              </linearGradient>
            </defs>
            {[0, 0.25, 0.5, 0.75, 1].map((t) => (
              <g key={t}>
                <line x1={PAD.left} x2={width - PAD.right} y1={y(max * t)} y2={y(max * t)} className="stroke-border" strokeWidth={1} />
                <text x={PAD.left - 8} y={y(max * t) + 3.5} textAnchor="end" className="fill-muted-foreground text-[10px] tabular-nums">{compact(max * t)}</text>
              </g>
            ))}
            {data.points.map((p, i) => ((n - 1 - i) % every === 0 ? (
              <text key={p.title} x={x(i)} y={H - 8} textAnchor={i === n - 1 ? "end" : "middle"} className="fill-muted-foreground text-[10px]">{p.label}</text>
            ) : null))}
            <path d={`${line} L ${x(n - 1)} ${y(0)} L ${x(0)} ${y(0)} Z`} fill={`url(#${gradient})`} />
            <path d={before} fill="none" className="stroke-muted-foreground" strokeWidth={1.5} strokeDasharray="3 4" strokeLinecap="round" />
            <path d={line} fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" />
            {hover !== null && (
              <g>
                <line x1={x(hover)} x2={x(hover)} y1={PAD.top} y2={y(0)} className="stroke-muted-foreground" strokeWidth={1} />
                <circle cx={x(hover)} cy={y(data.points[hover].previous)} r={3.5} className="fill-muted-foreground stroke-card" strokeWidth={2} />
                <circle cx={x(hover)} cy={y(data.points[hover].value)} r={4.5} fill="currentColor" className="stroke-card" strokeWidth={2} />
              </g>
            )}
          </svg>
        )}
        {tip && hover !== null && (
          <div role="status" className="pointer-events-none absolute top-0 z-10 rounded-xl border border-border bg-card px-3 py-2 shadow-lg text-xs"
            style={{ left: Math.max(0, Math.min(width - 176, x(hover) + (x(hover) > width / 2 ? -188 : 12))), width: 176 }}>
            <p className="font-semibold text-foreground">{tip.title}</p>
            <p className="mt-1 flex justify-between gap-2"><span className="text-muted-foreground">Recaudo</span><strong className="text-foreground tabular-nums">{COP.format(tip.value)}</strong></p>
            <p className="flex justify-between gap-2"><span className="text-muted-foreground">Antes</span><span className="text-foreground tabular-nums">{COP.format(tip.previous)}</span></p>
          </div>
        )}
      </div>

      <div className="mt-1 flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
        <p className="flex items-center gap-4">
          <span className="flex items-center gap-1.5"><span className="inline-block w-4 h-0.5 bg-[#008C99] dark:bg-[#22A5AF]" aria-hidden="true" /> Este periodo</span>
          <span className="flex items-center gap-1.5"><span className="inline-block w-4 border-t-2 border-dotted border-muted-foreground" aria-hidden="true" /> Periodo anterior</span>
        </p>
        <details className="w-full sm:w-auto">
          <summary className="cursor-pointer hover:text-foreground">Ver como tabla</summary>
          <table className="mt-2 w-full sm:min-w-[20rem] text-xs">
            <thead><tr className="text-left"><th scope="col" className="py-1">Periodo</th><th scope="col" className="text-right">Recaudo</th><th scope="col" className="text-right">Antes</th></tr></thead>
            <tbody>
              {data.points.map((p) => (
                <tr key={p.title} className="border-t border-border text-foreground">
                  <td className="py-1">{p.title}</td><td className="text-right tabular-nums">{COP.format(p.value)}</td><td className="text-right tabular-nums">{COP.format(p.previous)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      </div>
    </section>
  );
}

function Stat({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div>
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="mt-0.5 text-lg font-black text-foreground tabular-nums break-words">{value}</dd>
      {note && <dd className="text-[11px] text-muted-foreground">{note}</dd>}
    </div>
  );
}
