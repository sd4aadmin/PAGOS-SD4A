"use client";

import { useCallback, useEffect, useState } from "react";
import { ChevronDown, ChevronRight, ListChecks, Loader2 } from "lucide-react";
import { proxyFetch } from "@/lib/proxy-fetch";
import { apiErrorMessage, NETWORK_ERROR_MESSAGE } from "@/lib/errors";
import { formatDate } from "@/lib/utils";
import type { Checklist, ChecklistHistoryEntry, EngineerOption, ProjectStatus } from "@/types/project";
import { ProgressTree, type ItemPatch } from "@/components/progress/ProgressTree";
import { ActivateProgressModal } from "@/components/progress/ActivateProgressModal";

const FIELD_LABELS: Record<string, string> = {
  percent: "% de avance", weight: "peso", responsible_id: "responsable", estimated_hours: "horas estimadas",
  target_date: "fecha meta", active: "activo", name: "nombre", created: "creado",
};

/** Pestaña "Avance" del proyecto (solo administrador): árbol del checklist, total e historial. */
export function ProgressTab({
  projectId, projectCode, status, engineerName, readOnly = false, userId, onChanged,
}: {
  projectId: string; projectCode: string; status: ProjectStatus; engineerName?: string | null;
  /** Ingeniero asignado: consulta el checklist sin cambiar valores; solo actualiza el % de sus ítems. */
  readOnly?: boolean; userId?: string; onChanged: () => void;
}) {
  const [data, setData] = useState<Checklist | null>(null);
  const [engineers, setEngineers] = useState<EngineerOption[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [showActivate, setShowActivate] = useState(false);
  const [showHistory, setShowHistory] = useState(false);
  const [history, setHistory] = useState<ChecklistHistoryEntry[] | null>(null);
  const [assignMsg, setAssignMsg] = useState<string | null>(null);
  const [assigning, setAssigning] = useState(false);

  const load = useCallback(async () => {
    try {
      const res = await proxyFetch(`/projects/${projectId}/progress`);
      if (!res.ok) { setError(await apiErrorMessage(res, "No se pudo cargar el avance.")); return; }
      setData(await res.json());
      setError(null);
    } catch {
      setError(NETWORK_ERROR_MESSAGE);
    }
  }, [projectId]);

  const loadHistory = useCallback(async () => {
    const res = await proxyFetch(`/projects/${projectId}/progress/history`);
    if (res.ok) setHistory(await res.json());
  }, [projectId]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (readOnly) return; // la lista de cuentas es solo del administrador
    proxyFetch("/users?role=ENGINEER&is_active=true&limit=200")
      .then((r) => r.json())
      .then((d) => setEngineers((d.items ?? d).map((u: { id: string; name: string }) => ({ id: u.id, name: u.name }))))
      .catch(() => {});
  }, [readOnly]);
  useEffect(() => { if (showHistory) loadHistory(); }, [showHistory, loadHistory, data]);

  // Cada escritura devuelve el mensaje del servidor (o null) y refresca el árbol y el proyecto
  async function write(path: string, method: string, body: unknown, fallback: string): Promise<string | null> {
    try {
      const res = await proxyFetch(`/projects/${projectId}/progress${path}`, {
        method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
      });
      if (!res.ok) return await apiErrorMessage(res, fallback);
      await load();
      onChanged();
      return null;
    } catch {
      return NETWORK_ERROR_MESSAGE;
    }
  }

  async function assignEngineer() {
    setAssigning(true);
    setAssignMsg(null);
    try {
      const res = await proxyFetch(`/projects/${projectId}/progress/assign-engineer`, { method: "POST" });
      if (!res.ok) { setAssignMsg(await apiErrorMessage(res, "No se pudo asignar.")); return; }
      const { assigned } = await res.json();
      setAssignMsg(assigned === 0 ? "Todos los ítems ya tienen responsable." : `${assigned} ${assigned === 1 ? "ítem asignado" : "ítems asignados"} a ${engineerName}.`);
      await load();
      onChanged();
    } catch {
      setAssignMsg(NETWORK_ERROR_MESSAGE);
    } finally {
      setAssigning(false);
    }
  }

  async function writeOwnPercent(itemId: string, p: ItemPatch): Promise<string | null> {
    try {
      const res = await proxyFetch(`/progress/items/${itemId}/percent`, {
        method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ percent: p.percent }),
      });
      if (!res.ok) return await apiErrorMessage(res, "No se pudo guardar el avance.");
      await load();
      onChanged();
      return null;
    } catch {
      return NETWORK_ERROR_MESSAGE;
    }
  }

  // Sin acceso a la lista de cuentas, los nombres de responsables salen del propio checklist
  const shownEngineers = readOnly
    ? [...new Map((data?.items ?? []).filter((i) => i.responsible_id)
        .map((i) => [i.responsible_id!, { id: i.responsible_id!, name: i.responsible_name ?? "Ingeniero" }])).values()]
    : engineers;

  const canActivate = status === "PENDING_ADVANCE" || status === "IN_PROGRESS";
  const total = data?.total === null || data?.total === undefined ? null : Number(data.total);

  return (
    <section aria-labelledby="progress-title" className="bg-card border border-border rounded-2xl p-5 space-y-4">
      <div className="flex items-start justify-between gap-3">
        <h3 id="progress-title" className="font-bold text-foreground flex items-center gap-2">
          <ListChecks className="w-4 h-4" style={{ color: "#0A7881" }} aria-hidden="true" /> Avance por checklist
        </h3>
        {total !== null && (
          <p className="text-right">
            <span className="block text-2xl font-black text-foreground tabular-nums">{Math.round(total)}%</span>
            <span className="block text-xs text-muted-foreground">Total del proyecto</span>
          </p>
        )}
      </div>

      {error && <p role="alert" className="text-sm text-red-600 dark:text-red-400">{error}</p>}
      {!error && data === null && (
        <p className="text-sm text-muted-foreground flex items-center gap-2"><Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" /> Cargando…</p>
      )}

      {data && data.items.length === 0 && (
        <div className="space-y-3">
          <p className="text-sm text-muted-foreground">
            {readOnly
              ? "Este proyecto aún no tiene checklist de avance. Lo activa el administrador."
              : canActivate
              ? "Este proyecto aún muestra el avance fijo por estado. Activa el checklist para llevar el avance por fases."
              : "Este proyecto no tiene checklist de avance y ya no está en Anticipo ni En curso."}
          </p>
          {canActivate && !readOnly && (
            <button
              onClick={() => setShowActivate(true)}
              className="px-4 py-2 rounded-xl text-sm font-semibold text-white hover:opacity-90 transition-opacity"
              style={{ background: "linear-gradient(135deg,#0A7881,#68B2B7)" }}
            >
              Activar avance
            </button>
          )}
        </div>
      )}

      {data && data.items.length > 0 && (
        <>
          {readOnly && (
            <p className="text-xs text-muted-foreground">
              Los pesos y responsables los define el administrador. Tú marcas como hecho lo que vayas terminando (menos los ítems a cargo de otro ingeniero).
            </p>
          )}
          {engineerName && !readOnly && (
            <div className="flex flex-wrap items-center gap-3 text-sm">
              <button
                onClick={assignEngineer} disabled={assigning}
                className="px-3 py-1.5 rounded-lg border border-border font-semibold text-foreground hover:bg-muted disabled:opacity-50 flex items-center gap-1.5"
              >
                {assigning && <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />}
                Asignar a {engineerName} los ítems sin responsable
              </button>
              {assignMsg && <span role="status" className="text-muted-foreground">{assignMsg}</span>}
            </div>
          )}
          <ProgressTree
            items={data.items}
            engineers={shownEngineers}
            weightsOk={data.weights_ok}
            readOnlyFields={readOnly ? ["weight", "responsible_id"] : []}
            hiddenFields={["estimated_hours"]}
            canEditPercent={readOnly ? (i) => !i.responsible_id || i.responsible_id === userId : undefined}
            onChange={(id: string, p: ItemPatch) => readOnly ? writeOwnPercent(id, p) : write(`/items/${id}`, "PATCH", p, "No se pudo guardar el cambio.")}
            onSaveWeights={(parentId, weights) => write("/weights", "PUT", { parent_id: parentId, weights }, "No se pudieron guardar los pesos.")}
            onAdd={readOnly ? undefined : (parentId, name) => write("/items", "POST", { name, parent_id: parentId }, "No se pudo agregar el ítem.")}
          />

          {!readOnly && <div className="border-t border-border pt-3">
            <button
              onClick={() => setShowHistory((v) => !v)}
              aria-expanded={showHistory}
              className="flex items-center gap-1.5 text-sm font-semibold text-muted-foreground hover:text-foreground"
            >
              {showHistory ? <ChevronDown className="w-4 h-4" aria-hidden="true" /> : <ChevronRight className="w-4 h-4" aria-hidden="true" />}
              Historial de cambios
            </button>
            {showHistory && (
              <div className="mt-2">
                {history === null && <p className="text-sm text-muted-foreground">Cargando…</p>}
                {history && history.length === 0 && <p className="text-sm text-muted-foreground">Aún no hay cambios.</p>}
                {history && history.length > 0 && (
                  <ul className="divide-y divide-border text-sm">
                    {history.map((h) => (
                      <li key={h.id} className="py-2 flex flex-wrap items-baseline gap-x-2">
                        <span className="font-semibold text-foreground">{h.item_name ?? "Ítem eliminado"}</span>
                        <span className="text-muted-foreground">
                          {FIELD_LABELS[h.field] ?? h.field}: {h.old_value ?? "—"} → <strong className="text-foreground">{h.new_value ?? "—"}</strong>
                        </span>
                        <span className="text-xs text-muted-foreground ml-auto">{h.user_name ?? "Usuario eliminado"} · {formatDate(h.created_at)}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </div>}
        </>
      )}

      {showActivate && (
        <ActivateProgressModal
          projectId={projectId}
          projectCode={projectCode}
          onClose={() => setShowActivate(false)}
          onActivated={async () => { setShowActivate(false); await load(); onChanged(); }}
        />
      )}
    </section>
  );
}
