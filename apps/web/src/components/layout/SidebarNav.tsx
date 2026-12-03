"use client";

import Link from "next/link";
import Image from "next/image";
import { usePathname } from "next/navigation";
import {
  LayoutDashboard, FolderKanban, Users, CreditCard,
  HardHat, Activity, UserCircle, ListChecks, Gauge, Wallet,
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
      <nav className="md:hidden fixed bottom-0 left-0 right-0 z-50 bg-sidebar-bg border-t border-white/10 flex items-center justify-around px-1 py-1 safe-bottom">
        {[...mainItems, ...adminItems].slice(0, 5).map((item) => (
          <MobileNavLink key={item.href} item={item} pathname={pathname} />
        ))}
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

function MobileNavLink({ item, pathname }: { item: NavItem; pathname: string }) {
  const Icon = item.icon;
  const active = item.exact
    ? pathname === item.href
    : pathname === item.href || pathname.startsWith(item.href + "/");
  return (
    <Link
      href={item.href}
      className={cn(
        "flex flex-col items-center gap-0.5 px-3 py-1.5 rounded-xl transition-colors min-w-0 flex-1",
        active ? "text-white" : "text-sidebar-foreground"
      )}
    >
      <Icon className={cn("w-5 h-5", active && "text-sd4a-cyan")} />
      <span className="text-[9px] font-medium leading-tight truncate">{item.label}</span>
    </Link>
  );
}
