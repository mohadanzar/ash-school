import { useGet } from "@/components/kit";

export interface Grade { id: number; name: string; level_order: number; code?: string | null }
export interface Year { id: string; name: string; start_date: string; end_date: string; status: string; is_current: boolean }
export interface Section {
  id: string; academic_year_id: string; grade_id: number; name: string; capacity: number; room: string | null;
  coordinator_teacher_id: string | null; grade: string; coordinator_name: string | null; strength: number;
}
export interface Subject { id: string; code: string; name: string; subject_type: string; is_graded: boolean }

export const useGrades = () => useGet<{ items: Grade[] }>(["grades"], "/grades");
export const useYears = (enabled = true) => useGet<{ items: Year[] }>(["years"], "/academic-years", {}, enabled);
export const useSections = (academicYearId?: string, enabled = true) =>
  useGet<{ items: Section[] }>(["sections"], "/sections", { academic_year_id: academicYearId }, enabled);
export const useSubjects = (enabled = true) => useGet<{ items: Subject[] }>(["subjects"], "/subjects", {}, enabled);

export const sectionLabel = (s: Pick<Section, "grade" | "name">) => `${s.grade} – ${s.name}`;
export const fullName = (a: { first_name: string; last_name: string }) => `${a.first_name} ${a.last_name}`;
/** Empty string -> null, for optional payload fields. */
export const nn = (v: string | null | undefined) => (v && v.trim() ? v.trim() : null);
export const nnum = (v: string | number | null | undefined) => (v === "" || v == null ? null : Number(v));
