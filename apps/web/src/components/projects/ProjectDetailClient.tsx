"use client";

import { proxyFetch } from "@/lib/proxy-fetch";
import { useState, useEffect, useCallback } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowLeft, RefreshCw, Pencil, Trash2, CalendarDays,
  TrendingUp, BadgeCheck, Loader2, Printer, UserPlus, X,
  Users, FolderKanban, ClipboardList, Check,
} from "lucide-react";
import { Project, ProjectStatus, STATUS_LABELS, STATUS_COLORS } from "@/types/project";
import { PaymentsSection } from "@/components/payments/PaymentsSection";
import { ActivityTimeline } from "@/components/activity/ActivityTimeline";
import { ConfirmDeleteModal } from "@/components/ui/ConfirmDeleteModal";
import { apiErrorMessage, NETWORK_ERROR_MESSAGE } from "@/lib/errors";
import FilesSection from "@/components/files/FilesSection";
import { ChangesSection } from "@/components/projects/ChangesSection";
import { ProgressTab } from "@/components/progress/ProgressTab";
import { cn } from "@/lib/utils";

const COP = new Intl.NumberFormat("es-CO", { style: "currency", currency: "COP", minimumFractionDigits: 0 });

function toDateInput(iso: string | null | undefined): string {
  return iso ? iso.slice(0, 10) : "";
}

