export interface TeacherRow {
  id: string; staff_id: string; employee_code: string; first_name: string; last_name: string; phone: string; email: string | null;
  designation: string | null; employment_type: string; joining_date: string; status: string;
  teacher_category: string; highest_qualification: string | null; experience_years: number | null; max_periods_per_week: number | null;
  grade_ids: number[]; specializations: string[];
}
export interface Assignment { id: string; section_id: string; section: string; grade_id: number; grade: string; subject_id: string; subject: string; periods_per_week: number | null }
export interface Qualification { id: string; degree: string; institution: string | null; year: number | null }
export interface Specialization { id?: string; specialization: string; subject_id: string | null; is_consultant: boolean; consultant_fee_per_session: number | null }
export interface TeacherFull extends Omit<TeacherRow, "specializations"> {
  bio: string | null; qualifications: Qualification[]; specializations: Specialization[]; assignments: Assignment[];
  coordinator_of: { section_id: string; section: string; grade: string }[];
  salary?: number | null; date_of_birth?: string | null; emergency_contact_name?: string | null; emergency_contact_phone?: string | null;
}
export const CATEGORIES = [{ value: "subject_teacher", label: "Subject teacher" }, { value: "specialist", label: "Specialist" }, { value: "consultant", label: "Consultant" }];
