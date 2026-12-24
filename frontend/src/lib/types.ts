export type Persona = "admin" | "teacher" | "parent";

export interface Me {
  id: string;
  full_name: string;
  email: string | null;
  phone: string | null;
  user_type: "staff" | "guardian" | string;
  roles: string[];
  permissions: string[];
  must_change_password: boolean;
  is_super_admin: boolean;
  current_academic_year: { id: string; name: string } | null;
  teacher_id?: string;
  theme_role?: "admin" | "teacher" | "parent";
  ui_themes?: unknown;
  [k: string]: unknown;
}