export function ProjectDetailClient({ projectId, role, userId }: { projectId: string; role: string; userId: string }) {
  const router = useRouter();
  const [project, setProject] = useState<Project | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [showIva, setShowIva] = useState(false);
  const [editDates, setEditDates] = useState(false);
  const [startDate, setStartDate] = useState("");
  const [estimatedDate, setEstimatedDate] = useState("");
  const [datesError, setDatesError] = useState<string | null>(null);
  const [tab, setTab] = useState<"resumen" | "avance">("resumen");

  const isAdmin = role === "ADMIN";
  const canEdit = role === "ADMIN" || role === "ENGINEER";

  // `silent`: refresca los datos sin mostrar el indicador de carga ni mover el scroll
  const load = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    const res = await fetch(`/api/proxy/projects/${projectId}`);
    if (res.ok) {
      const data: Project = await res.json();
      setProject(data);
      setStartDate(toDateInput(data.start_date));
      setEstimatedDate(toDateInput(data.estimated_date));
    }
    setLoading(false);
  }, [projectId]);

  useEffect(() => { load(); }, [load]);

  // Único cambio de estado manual: Terminado (y reabrir). Lo demás se calcula con los pagos.
  async function changeStatus(next: ProjectStatus) {
    setSaving(true);
    await fetch(`/api/proxy/projects/${projectId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status: next }),
    });
    await load(true);
    setSaving(false);
  }

  async function saveDates() {
    setSaving(true);
    setDatesError(null);
    try {
      const res = await fetch(`/api/proxy/projects/${projectId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          start_date: startDate ? new Date(startDate).toISOString() : null,
          estimated_date: estimatedDate ? new Date(estimatedDate).toISOString() : null,
        }),
      });
      if (!res.ok) {
        setDatesError(await apiErrorMessage(res, "No se pudieron guardar las fechas."));
        setSaving(false);
        return;
      }
    } catch {
      setDatesError(NETWORK_ERROR_MESSAGE);
      setSaving(false);
      return;
    }
    setEditDates(false);
    await load();
    setSaving(false);
  }

  async function handleDelete() {
    setDeleting(true);
    setDeleteError(null);
    try {
      const res = await fetch(`/api/proxy/projects/${projectId}`, { method: "DELETE" });
      if (!res.ok && res.status !== 204) {
        setDeleteError(await apiErrorMessage(res, "No se pudo eliminar el proyecto."));
        setDeleting(false);
        return;
      }
    } catch {
      setDeleteError(NETWORK_ERROR_MESSAGE);
      setDeleting(false);
      return;
    }
    router.push("/dashboard/projects");
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center py-32 text-muted-foreground">
        <RefreshCw className="w-5 h-5 animate-spin mr-2" /> Cargando proyecto…
      </div>
    );
  }

  if (!project) {
    return <div className="p-6 text-muted-foreground">Proyecto no encontrado.</div>;
  }

  const advanceAmount = (Number(project.total_value) * project.advance_percent) / 100;
  // El ingeniero asignado ve el checklist (sin cambiar sus valores) y registra solicitudes de cambio
  const isProjectEngineer = role === "ENGINEER" && project.assigned_engineer_id === userId;
  const showTabs = isAdmin || isProjectEngineer;

  return (
    <div className="p-4 md:p-8 space-y-6 max-w-5xl mx-auto">

      {/* ── Navegación ── */}
      <div className="flex items-center justify-between gap-3">
        <button
          onClick={() => router.push("/dashboard/projects")}
          className="flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground transition-colors"
        >
          <ArrowLeft className="w-4 h-4" /> Proyectos
        </button>
        <div className="flex items-center gap-2">
          <button
            onClick={() => window.print()}
            className="hidden sm:flex items-center gap-1.5 px-3 py-2 text-sm text-muted-foreground border border-border rounded-xl hover:bg-muted transition-colors"
          >
            <Printer className="w-3.5 h-3.5" /> Imprimir
          </button>
          {isAdmin && (
            <button
              onClick={() => setConfirmDelete(true)}
              disabled={deleting}
              className="flex items-center gap-1.5 px-3 py-2 text-sm text-red-600 border border-red-200 rounded-xl hover:bg-red-50 disabled:opacity-50 transition-colors"
            >
              {deleting ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Trash2 className="w-3.5 h-3.5" />}
              <span className="hidden sm:inline">Eliminar</span>
            </button>
          )}
        </div>
      </div>

      {/* ── Banner del proyecto ── */}
      <div
        className="relative overflow-hidden rounded-2xl p-6 md:p-8 text-white"
        style={{ background: "linear-gradient(135deg,#0A7881 0%,#068a8a 50%,#9BE3BF 100%)" }}
      >
        <div className="absolute -right-8 -top-8 w-40 h-40 rounded-full opacity-20" style={{ background: "rgba(255,255,255,0.3)" }} />
        <div className="relative z-10">
          <div className="flex flex-wrap items-center gap-2 mb-3">
            <span className="font-mono text-xs px-2.5 py-1 rounded-full font-bold" style={{ background: "rgba(255,255,255,0.15)" }}>
              {project.code}
            </span>
            <span className={cn("px-2.5 py-1 rounded-full text-xs font-semibold", STATUS_COLORS[project.status])}>
              {STATUS_LABELS[project.status]}
            </span>
            {project.fully_paid && project.status !== "DELIVERED" && (
              <span className="px-2.5 py-1 rounded-full text-xs font-semibold bg-emerald-100 text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-300">
                Pagado
              </span>
            )}
          </div>
          <h1 className="text-xl md:text-2xl font-black leading-tight mb-1">{project.name}</h1>
          {project.description && <p className="text-white/70 text-sm">{project.description}</p>}

          {role !== "ENGINEER" && (
            <>
            <div className="flex flex-wrap gap-6 mt-4 pt-4 border-t border-white/20">
              <div>
                <p className="text-white/60 text-xs mb-0.5">
                  Valor total {showIva ? "(con IVA 19%)" : "(sin IVA)"}
                </p>
                <p className="text-lg font-black">
                  {COP.format(Number(project.total_value) * (showIva ? 1.19 : 1))}
                </p>
              </div>
              <div>
                <p className="text-white/60 text-xs mb-0.5">Anticipo ({project.advance_percent}%)</p>
                <p className="text-lg font-black">{COP.format(advanceAmount)}</p>
              </div>
              <div>
                <p className="text-white/60 text-xs mb-0.5">Avance</p>
                <p className="text-lg font-black">{project.progress}%</p>
              </div>
            </div>

            {/* Toggle IVA */}
            <label className="inline-flex items-center gap-2 mt-3 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={showIva}
                onChange={(e) => setShowIva(e.target.checked)}
                className="w-4 h-4 rounded accent-[#9BE3BF] cursor-pointer"
              />
              <span className="text-xs text-white/80">Ver valor con IVA (19%)</span>
            </label>
            </>
          )}
        </div>
      </div>

      {/* ── Pestañas (administrador e ingeniero asignado) ── */}
      {showTabs && (
        <div role="tablist" aria-label="Secciones del proyecto" className="flex gap-1 border-b border-border">
          {([["resumen", "Resumen"], ["avance", "Avance"]] as const).map(([id, label]) => (
            <button
              key={id} role="tab" id={`tab-${id}`} aria-selected={tab === id} aria-controls={`panel-${id}`}
              onClick={() => setTab(id)}
              className={cn(
                "px-4 py-2.5 text-sm font-semibold border-b-2 -mb-px transition-colors",
                tab === id ? "border-[#0A7881] text-foreground" : "border-transparent text-muted-foreground hover:text-foreground"
              )}
            >
              {label}
            </button>
          ))}
        </div>
      )}

      {showTabs && tab === "avance" ? (
        <div role="tabpanel" id="panel-avance" aria-labelledby="tab-avance">
          <ProgressTab
            projectId={project.id}
            projectCode={project.code}
            status={project.status}
            readOnly={!isAdmin}
            onChanged={() => load(true)}
          />
        </div>
      ) : (
      <>
      {/* ── Fechas y datos ── */}
      <div className="bg-card border border-border rounded-2xl p-5 card-elevated">
        <div className="flex items-center justify-between mb-4">
          <h3 className="font-bold text-foreground flex items-center gap-2">
            <CalendarDays className="w-4 h-4" style={{ color: "#0A7881" }} /> Fechas y datos
          </h3>
          {isAdmin && (
            !editDates ? (
              <button
                onClick={() => setEditDates(true)}
                className="flex items-center gap-1 text-xs font-semibold px-3 py-1.5 rounded-xl border border-border hover:bg-muted transition-colors text-muted-foreground"
              >
                <Pencil className="w-3 h-3" /> Editar fechas
              </button>
            ) : (
              <div className="flex gap-2">
                <button
                  onClick={() => { setEditDates(false); setStartDate(toDateInput(project.start_date)); setEstimatedDate(toDateInput(project.estimated_date)); }}
                  className="px-3 py-1.5 text-xs border border-border rounded-xl hover:bg-muted text-foreground transition-colors"
                >
                  Cancelar
                </button>
                <button
                  onClick={saveDates}
                  disabled={saving}
                  className="flex items-center gap-1.5 px-3 py-1.5 text-xs text-white rounded-xl transition-opacity disabled:opacity-60"
                  style={{ background: "linear-gradient(135deg,#0A7881,#68B2B7)" }}
                >
                  {saving && <Loader2 className="w-3 h-3 animate-spin" />} Guardar
                </button>
              </div>
            )
          )}
        </div>

        {datesError && <p role="alert" className="mb-3 text-sm text-red-600 dark:text-red-400">{datesError}</p>}

        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          {editDates ? (
            <>
              <div className="bg-muted/40 border border-border rounded-xl p-4">
                <div className="flex items-center gap-2 mb-3">
                  <div className="w-7 h-7 rounded-lg flex items-center justify-center shrink-0" style={{ background: "#3b82f618", color: "#3b82f6" }}>
                    <CalendarDays className="w-4 h-4" />
                  </div>
                  <p className="text-xs text-muted-foreground font-medium">Fecha inicio</p>
                </div>
                <input
                  type="date"
                  value={startDate}
                  onChange={(e) => setStartDate(e.target.value)}
                  className="w-full text-sm font-bold text-foreground bg-transparent border-b border-border focus:outline-none focus:border-[#0A7881] pb-1"
                />
              </div>
              <div className="bg-muted/40 border border-border rounded-xl p-4">
                <div className="flex items-center gap-2 mb-3">
                  <div className="w-7 h-7 rounded-lg flex items-center justify-center shrink-0" style={{ background: "#f59e0b18", color: "#f59e0b" }}>
                    <CalendarDays className="w-4 h-4" />
                  </div>
                  <p className="text-xs text-muted-foreground font-medium">Entrega estimada</p>
                </div>
                <input
                  type="date"
                  value={estimatedDate}
                  onChange={(e) => setEstimatedDate(e.target.value)}
                  className="w-full text-sm font-bold text-foreground bg-transparent border-b border-border focus:outline-none focus:border-[#0A7881] pb-1"
                />
              </div>
            </>
          ) : (
            <>
              <InfoCard icon={<CalendarDays className="w-4 h-4" />} label="Fecha inicio" color="#3b82f6">
                {project.start_date ? new Date(project.start_date).toLocaleDateString("es-CO", { timeZone: "UTC" }) : "—"}
              </InfoCard>
              <InfoCard icon={<CalendarDays className="w-4 h-4" />} label="Entrega estimada" color="#f59e0b">
                {project.estimated_date ? new Date(project.estimated_date).toLocaleDateString("es-CO", { timeZone: "UTC" }) : "—"}
              </InfoCard>
            </>
          )}
          <InfoCard icon={<Users className="w-4 h-4" />} label="Cliente" color="#8b5cf6">
            <span className="truncate block">{project.client_name}</span>
          </InfoCard>
          <InfoCard icon={<FolderKanban className="w-4 h-4" />} label="Ingeniero" color="#0A7881">
            {project.assigned_engineer_name ?? project.engineer_profile_name ?? "Sin asignar"}
          </InfoCard>
        </div>
      </div>

      {/* ── Estado del proyecto (4 pasos; se calcula con los pagos) ── */}
      <div className="bg-card border border-border rounded-2xl p-5 space-y-4">
        <div className="flex items-center justify-between gap-3">
          <h3 className="font-bold text-foreground flex items-center gap-2">
            <BadgeCheck className="w-4 h-4" style={{ color: "#0A7881" }} aria-hidden="true" /> Estado del proyecto
          </h3>
          {isAdmin && project.status === "IN_PROGRESS" && (
            <button
              onClick={() => changeStatus("FINISHED")}
              disabled={saving}
              className="flex items-center gap-1.5 text-xs font-semibold px-3.5 py-2 rounded-xl text-white disabled:opacity-60 transition-opacity"
              style={{ background: "linear-gradient(135deg,#0A7881,#68B2B7)" }}
            >
              {saving ? <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden="true" /> : <Check className="w-3.5 h-3.5" aria-hidden="true" />}
              Marcar como terminado
            </button>
          )}
          {isAdmin && project.status === "FINISHED" && (
            <button
              onClick={() => changeStatus("IN_PROGRESS")}
              disabled={saving}
              className="flex items-center gap-1 text-xs font-semibold px-3 py-1.5 rounded-xl border border-border hover:bg-muted transition-colors text-muted-foreground disabled:opacity-60"
            >
              Reabrir proyecto
            </button>
          )}
        </div>
        <StatusPipeline current={project.status} fullyPaid={project.fully_paid} advancePaid={isAdvancePaid(project)} />
        <p className="text-xs text-muted-foreground">{statusHint(project, advanceAmount)}</p>
      </div>

      {/* ── Avance (automático, fijo por estado) ── */}
      <div className="bg-card border border-border rounded-2xl p-5 space-y-3">
        <h3 className="font-bold text-foreground flex items-center gap-2">
          <TrendingUp className="w-4 h-4" style={{ color: "#0A7881" }} aria-hidden="true" /> Avance del proyecto
        </h3>
        <div className="flex items-center gap-4">
          <div className="flex-1 bg-muted rounded-full h-3 overflow-hidden">
            <div
              className="h-3 rounded-full transition-all"
              style={{ width: `${project.progress}%`, background: "linear-gradient(90deg,#0A7881,#9BE3BF)" }}
            />
          </div>
          <span className="text-2xl font-black text-foreground w-16 text-right">{project.progress}%</span>
        </div>
        <p className="text-xs text-muted-foreground">
          {role === "CLIENT" ? "Avance total del proyecto." : "Se actualiza solo según el estado del proyecto."}
        </p>
      </div>

      {/* ── Ingeniero asignado (admin only) ── */}
      {isAdmin && (
        <EngineersPanel
          projectId={project.id}
          assignedId={project.assigned_engineer_id}
          assignedName={project.assigned_engineer_name}
          legacyName={project.engineer_profile_name}
          isAdmin={isAdmin}
          onUpdated={load}
        />
      )}

      {/* ── Archivos ── */}
      <FilesSection projectId={project.id} canUpload={canEdit} role={role} />

      {/* ── Solicitudes de cambio (el admin registra; el cliente las ve) ── */}
      <ChangesSection projectId={project.id} role={role} canRegister={isAdmin || isProjectEngineer} onChanged={() => load(true)} />

      {/* ── Pagos ── */}
      {role !== "ENGINEER" && <PaymentsSection project={project} role={role} onChanged={() => load(true)} />}

      {/* ── Actividad ── */}
      {(role === "ADMIN" || role === "ENGINEER") && (
        <div className="bg-card border border-border rounded-2xl p-5">
          <h3 className="font-bold text-foreground mb-4 flex items-center gap-2">
            <ClipboardList className="w-4 h-4" style={{ color: "#0A7881" }} aria-hidden="true" /> Historial de actividad
          </h3>
          <ActivityTimeline projectId={project.id} />
        </div>
      )}

      </>
      )}

      {confirmDelete && project && (
        <ConfirmDeleteModal
          title="Eliminar proyecto"
          description={`Vas a eliminar el proyecto ${project.code} — ${project.name}. Se borrarán también sus pagos, archivos registrados, entregables e historial de actividad. Esta acción no se puede deshacer.`}
          loading={deleting}
          error={deleteError}
          onCancel={() => { setConfirmDelete(false); setDeleteError(null); }}
          onConfirm={handleDelete}
        />
      )}
    </div>
  );
}

