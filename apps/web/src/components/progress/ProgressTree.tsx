"use client";

import { useMemo, useState } from "react";
import { AlertTriangle, EyeOff, Eye, Loader2, Plus } from "lucide-react";
import type { ChecklistItem, EngineerOption } from "@/types/project";

export type ItemField = "weight" | "responsible_id" | "estimated_hours" | "target_date" | "percent";

export interface ItemPatch {
  name?: string;
  responsible_id?: string | null;
  estimated_hours?: number | null;
  target_date?: string | null;
  active?: boolean;
  percent?: number;
}

interface Props {
  items: ChecklistItem[];
  engineers: EngineerOption[];
  weightsOk: Record<string, boolean>;
  /** Campos que se muestran pero no se pueden editar (p. ej. el ingeniero ve fecha y horas). */
  readOnlyFields?: ItemField[];
  /** Campos que no existen en este árbol (la plantilla no tiene responsable, horas, fecha ni %). */
  hiddenFields?: ItemField[];
  /** Permite limitar el % a ciertos ítems (el ingeniero solo edita los suyos). */
  canEditPercent?: (item: ChecklistItem) => boolean;
  /** El nombre se edita en la fila (plantilla). */
  renamable?: boolean;
  /** Devuelven un mensaje de error del servidor, o null si salió bien. */
  onChange: (itemId: string, patch: ItemPatch) => Promise<string | null>;
  onSaveWeights: (parentId: string | null, weights: { id: string; weight: number }[]) => Promise<string | null>;
  onAdd?: (parentId: string | null, name: string) => Promise<string | null>;
}

const num = (v: string | number | null | undefined) => (v === null || v === undefined || v === "" ? 0 : Number(v));
const fmt = (n: number) => (Number.isInteger(n) ? String(n) : n.toFixed(1));

