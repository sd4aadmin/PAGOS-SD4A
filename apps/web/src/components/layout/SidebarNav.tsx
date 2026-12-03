"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import Image from "next/image";
import { usePathname } from "next/navigation";
import {
  LayoutDashboard, FolderKanban, Users, CreditCard,
  HardHat, Activity, UserCircle, ListChecks, Gauge, Wallet, MoreHorizontal,
} from "lucide-react";
import { cn } from "@/lib/utils";

type NavItem = {
  label: string;
  href: string;
  icon: React.ElementType;
  roles: string[];
  group?: string;
  exact?: boolean;
};

const NAV_ITEMS: NavItem[] = [
  { label: "Dashboard",  href: "/dashboard",         icon: LayoutDashboard, roles: ["ADMIN", "ENGINEER"], exact: true },
  { label: "Proyectos",  href: "/dashboard/projects", icon: FolderKanban,    roles: ["ADMIN", "CLIENT"] },
  { label: "Mis proyectos asignados", href: "/dashboard/projects", icon: FolderKanban, roles: ["ENGINEER"] },
  { label: "Mi Perfil",  href: "/dashboard/profile",  icon: UserCircle,      roles: ["ADMIN", "ENGINEER", "CLIENT"] },
  { label: "Mis ítems",  href: "/dashboard/my-items", icon: ListChecks,      roles: ["ENGINEER"] },
  { label: "Clientes",   href: "/admin/clients",      icon: Users,           roles: ["ADMIN"],                         group: "admin" },
  { label: "Ingenieros", href: "/engineers",           icon: HardHat,         roles: ["ADMIN", "ENGINEER"],             group: "admin" },
  { label: "Pagos",      href: "/admin/payments",     icon: CreditCard,      roles: ["ADMIN"],                         group: "admin" },
  { label: "Cartera",    href: "/admin/receivables",  icon: Wallet,          roles: ["ADMIN"],                         group: "admin" },
  { label: "Actividad",  href: "/admin/activity",     icon: Activity,        roles: ["ADMIN", "ENGINEER"],             group: "admin" },
  { label: "Plantilla de avance", href: "/admin/progress-template", icon: ListChecks, roles: ["ADMIN"],             group: "admin" },
  { label: "Carga del equipo", href: "/admin/workload", icon: Gauge, roles: ["ADMIN"],                      group: "admin" },
];

export function SidebarNav({ role }: { role: string }) {
  const sectionLabel = role === "ENGINEER" ? "Herramientas" : "Administración";
  const pathname = usePathname();
  const items      = NAV_ITEMS.filter((item) => item.roles.includes(role));
  const mainItems  = items.filter((i) => !i.group);
  const adminItems = items.filter((i) => i.group === "admin");

  return (
    <>
      {/* ── Desktop sidebar ── */}
      <aside className="hidden md:flex w-60 bg-sidebar-bg flex-col shrink-0">
        {/* Logo — misma altura que el TopBar (h-14 = 56px) */}
        <div
          className="h-14 flex items-center px-4 border-b border-r border-border shrink-0"
          style={{ background: "#FFFFFF" }}
        >
          <Image
            src="/portal-logo.png"
            alt="SD4A Ingeniería Estructural"
            width={148}
            height={44}
            style={{ objectFit: "contain", maxHeight: 44 }}
            priority
          />
        </div>

        {/* Nav */}
        <nav className="flex-1 px-3 py-4 overflow-y-auto space-y-0.5">
          {mainItems.map((item) => <NavLink key={item.href} item={item} pathname={pathname} />)}

          {adminItems.length > 0 && (
            <div className="pt-3">
              <p className="px-3 pb-1.5 text-[11px] font-semibold uppercase tracking-wider text-sd4a-mid">
                {sectionLabel}
              </p>
              <div className="space-y-0.5">
                {adminItems.map((item) => <NavLink key={item.href} item={item} pathname={pathname} />)}
              </div>
            </div>
          )}
        </nav>

        <div className="p-4 border-t border-white/10">
          <p className="text-sidebar-muted text-xs text-center">v1.0.0</p>
        </div>
      </aside>

      {/* ── Mobile bottom bar ── */}
      <MobileBar items={[...mainItems, ...adminItems]} pathname={pathname} />
    </>
  );
}

const isActive = (item: NavItem, pathname: string) =>
  item.exact ? pathname === item.href : pathname === item.href || pathname.startsWith(item.href + "/");

