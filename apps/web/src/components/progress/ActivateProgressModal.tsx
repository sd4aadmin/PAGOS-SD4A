"use client";

import { useState } from "react";
import { Loader2, X } from "lucide-react";
import { proxyFetch } from "@/lib/proxy-fetch";
import { apiErrorMessage, NETWORK_ERROR_MESSAGE } from "@/lib/errors";
import { useDialog } from "@/components/ui/useDialog";

/** Confirma la activación del checklist de avance en un proyecto (copia la plantilla base). */
export function ActivateProgressModal({
  projectId, projectCode, onClose, onActivated,
}: { projectId: string; projectCode: string; onClose: () => void; onActivated: () => void }) {
  const dialog = useDialog(onClose);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function activate() {
    if (saving) return;
    setSaving(true);
    setError(null);
    try {
      const res = await proxyFetch(`/projects/${projectId}/progress/activate`, { method: "POST" });
      if (!res.ok) { setError(await apiErrorMessage(res, "No se pudo activar el avance.")); return; }
      onActivated();
    } catch {
      setError(NETWORK_ERROR_MESSAGE);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div {...dialog.overlayProps} className="modal-overlay fixed inset-0 z-50 flex items-end sm:items-center justify-center p-0 sm:p-4 bg-black/50 backdrop-blur-sm">
      <div {...dialog.panelProps} className="modal-panel outline-none bg-card border border-border rounded-t-2xl sm:rounded-2xl shadow-2xl w-full sm:max-w-md">
        <div className="flex items-center justify-between px-5 py-4 border-b border-border">
          <h2 id={dialog.titleId} className="font-semibold text-foreground">Activar avance por checklist</h2>
          <button onClick={onClose} aria-label="Cerrar" className="p-1.5 rounded-lg hover:bg-muted text-muted-foreground">
            <X className="w-4 h-4" />
          </button>
        </div>
        <div className="p-5 space-y-4">
          <p className="text-sm text-foreground">
            Vas a activar el checklist de <strong>{projectCode}</strong> con las fases de la plantilla base
            (Modelo de análisis, Planos, Memorias y Cantidades).
          </p>
          <p className="text-sm text-muted-foreground">
            El cliente verá el % del checklist desde este momento; carga el avance real enseguida.
          </p>
          {error && <p role="alert" className="text-sm text-red-600 dark:text-red-400">{error}</p>}
          <div className="flex gap-2 pt-1">
            <button onClick={onClose} className="flex-1 py-2.5 border border-border rounded-xl text-sm text-muted-foreground hover:bg-muted transition-colors">
              Cancelar
            </button>
            <button
              onClick={activate} disabled={saving}
              className="flex-1 py-2.5 rounded-xl text-sm font-bold text-white flex items-center justify-center gap-2 disabled:opacity-40 transition-opacity"
              style={{ background: "linear-gradient(135deg,#0A7881,#68B2B7)" }}
            >
              {saving && <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" />}
              Activar avance
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