export function ProgressTree({
  items, engineers, weightsOk, readOnlyFields = [], hiddenFields = [], renamable = false, canEditPercent, onChange, onSaveWeights, onAdd,
}: Props) {
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [levelError, setLevelError] = useState<Record<string, string>>({});
  const [rowError, setRowError] = useState<string | null>(null);
  const [savingLevel, setSavingLevel] = useState<string | null>(null);
  const [adding, setAdding] = useState<string | null>(null); // clave del nivel con el campo "nuevo ítem" abierto
  const [newName, setNewName] = useState("");

  const roots = useMemo(() => items.filter((i) => i.parent_id === null).sort((a, b) => a.sort_order - b.sort_order), [items]);
  const childrenOf = (id: string) => items.filter((i) => i.parent_id === id).sort((a, b) => a.sort_order - b.sort_order);

  const editable = (f: ItemField) => !readOnlyFields.includes(f);
  const shown = (f: ItemField) => !hiddenFields.includes(f);
  const keyOf = (parentId: string | null) => parentId ?? "root";
  const weightOf = (i: ChecklistItem) => drafts[i.id] ?? String(num(i.weight));

  function levelSum(siblings: ChecklistItem[]) {
    return siblings.filter((s) => s.active).reduce((acc, s) => acc + (Number(weightOf(s)) || 0), 0);
  }
  const dirty = (siblings: ChecklistItem[]) => siblings.some((s) => drafts[s.id] !== undefined && Number(drafts[s.id]) !== num(s.weight));

  async function patch(item: ChecklistItem, p: ItemPatch) {
    setRowError(null);
    const err = await onChange(item.id, p);
    if (err) setRowError(`${item.name}: ${err}`);
  }

  async function saveLevel(parentId: string | null, siblings: ChecklistItem[]) {
    const k = keyOf(parentId);
    setSavingLevel(k);
    setLevelError((e) => ({ ...e, [k]: "" }));
    const weights = siblings.filter((s) => s.active).map((s) => ({ id: s.id, weight: Number(weightOf(s)) || 0 }));
    const err = await onSaveWeights(parentId, weights);
    setSavingLevel(null);
    if (err) { setLevelError((e) => ({ ...e, [k]: err })); return; }
    setDrafts((d) => { const next = { ...d }; siblings.forEach((s) => delete next[s.id]); return next; });
  }

  async function submitNew(parentId: string | null) {
    const name = newName.trim();
    if (!name || !onAdd) return;
    const err = await onAdd(parentId, name);
    if (err) { setLevelError((e) => ({ ...e, [keyOf(parentId)]: err })); return; }
    setNewName("");
    setAdding(null);
  }

  function row(item: ChecklistItem, depth: number) {
    const leaf = item.is_leaf !== false;
    const pct = num(item.percent);
    return (
      <div key={item.id} className={"py-3 " + (depth ? "pl-4 sm:pl-8 border-l border-border ml-2" : "")}>
        <div className={"flex flex-wrap items-center gap-x-3 gap-y-2 " + (item.active ? "" : "opacity-50")}>
          <div className="min-w-[8rem] flex-1">
            {renamable ? (
              <input
                defaultValue={item.name} key={`n-${item.id}-${item.name}`} maxLength={120} aria-label={`Nombre de ${item.name}`}
                onBlur={(e) => { const v = e.target.value.trim(); if (v && v !== item.name) patch(item, { name: v }); }}
                className="w-full px-2 py-1 -ml-2 border border-transparent hover:border-border focus:border-[#0A7881] rounded-lg text-sm font-semibold text-foreground bg-transparent"
              />
            ) : (
              <p className={"text-sm font-semibold text-foreground " + (item.active ? "" : "line-through")}>{item.name}</p>
            )}
            {shown("percent") && (
              <div className="mt-1.5 flex items-center gap-2">
                <div className="flex-1 bg-muted rounded-full h-2 overflow-hidden" role="progressbar"
                  aria-label={`Avance de ${item.name}`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(pct)}>
                  <div className="h-2 rounded-full" style={{ width: `${Math.min(100, pct)}%`, background: "linear-gradient(90deg,#0A7881,#9BE3BF)" }} />
                </div>
                <span className="text-xs font-bold text-foreground w-10 text-right tabular-nums">{fmt(pct)}%</span>
              </div>
            )}
          </div>

          <label className="text-xs text-muted-foreground">
            <span className="block">Peso %</span>
            <input
              type="number" min={0} max={100} step="0.01" inputMode="decimal" aria-label={`Peso de ${item.name}`}
              value={weightOf(item)} disabled={!editable("weight") || !item.active}
              onChange={(e) => setDrafts((d) => ({ ...d, [item.id]: e.target.value }))}
              className="w-20 px-2 py-1.5 border border-border rounded-lg text-sm bg-background text-foreground tabular-nums disabled:opacity-60"
            />
          </label>

          {shown("responsible_id") && (
            <label className="text-xs text-muted-foreground">
              <span className="block">Responsable</span>
              <select
                aria-label={`Responsable de ${item.name}`} value={item.responsible_id ?? ""}
                disabled={!editable("responsible_id") || !item.active || !leaf}
                onChange={(e) => patch(item, { responsible_id: e.target.value || null })}
                className="w-36 px-2 py-1.5 border border-border rounded-lg text-sm bg-background text-foreground disabled:opacity-60"
              >
                <option value="">Sin asignar</option>
                {engineers.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}
              </select>
            </label>
          )}

          {shown("estimated_hours") && (
            <label className="text-xs text-muted-foreground">
              <span className="block">Horas est.</span>
              <input
                type="number" min={0} max={9999.9} step="0.5" inputMode="decimal" aria-label={`Horas estimadas de ${item.name}`}
                defaultValue={item.estimated_hours ?? ""} key={`h-${item.id}-${item.estimated_hours ?? ""}`}
                disabled={!editable("estimated_hours") || !item.active || !leaf}
                onBlur={(e) => {
                  const v = e.target.value === "" ? null : Number(e.target.value);
                  if (v !== (item.estimated_hours === null || item.estimated_hours === undefined ? null : Number(item.estimated_hours))) patch(item, { estimated_hours: v });
                }}
                className="w-20 px-2 py-1.5 border border-border rounded-lg text-sm bg-background text-foreground tabular-nums disabled:opacity-60"
              />
            </label>
          )}

          {shown("target_date") && (
            <label className="text-xs text-muted-foreground">
              <span className="block">Fecha meta</span>
              <input
                type="date" aria-label={`Fecha meta de ${item.name}`}
                defaultValue={item.target_date ?? ""} key={`d-${item.id}-${item.target_date ?? ""}`}
                disabled={!editable("target_date") || !item.active || !leaf}
                onBlur={(e) => { const v = e.target.value || null; if (v !== (item.target_date ?? null)) patch(item, { target_date: v }); }}
                className="px-2 py-1.5 border border-border rounded-lg text-sm bg-background text-foreground disabled:opacity-60"
              />
            </label>
          )}

          {shown("percent") && leaf && item.active && (
            <label className="text-xs text-muted-foreground">
              <span className="block">% avance</span>
              <input
                type="number" min={0} max={100} step={1} inputMode="numeric" aria-label={`Porcentaje de avance de ${item.name}`}
                defaultValue={Math.round(pct)} key={`p-${item.id}-${Math.round(pct)}`} disabled={!editable("percent") || (canEditPercent ? !canEditPercent(item) : false)}
                onBlur={(e) => {
                  const v = Math.max(0, Math.min(100, Math.round(Number(e.target.value) || 0)));
                  if (v !== Math.round(pct)) patch(item, { percent: v });
                }}
                className="w-16 px-2 py-1.5 border border-border rounded-lg text-sm bg-background text-foreground tabular-nums disabled:opacity-60"
              />
            </label>
          )}

          {editable("weight") && (
            <button
              type="button" onClick={() => patch(item, { active: !item.active })}
              aria-label={item.active ? `Desactivar ${item.name}` : `Reactivar ${item.name}`}
              title={item.active ? "Desactivar (deja de contar en el avance)" : "Reactivar"}
              className="p-1.5 rounded-lg text-muted-foreground hover:bg-muted self-end"
            >
              {item.active ? <EyeOff className="w-4 h-4" aria-hidden="true" /> : <Eye className="w-4 h-4" aria-hidden="true" />}
            </button>
          )}
        </div>
      </div>
    );
  }

  function level(parentId: string | null, siblings: ChecklistItem[], depth: number, label: string) {
    const k = keyOf(parentId);
    const sum = levelSum(siblings);
    const bad = sum !== 100 && siblings.some((s) => s.active);
    const serverBad = weightsOk[k] === false;
    const hasDraft = dirty(siblings);
    return (
      <div key={`level-${k}`} className={depth ? "mt-1" : ""}>
        <div className="divide-y divide-border">
          {siblings.map((s) => (
            <div key={s.id}>
              {row(s, depth)}
              {childrenOf(s.id).length > 0 && level(s.id, childrenOf(s.id), 1, s.name)}
            </div>
          ))}
        </div>

        <div className={"flex flex-wrap items-center gap-2 text-xs " + (depth ? "pl-4 sm:pl-8 ml-2" : "") + " py-2"}>
          {(bad || serverBad) && (
            <span role="alert" className="flex items-center gap-1.5 font-semibold text-red-600 dark:text-red-400">
              <AlertTriangle className="w-3.5 h-3.5" aria-hidden="true" />
              {`Los pesos de «${label}» suman ${fmt(sum)}; deben sumar 100.`}
            </span>
          )}
          {editable("weight") && hasDraft && (
            <button
              type="button" onClick={() => saveLevel(parentId, siblings)} disabled={savingLevel === k}
              className="px-3 py-1.5 rounded-lg text-white font-semibold flex items-center gap-1.5 disabled:opacity-50"
              style={{ background: "linear-gradient(135deg,#0A7881,#68B2B7)" }}
            >
              {savingLevel === k && <Loader2 className="w-3 h-3 animate-spin" aria-hidden="true" />} Guardar pesos
            </button>
          )}
          {onAdd && (adding === k ? (
            <span className="flex items-center gap-1.5">
              <input
                autoFocus value={newName} onChange={(e) => setNewName(e.target.value)} maxLength={120}
                aria-label="Nombre del nuevo ítem" placeholder="Nombre del ítem"
                onKeyDown={(e) => { if (e.key === "Enter") submitNew(parentId); if (e.key === "Escape") setAdding(null); }}
                className="px-2 py-1.5 border border-border rounded-lg text-sm bg-background text-foreground"
              />
              <button type="button" onClick={() => submitNew(parentId)} className="px-2.5 py-1.5 rounded-lg border border-border font-semibold hover:bg-muted">Agregar</button>
            </span>
          ) : (
            <button type="button" onClick={() => { setAdding(k); setNewName(""); }}
              className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-dashed border-border text-muted-foreground hover:bg-muted">
              <Plus className="w-3.5 h-3.5" aria-hidden="true" /> {parentId ? "Subfase" : "Fase"}
            </button>
          ))}
          {levelError[k] && <span role="alert" className="text-red-600 dark:text-red-400">{levelError[k]}</span>}
        </div>
      </div>
    );
  }

  return (
    <div>
      {rowError && <p role="alert" className="mb-2 text-sm text-red-600 dark:text-red-400">{rowError}</p>}
      {level(null, roots, 0, "Fases")}
    </div>
  );
}
