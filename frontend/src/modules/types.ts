import type { RouteObject } from "react-router-dom";
import type { LucideIcon } from "lucide-react";
import type { Persona } from "@/lib/types";

export interface NavItem {
  label: string;
  to: string;
  icon: LucideIcon;
  /** Shown only to these personas (default: all). */
  personas?: Persona[];
  /** Shown only when the user holds this permission. */
  permission?: string;
  order?: number;
}

/** Every folder under src/modules exports one of these from module.tsx. */
export interface AppModule {
  routes: RouteObject[];
  nav?: NavItem[];
}
