/** 4 estados: solo "Terminado" lo marca una persona; el resto se calcula con los pagos. */
export type ProjectStatus = "PENDING_ADVANCE" | "IN_PROGRESS" | "FINISHED" | "DELIVERED";

export interface Project {
  id: string;
  code: string;
  name: string;
  description: string | null;
  status: ProjectStatus;
  total_value: string;
  advance_percent: number;
  progress: number;
  amount_paid: string;
  fully_paid: boolean;
  start_date: string | null;
  estimated_date: string | null;
  delivered_at: string | null;
  drive_folder_id: string | null;
  client_id: string;
  client_name: string;
  client_email: string;
  member_ids: string[];
  member_names: string[];
  engineer_profile_id?: string | null;
  engineer_profile_name?: string | null;
  assigned_engineer_id?: string | null;
  assigned_engineer_name?: string | null;
  created_at: string;
  updated_at: string;
}

export const STATUS_LABELS: Record<ProjectStatus, string> = {
  PENDING_ADVANCE: "Anticipo",
  IN_PROGRESS: "En curso",
  FINISHED: "Terminado",
  DELIVERED: "Entregado",
};

export const STATUS_COLORS: Record<ProjectStatus, string> = {
  PENDING_ADVANCE: "bg-yellow-100 text-yellow-800 dark:bg-yellow-900/40 dark:text-yellow-300",
  IN_PROGRESS:     "bg-blue-100 text-blue-800 dark:bg-blue-900/40 dark:text-blue-300",
  FINISHED:        "bg-orange-100 text-orange-800 dark:bg-orange-900/40 dark:text-orange-300",
  DELIVERED:       "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-300",
};

/** Ítem del checklist de avance de un proyecto (o de la plantilla: sin responsable/horas/fecha). */
export interface ChecklistItem {
  id: string;
  parent_id: string | null;
  name: string;
  weight: string | number;
  sort_order: number;
  active: boolean;
  responsible_id?: string | null;
  responsible_name?: string | null;
  estimated_hours?: string | number | null;
  target_date?: string | null;
  percent?: string | number;      // derivado en fases con subfases
  is_leaf?: boolean;
}

/** `weights_ok`: clave "root" = fases; las demás son el id del padre. */
export interface Checklist {
  items: ChecklistItem[];
  total: string | number | null;
  weights_ok: Record<string, boolean>;
}

export interface ChecklistHistoryEntry {
  id: string;
  item_id: string;
  item_name: string | null;
  user_name: string | null;
  field: string;
  old_value: string | null;
  new_value: string | null;
  created_at: string;
}

export interface EngineerOption {
  id: string;
  name: string;
}