/** Barra inferior del celular: caben cinco; si hay más secciones, la quinta es «Más». */
function MobileBar({ items, pathname }: { items: NavItem[]; pathname: string }) {
  const [open, setOpen] = useState(false);
  const fits = items.length <= 5;
  const visible = fits ? items : items.slice(0, 4);
  const rest = fits ? [] : items.slice(4);
  const restActive = rest.some((item) => isActive(item, pathname));

  useEffect(() => { setOpen(false); }, [pathname]);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  return (
    <>
      {open && <div className="md:hidden fixed inset-0 z-40 bg-black/50" onClick={() => setOpen(false)} aria-hidden="true" />}
      <nav aria-label="Secciones" className="md:hidden fixed bottom-0 left-0 right-0 z-50 bg-sidebar-bg border-t border-white/10 flex items-center justify-around px-1 py-1 safe-bottom">
        {open && (
          <ul id="more-sections" className="absolute bottom-full left-0 right-0 max-h-[60vh] overflow-y-auto bg-sidebar-bg border-t border-white/10 rounded-t-2xl p-3 grid grid-cols-3 gap-2">
            {rest.map((item) => (
              <li key={item.href} className="flex">
                <MobileNavLink item={item} pathname={pathname} onSelect={() => setOpen(false)} wrap />
              </li>
            ))}
          </ul>
        )}
        {visible.map((item) => <MobileNavLink key={item.href} item={item} pathname={pathname} onSelect={() => setOpen(false)} />)}
        {rest.length > 0 && (
          <button type="button" onClick={() => setOpen((v) => !v)} aria-expanded={open} aria-controls="more-sections"
            className={cn("flex flex-col items-center gap-0.5 px-3 py-1.5 rounded-xl min-w-0 flex-1", open || restActive ? "text-white" : "text-sidebar-foreground")}>
            <MoreHorizontal className={cn("w-5 h-5", (open || restActive) && "text-sd4a-cyan")} aria-hidden="true" />
            <span className="text-[9px] font-medium leading-tight">Más</span>
          </button>
        )}
      </nav>
    </>
  );
}

function NavLink({ item, pathname }: { item: NavItem; pathname: string }) {
  const Icon = item.icon;
  const active = item.exact
    ? pathname === item.href
    : pathname === item.href || pathname.startsWith(item.href + "/");
  return (
    <Link
      href={item.href}
      className={cn(
        "relative flex items-center gap-3 px-3 py-2.5 rounded-xl text-sm font-medium transition-all duration-200",
        active
          ? "text-white"
          : "text-sidebar-foreground hover:bg-sidebar-hover hover:text-white hover:translate-x-0.5"
      )}
      style={
        active
          ? {
              background: "linear-gradient(90deg, rgba(155,227,191,0.22) 0%, rgba(10,120,129,0.55) 100%)",
              boxShadow: "inset 0 1px 0 rgba(255,255,255,0.08), 0 2px 8px -2px rgba(0,0,0,0.3)",
            }
          : undefined
      }
    >
      {/* Indicador lateral */}
      {active && (
        <span
          className="absolute left-0 top-1/2 -translate-y-1/2 w-[3px] h-5 rounded-r-full"
          style={{ background: "#9BE3BF" }}
        />
      )}
      <Icon className={cn("w-4 h-4 shrink-0", active && "text-[#9BE3BF]")} />
      {item.label}
    </Link>
  );
}

function MobileNavLink({ item, pathname, onSelect, wrap }: { item: NavItem; pathname: string; onSelect: () => void; wrap?: boolean }) {
  const Icon = item.icon;
  const active = isActive(item, pathname);
  return (
    <Link
      href={item.href}
      onClick={onSelect}
      aria-current={active ? "page" : undefined}
      className={cn(
        "flex flex-col items-center gap-0.5 px-3 py-1.5 rounded-xl transition-colors min-w-0 flex-1",
        wrap && "py-3 bg-white/5 text-center",
        active ? "text-white" : "text-sidebar-foreground"
      )}
    >
      <Icon className={cn("w-5 h-5", active && "text-sd4a-cyan")} />
      <span className={cn("font-medium leading-tight", wrap ? "text-[11px]" : "text-[9px] truncate max-w-full")}>{item.label}</span>
    </Link>
  );
}
