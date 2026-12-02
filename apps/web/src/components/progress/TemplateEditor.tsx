"use client";

import { useCallback, useEffect, useState } from "react";
import { ListChecks, Loader2 } from "lucide-react";
import { proxyFetch } from "@/lib/proxy-fetch";
import { apiErrorMessage, NETWORK_ERROR_MESSAGE } from "@/lib/errors";
import type { Checklist } from "@/types/project";
import { ProgressTree, type ItemPatch } from "@/components/progress/ProgressTree";

/** Editor de la plantilla base del checklist: fases, subfases y pesos que se copian a cada proyecto nuevo. */
export function TemplateEditor() {
  const [data, setData] = useState<Checklist | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await proxyFetch("/progress/template");
      if (!res.ok) { setError(await apiErrorMessage(res, "No se pudo cargar la plantilla.")); return; }
      setData({ ...(await res.json()), total: null });
      setError(null);
    } catch {
      setError(NETWORK_ERROR_MESSAGE);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  async function write(path: string, method: string, body: unknown, fallback: string): Promise<string | null> {
    try {
      const res = await proxyFetch(`/progress/template${path}`, {
        method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
      });
      if (!res.ok) return await apiErrorMessage(res, fallback);
      await load();
      return null;
    } catch {
      return NETWORK_ERROR_MESSAGE;
    }
  }

  return (
    <div className="p-4 md:p-8 space-y-6 max-w-4xl mx-auto">
      <div>
        <h1 className="text-2xl font-black text-foreground flex items-center gap-2">
          <ListChecks className="w-6 h-6" style={{ color: "#0A7881" }} aria-hidden="true" /> Plantilla de avance
        </h1>
        <p className="text-sm text-muted-foreground mt-1">
          Fases y pesos que se copian al checklist de cada proyecto al activarlo. Los cambios afectan solo a proyectos nuevos.
        </p>
      </div>

      <section aria-label="Fases de la plantilla" className="bg-card border border-border rounded-2xl p-5">
        {error && <p role="alert" className="text-sm text-red-600 dark:text-red-400">{error}</p>}
        {!error && data === null && (
          <p className="text-sm text-muted-foreground flex items-center gap-2"><Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" /> Cargando…</p>
        )}
        {data && (
          <ProgressTree
            items={data.items}
            engineers={[]}
            weightsOk={data.weights_ok}
            hiddenFields={["responsible_id", "estimated_hours", "target_date", "percent"]}
            renamable
            onChange={(id: string, p: ItemPatch) => write(`/items/${id}`, "PATCH", { name: p.name, active: p.active }, "No se pudo guardar el cambio.")}
            onSaveWeights={(parentId, weights) => write("/weights", "PUT", { parent_id: parentId, weights }, "No se pudieron guardar los pesos.")}
            onAdd={(parentId, name) => write("/items", "POST", { name, parent_id: parentId }, "No se pudo agregar el ítem.")}
          />
        )}
      </section>
    </div>
  );
}