/** El anticipo está pagado cuando lo confirmado cubre el porcentaje pactado (el pago total también lo cubre). */
function isAdvancePaid(p: Project): boolean {
  const paid = Number(p.amount_paid);
  return p.fully_paid || (paid > 0 && paid * 100 >= Number(p.total_value) * p.advance_percent);
}

/* ── Texto de ayuda bajo el estado ── */
function statusHint(p: Project, advanceAmount: number): string {
  const pending = Math.max(Number(p.total_value) - Number(p.amount_paid), 0);
  switch (p.status) {
    case "PENDING_ADVANCE":
      return `Pasa a «En curso» cuando se confirme el anticipo (${COP.format(advanceAmount)}) o se marque la primera etapa del avance.`;
    case "IN_PROGRESS":
      return p.fully_paid
        ? "El valor total ya está pagado. Al marcar el proyecto como terminado pasa directo a «Entregado»."
        : "Pasa a «Terminado» al completar el checklist (o marcándolo a mano). Ahí queda el saldo por pagar."
          + (isAdvancePaid(p) ? "" : ` El anticipo (${COP.format(advanceAmount)}) aún no está pagado.`);
    case "FINISHED":
      return `Pasa a «Entregado» cuando se pague el saldo (${COP.format(pending)}). Mientras tanto las descargas están bloqueadas.`;
    case "DELIVERED":
      return p.delivered_at ? `Pagado y entregado el ${new Date(p.delivered_at).toLocaleDateString("es-CO")}.` : "Pagado y entregado.";
  }
}

