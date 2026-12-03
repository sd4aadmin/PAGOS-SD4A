"use client";

import { useState, useEffect, useCallback } from "react";
import { proxyFetch } from "@/lib/proxy-fetch";
import { CreateUserModal } from "@/components/users/CreateUserModal";
import { UserPasswordModal } from "@/components/users/UserPasswordModal";
import { ConfirmDeleteModal } from "@/components/ui/ConfirmDeleteModal";
import { apiErrorMessage, NETWORK_ERROR_MESSAGE } from "@/lib/errors";
import type { User } from "@/types/user";
import { Plus, Trash2, Loader2, HardHat, KeyRound } from "lucide-react";

interface EngineerProfile {
  id: string;
  name: string;
  email?: string | null;
  created_at: string;
}

interface EngineerAccount {
  id: string;
  name: string;
  email: string;
  is_active: boolean;
}

/**
 * Ingenieros: cada ingeniero es una cuenta (correo + contraseña) para poder entrar a la plataforma.
 * Los perfiles antiguos (solo nombre) que aún no tienen cuenta se listan aparte para crearla.
 */
export default function EngineersPage() {
  const [accounts, setAccounts] = useState<EngineerAccount[]>([]);
  const [profiles, setProfiles] = useState<EngineerProfile[]>([]);
  const [isAdmin, setIsAdmin] = useState(false);
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState<{ profile?: EngineerProfile } | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [passwordFor, setPasswordFor] = useState<EngineerAccount | null>(null);
  const [toDelete, setToDelete] = useState<EngineerAccount | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    const [usersRes, profilesRes] = await Promise.all([
      proxyFetch("/users?role=ENGINEER&limit=200"),
      proxyFetch("/engineer-profiles"),
    ]);
    // Un ingeniero no puede listar cuentas (solo el administrador): ve el equipo en modo lectura
    setIsAdmin(usersRes.ok);
    if (usersRes.ok) setAccounts((await usersRes.json()).items ?? []);
    if (profilesRes.ok) setProfiles(await profilesRes.json());
    setLoading(false);
  }, []);

  useEffect(() => { load(); }, [load]);

  const accountEmails = new Set(accounts.map((a) => a.email.toLowerCase()));
  const orphanProfiles = profiles.filter((p) => !p.email || !accountEmails.has(p.email.toLowerCase()));

  async function afterAccountCreated(profile: EngineerProfile | undefined, user?: { id: string; email: string }) {
    setNotice(null);
    // Si el perfil tenía otro correo (o ninguno), se actualiza para que sus proyectos queden enlazados a la cuenta
    if (profile && user && (profile.email ?? "").toLowerCase() !== user.email.toLowerCase()) {
      await proxyFetch(`/engineer-profiles/${profile.id}`, {
        method: "PATCH", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: profile.name, email: user.email }),
      });
    }
    const link = await proxyFetch("/engineer-profiles/link", { method: "POST" });
    if (link.ok) {
      const { linked } = await link.json();
      if (linked > 0) setNotice(`${linked} ${linked === 1 ? "proyecto quedó asignado" : "proyectos quedaron asignados"} a la nueva cuenta.`);
    }
    load();
  }

  async function deleteAccount() {
    if (!toDelete) return;
    setDeleting(true);
    setDeleteError(null);
    try {
      const res = await proxyFetch(`/users/${toDelete.id}`, { method: "DELETE" });
      if (!res.ok) { setDeleteError(await apiErrorMessage(res, "No se pudo eliminar la cuenta.")); return; }
      setNotice(`Se eliminó la cuenta de ${toDelete.name}.`);
      setToDelete(null);
      load();
    } catch {
      setDeleteError(NETWORK_ERROR_MESSAGE);
    } finally {
      setDeleting(false);
    }
  }

  async function deleteProfile(p: EngineerProfile) {
    if (!confirm(`¿Eliminar el perfil "${p.name}"? Se desasignará de sus proyectos.`)) return;
    await proxyFetch(`/engineer-profiles/${p.id}`, { method: "DELETE" });
    load();
  }

  return (
    <div className="p-4 sm:p-6 max-w-3xl mx-auto space-y-8">
      <div className="flex items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-foreground">Ingenieros</h1>
          <p className="text-sm text-muted-foreground mt-0.5">
            {isAdmin ? "Cada ingeniero tiene su cuenta para ingresar a la plataforma" : "Equipo técnico asignable a proyectos"}
          </p>
        </div>
        {isAdmin && (
          <button
            onClick={() => setCreating({})}
            className="flex items-center gap-2 px-4 py-2 bg-sd4a-dark text-white text-sm font-medium rounded-lg hover:bg-[#075e69] transition-colors"
          >
            <Plus className="w-4 h-4" aria-hidden="true" /> Nuevo ingeniero
          </button>
        )}
      </div>

      {notice && <p role="status" className="text-sm text-emerald-700 dark:text-emerald-300">{notice}</p>}

      {loading ? (
        <div className="flex items-center justify-center py-16">
          <Loader2 className="w-6 h-6 animate-spin text-sd4a-dark" aria-label="Cargando" />
        </div>
      ) : !isAdmin ? (
        <div className="grid gap-3">
          {profiles.map((p) => (
            <Row key={p.id} title={p.name} subtitle={p.email} />
          ))}
          {profiles.length === 0 && <p className="text-sm text-muted-foreground">No hay ingenieros registrados aún.</p>}
        </div>
      ) : (
        <>
          <section aria-label="Cuentas de ingeniero" className="space-y-3">
            <h2 className="text-sm font-semibold text-foreground">Con acceso a la plataforma</h2>
            {accounts.length === 0 ? (
              <div className="text-center py-10 text-muted-foreground">
                <HardHat className="w-10 h-10 mx-auto mb-3 opacity-30" aria-hidden="true" />
                <p className="text-sm">Aún no hay cuentas de ingeniero. Crea la primera con «Nuevo ingeniero».</p>
              </div>
            ) : (
              <div className="grid gap-3">
                {accounts.map((a) => (
                  <Row key={a.id} title={a.name} subtitle={a.email}
                    badge={a.is_active ? undefined : "Desactivado"}
                    actions={
                      <>
                        <button
                          onClick={() => setPasswordFor(a)} aria-label={`Cambiar la contraseña de ${a.name}`}
                          className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold rounded-lg border border-border hover:bg-muted text-foreground"
                        >
                          <KeyRound className="w-3.5 h-3.5" aria-hidden="true" />
                          <span className="hidden sm:inline">Cambiar contraseña</span>
                        </button>
                        <button
                          onClick={() => { setDeleteError(null); setToDelete(a); }} aria-label={`Eliminar la cuenta de ${a.name}`} title="Eliminar cuenta"
                          className="p-1.5 hover:bg-red-50 dark:hover:bg-red-900/20 rounded-lg transition-colors text-muted-foreground hover:text-red-500"
                        >
                          <Trash2 className="w-4 h-4" aria-hidden="true" />
                        </button>
                      </>
                    } />
                ))}
              </div>
            )}
          </section>

          {orphanProfiles.length > 0 && (
            <section aria-label="Perfiles sin cuenta" className="space-y-3">
              <div>
                <h2 className="text-sm font-semibold text-foreground">Perfiles sin cuenta</h2>
                <p className="text-xs text-muted-foreground mt-0.5">
                  Estos ingenieros solo tienen nombre: todavía no pueden ingresar ni ser responsables de ítems del avance.
                </p>
              </div>
              <div className="grid gap-3">
                {orphanProfiles.map((p) => (
                  <Row key={p.id} title={p.name} subtitle={p.email ?? "Sin correo"}
                    actions={
                      <>
                        <button
                          onClick={() => setCreating({ profile: p })}
                          className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold rounded-lg border border-border hover:bg-muted text-foreground"
                        >
                          <KeyRound className="w-3.5 h-3.5" aria-hidden="true" /> Crear cuenta
                        </button>
                        <button
                          onClick={() => deleteProfile(p)} aria-label={`Eliminar el perfil ${p.name}`} title="Eliminar"
                          className="p-1.5 hover:bg-red-50 dark:hover:bg-red-900/20 rounded-lg transition-colors text-muted-foreground hover:text-red-500"
                        >
                          <Trash2 className="w-4 h-4" aria-hidden="true" />
                        </button>
                      </>
                    }
                  />
                ))}
              </div>
            </section>
          )}
        </>
      )}

      {passwordFor && (
        <UserPasswordModal user={passwordFor as unknown as User} onClose={() => setPasswordFor(null)} />
      )}

      {toDelete && (
        <ConfirmDeleteModal
          title="Eliminar cuenta de ingeniero"
          description={`Vas a eliminar la cuenta de ${toDelete.name} (${toDelete.email}). Ya no podrá ingresar, y sus proyectos e ítems del avance quedarán sin ingeniero asignado. Esta acción no se puede deshacer.`}
          loading={deleting}
          error={deleteError}
          onCancel={() => { setToDelete(null); setDeleteError(null); }}
          onConfirm={deleteAccount}
        />
      )}

      {creating && (
        <CreateUserModal
          defaultRole="ENGINEER"
          initialName={creating.profile?.name ?? ""}
          initialEmail={creating.profile?.email ?? ""}
          onClose={() => setCreating(null)}
          onCreated={(user) => afterAccountCreated(creating.profile, user)}
        />
      )}
    </div>
  );
}

function Row({ title, subtitle, badge, actions }: {
  title: string; subtitle?: string | null; badge?: string; actions?: React.ReactNode;
}) {
  return (
    <div className="bg-card border border-border rounded-xl px-4 py-3 flex items-center justify-between gap-3">
      <div className="flex items-center gap-3 min-w-0">
        <div className="w-9 h-9 rounded-full bg-sd4a-dark/10 flex items-center justify-center shrink-0">
          <HardHat className="w-4 h-4 text-sd4a-dark" aria-hidden="true" />
        </div>
        <div className="min-w-0">
          <p className="text-sm font-medium text-foreground truncate">
            {title}
            {badge && <span className="ml-2 px-2 py-0.5 rounded-full text-xs font-semibold bg-muted text-muted-foreground">{badge}</span>}
          </p>
          {subtitle && <p className="text-xs text-muted-foreground truncate">{subtitle}</p>}
        </div>
      </div>
      {actions && <div className="flex items-center gap-1 shrink-0">{actions}</div>}
    </div>
  );
}
