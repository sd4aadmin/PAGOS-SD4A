"use client";

import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { WeeklySummary } from "@/components/progress/WeeklySummary";

/** Inicio del ingeniero: su semana. */
export function EngineerDashboard({ userName }: { userName: string }) {
  return (
    <div className="p-4 md:p-8 space-y-4 max-w-5xl mx-auto">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h1 className="text-2xl md:text-3xl font-black text-foreground">
          Hola, <span style={{ color: "#0A7881" }}>{userName.split(" ")[0]}</span>
        </h1>
        <Link href="/dashboard/projects" className="text-xs font-semibold flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-border hover:bg-muted text-foreground">
          Todos mis proyectos <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
        </Link>
      </div>
      <WeeklySummary />
    </div>
  );
}