/* ── Pipeline visual ── */
function StatusPipeline({ current, fullyPaid, advancePaid }: { current: ProjectStatus; fullyPaid: boolean; advancePaid: boolean }) {
  // "Anticipo" y "Pago total" se encienden solo con pagos confirmados (el trabajo puede avanzar sin ellos)
  const steps = [
    { key: "PENDING_ADVANCE", label: "Anticipo" },
    { key: "IN_PROGRESS", label: "En curso" },
    { key: "FINISHED", label: "Terminado" },
    { key: "FULL_PAYMENT", label: "Pago total" },
    { key: "DELIVERED", label: "Entregado" },
  ];
  const idx = steps.findIndex((s) => s.key === current);
  return (
    <ol className="flex items-start gap-0 overflow-x-auto pb-2 -mx-1 px-1" aria-label="Etapas del proyecto">
      {steps.map((s, i) => {
        const advance = s.key === "PENDING_ADVANCE";
        const payment = s.key === "FULL_PAYMENT" || advance; // pasos que dependen de la plata, no del estado
        const done = advance ? advancePaid : s.key === "FULL_PAYMENT" ? fullyPaid : i < idx || current === "DELIVERED";
        const active = i === idx && !done && current !== "DELIVERED";
        return (
          <li key={s.key} className="flex items-start gap-0 shrink-0" aria-current={active ? "step" : undefined}>
            <div className="flex flex-col items-center gap-1.5 min-w-[52px]">
              <div className={cn(
                "w-8 h-8 rounded-full border-2 flex items-center justify-center text-xs font-black transition-all",
                done   ? "border-[#0A7881] text-white" :
                active ? "border-[#0A7881] text-white shadow-lg" :
                "bg-background border-border text-muted-foreground"
              )} style={done ? { background: "#0A7881" } : active ? { background: "linear-gradient(135deg,#0A7881,#68B2B7)" } : {}}>
                {done ? <Check className="w-4 h-4" aria-label="Completado" /> : i + 1}
              </div>
              <span className={cn(
                "text-[10px] text-center leading-tight px-0.5",
                active || (payment && done) ? "font-bold" : "text-muted-foreground"
              )} style={active || (payment && done) ? { color: "#0A7881" } : {}}>
                {s.label}
              </span>
            </div>
            {i < steps.length - 1 && (
              <div className={cn("h-0.5 w-8 sm:w-14 mt-4 shrink-0", done && i < idx ? "bg-[#0A7881]" : "bg-border")} aria-hidden="true" />
            )}
          </li>
        );
      })}
    </ol>
  );
}

