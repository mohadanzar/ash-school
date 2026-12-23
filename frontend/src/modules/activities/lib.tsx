import { useMemo, useState } from "react";
import { useAuth } from "@/lib/auth";
import { SelectInput, useGet } from "@/components/kit";
import { sectionLabel, useAllSections } from "../communication/lib";

export interface Sport { id: number; name: string; sport_type: string; min_grade_id: number | null; max_grade_id: number | null }
export interface Category { id: number; name: string; code: string }
export interface SectionStudent { enrollment_id: string; student_id: string; name: string; roll_number: number | null; gender: string | null }

export const useCategories = () => useGet<{ items: Category[] }>(["activity-categories"], "/activity-categories");
export const useSports = (enabled = true) => useGet<{ items: Sport[] }>(["sports"], "/sports", {}, enabled);

/** Sections the current staff user may pick students from. Specialists/admins see every section; class teachers their own. */
export function useSectionOptions() {
  const { persona, can } = useAuth();
  const all = persona === "admin" || can("activities:update");
  const sections = useAllSections(all);
  const classes = useGet<{ items: { section_id: string; section: string; grade: string }[] }>(["my-classes"], "/teachers/me/classes", {}, !all && persona === "teacher");
  return useMemo(() => {
    if (all) return (sections.data?.items ?? []).map((s) => ({ value: s.id, label: sectionLabel(s) }));
    const m = new Map<string, string>();
    (classes.data?.items ?? []).forEach((c) => m.set(c.section_id, `${c.grade} ${c.section}`));
    return [...m].map(([value, label]) => ({ value, label }));
  }, [all, sections.data, classes.data]);
}

export function useSectionStudents(sectionId: string) {
  return useGet<{ items: SectionStudent[] }>(["section-students-full", sectionId], `/sections/${sectionId}/students`, {}, !!sectionId);
}

/** Picks one student: parents choose among their children, staff choose section then student. */
export function StudentPicker({ value, onChange }: { value: string; onChange: (id: string, name: string) => void }) {
  const { persona, me } = useAuth();
  const children = (me?.children as { student_id: string; name: string }[] | undefined) ?? [];
  const sections = useSectionOptions();
  const [section, setSection] = useState("");
  const students = useSectionStudents(persona === "parent" ? "" : section);
  if (persona === "parent") {
    return <SelectInput label="Child" value={value} onChange={(v) => onChange(v, children.find((c) => c.student_id === v)?.name ?? "")} options={children.map((c) => ({ value: c.student_id, label: c.name }))} />;
  }
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <SelectInput label="Class" value={section} onChange={(v) => { setSection(v); onChange("", ""); }} options={sections} />
      <SelectInput label="Student" value={value} onChange={(v) => onChange(v, students.data?.items.find((s) => s.student_id === v)?.name ?? "")}
        options={(students.data?.items ?? []).map((s) => ({ value: s.student_id, label: s.name }))} placeholder={section ? "Select student" : "Choose a class first"} />
    </div>
  );
}
