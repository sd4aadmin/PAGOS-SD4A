"use client";

import { useCallback, useEffect, useState } from "react";
import { ListChecks, Loader2 } from "lucide-react";
import { proxyFetch } from "@/lib/proxy-fetch";
import { apiErrorMessage, NETWORK_ERROR_MESSAGE } from "@/lib/errors";

interface MineItem {
  item_id: string;
  project_id: string;
  project_code: string;
  project_name: string;
  path: string;
  percent: number;
  estimated_hours: string | number | null;
  pending_hours: string | number;
  project_start: string | null;
  project_end: string | null;
  overdue: boolean;
}

// "2026-12-04" → "4 dic 2026", sin pasar por Date (evita el corrimiento de zona horaria)
const MONTHS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
function dateLabel(iso: string | null) {
  if (!iso) return "sin definir";
  const [y, m, d] = iso.split("-").map(Number);
  return `${d} ${MONTHS[m - 1]} ${y}`;
}
const hours = (v: string | number | null) => (v === null ? "—" : `${Number(Number(v).toFixed(1))} h`);

/** Ítems de checklist asignados al ingeniero, agrupados por proyecto. Solo el % es editable. */
export function MyItems() {
  const [items, setItems] = useState<MineItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await proxyFetch("/progress/mine");
      if (!res.ok) { setError(await apiErrorMessage(res, "No se pudieron cargar tus ítems.")); return; }
      setItems(await res.json());
      setError(null);
    } catch {
      setError(NETWORK_ERROR_MESSAGE);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const groups = new Map<string, { code: string; name: string; items: MineItem[] }>();
  (items ?? []).forEach((i) => {
    const g = groups.get(i.project_id) ?? { code: i.project_code, name: i.project_name, items: [] };
    g.items.push(i);
    groups.set(i.project_id, g);
  });

  return (
    <div className="p-4 md:p-8 space-y-6 max-w-3xl mx-auto">
      <div>
        <h1 className="text-2xl font-black text-foreground flex items-center gap-2">
          <ListChecks className="w-6 h-6" style={{ color: "#0A7881" }} aria-hidden="true" /> Mis ítems
        </h1>
        <p className="text-sm text-muted-foreground mt-1">Marca como hecho lo que vayas terminando.</p>
      </div>

      {error && <p role="alert" className="text-sm text-red-600 dark:text-red-400">{error}</p>}
      {!error && items === null && (
        <p className="text-sm text-muted-foreground flex items-center gap-2"><Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" /> Cargando…</p>
      )}
      {items && items.length === 0 && (
        <div className="bg-card border border-border rounded-2xl p-6 text-sm text-muted-foreground">
          No tienes ítems asignados por ahora. Cuando el administrador te asigne uno, aparecerá aquí.
        </div>
      )}

      {[...groups.entries()].map(([projectId, g]) => (
        <section key={projectId} aria-label={g.code} className="bg-card border border-border rounded-2xl p-5">
          <h2 className="font-bold text-foreground">
            <span className="font-mono text-xs px-2 py-0.5 rounded-full bg-muted mr-2">{g.code}</span>{g.name}
          </h2>
          <p className="mt-1 text-xs text-muted-foreground">
            Etapa: del <strong className="text-foreground">{dateLabel(g.items[0].project_start)}</strong> al{" "}
            <strong className="text-foreground">{dateLabel(g.items[0].project_end)}</strong>
          </p>
          <div className="divide-y divide-border mt-2">
            {g.items.map((i) => <ItemRow key={i.item_id} item={i} onSaved={load} />)}
          </div>
        </section>
      ))}
    </div>
  );
}

function ItemRow({ item, onSaved }: { item: MineItem; onSaved: () => void }) {
  const [done, setDone] = useState(item.percent >= 100);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // si el servidor devuelve otro valor (otra pestaña, otro usuario), se sincroniza
  useEffect(() => { setDone(item.percent >= 100); }, [item.percent]);

  async function toggle(next: boolean) {
    setDone(next);
    setSaving(true);
    setError(null);
    try {
      const res = await proxyFetch(`/progress/items/${item.item_id}/percent`, {
        method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ percent: next ? 100 : 0 }),
      });
      if (!res.ok) { setError(await apiErrorMessage(res, "No se pudo guardar.")); setDone(!next); return; }
      onSaved();
    } catch {
      setError(NETWORK_ERROR_MESSAGE);
      setDone(!next);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="py-3">
      <label className="flex items-center gap-3 cursor-pointer">
        <input
          type="checkbox" checked={done} disabled={saving} onChange={(e) => toggle(e.target.checked)}
          aria-label={`Marcar ${item.path} como hecho`}
          className="w-5 h-5 rounded accent-[#0A7881] cursor-pointer disabled:opacity-60"
        />
        <span className="flex-1 min-w-0">
          <span className={"block text-sm font-semibold " + (done ? "text-muted-foreground line-through" : "text-foreground")}>{item.path}</span>
          <span className="block text-xs text-muted-foreground">
            Horas estimadas: {hours(item.estimated_hours)}
            {!done && item.percent > 0 && ` · registrado ${item.percent} %`}
          </span>
        </span>
        {item.overdue && (
          <span className="px-2 py-0.5 rounded-full text-xs font-bold bg-red-100 text-red-700 dark:bg-red-900/30 dark:text-red-300">Vencido</span>
        )}
        {saving && <Loader2 className="w-4 h-4 animate-spin text-muted-foreground" aria-label="Guardando" />}
      </label>
      {error && <p role="alert" className="mt-1 text-sm text-red-600 dark:text-red-400">{error}</p>}
    </div>
  );
}