/* ── Panel ingeniero ── */
type EngineerProfile = { id: string; name: string };

function EngineersPanel({ projectId, assignedId, assignedName, legacyName, isAdmin, onUpdated }: {
  projectId: string; assignedId?: string | null; assignedName?: string | null; legacyName?: string | null;
  isAdmin: boolean; onUpdated: () => void;
}) {
  const [profiles, setProfiles] = useState<EngineerProfile[]>([]);
  const [selectedId, setSelectedId] = useState(assignedId ?? "");
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!isAdmin) return;
    proxyFetch("/users?role=ENGINEER&is_active=true&limit=200").then(r => r.json()).then(d => setProfiles(d.items ?? []));
  }, [isAdmin]);

  useEffect(() => { setSelectedId(assignedId ?? ""); }, [assignedId]);

  async function saveProfile() {
    setSaving(true);
    await proxyFetch(`/projects/${projectId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ assigned_engineer_id: selectedId || null }),
    });
    setEditing(false);
    await onUpdated();
    setSaving(false);
  }

  return (
    <div className="bg-card border border-border rounded-2xl p-5">
      <div className="flex items-center justify-between mb-4">
        <h3 className="font-bold text-foreground flex items-center gap-2">
          <Users className="w-4 h-4" style={{ color: "#0A7881" }} /> Ingeniero responsable
        </h3>
        {isAdmin && !editing && (
          <button
            onClick={() => setEditing(true)}
            className="flex items-center gap-1 text-xs font-semibold px-3 py-1.5 rounded-xl border border-border hover:bg-muted transition-colors text-muted-foreground"
          >
            <UserPlus className="w-3 h-3" /> {assignedId ? "Cambiar" : "Asignar"}
          </button>
        )}
      </div>

      {editing ? (
        <div className="flex gap-2">
          <select
            value={selectedId}
            onChange={e => setSelectedId(e.target.value)}
            className="flex-1 px-3 py-2.5 border border-border rounded-xl text-sm bg-background text-foreground focus:outline-none focus:ring-2 focus:ring-[#0A7881]/30"
          >
            <option value="">Sin asignar</option>
            {profiles.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
          <button
            onClick={saveProfile}
            disabled={saving}
            className="px-4 py-2.5 text-white text-sm rounded-xl flex items-center gap-1.5 disabled:opacity-60"
            style={{ background: "linear-gradient(135deg,#0A7881,#68B2B7)" }}
          >
            {saving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : "Guardar"}
          </button>
          <button onClick={() => setEditing(false)} className="px-3 py-2.5 border border-border rounded-xl text-muted-foreground hover:bg-muted">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      ) : (assignedName ?? legacyName) ? (
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-full flex items-center justify-center" style={{ background: "rgba(10,120,129,0.10)" }}>
            <Users className="w-4 h-4" style={{ color: "#0A7881" }} />
          </div>
          <div>
            <p className="font-semibold text-foreground text-sm">{assignedName ?? legacyName}</p>
            <p className="text-xs text-muted-foreground">
              {assignedName
                ? "Ingeniero asignado · con acceso a la plataforma"
                : "Sin cuenta: créala en Ingenieros (con el mismo correo) para que pueda ingresar"}
            </p>
          </div>
        </div>
      ) : (
        <p className="text-sm text-muted-foreground">Sin ingeniero asignado</p>
      )}
    </div>
  );
}

/* ── InfoCard ── */
function InfoCard({ icon, label, children, color }: {
  icon: React.ReactNode; label: string; children: React.ReactNode; color: string;
}) {
  return (
    <div className="bg-muted/40 border border-border rounded-xl p-4">
      <div className="flex items-center gap-2 mb-3">
        <div className="w-7 h-7 rounded-full flex items-center justify-center shrink-0" style={{ background: `${color}18`, color }}>
          {icon}
        </div>
        <p className="text-xs text-muted-foreground font-medium">{label}</p>
      </div>
      <p className="font-bold text-foreground text-sm truncate">{children}</p>
    </div>
  );
}
