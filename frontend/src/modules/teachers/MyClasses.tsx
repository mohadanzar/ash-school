import { PageHeader, Section, Stat } from "@/components/ui";
import { Badge, DataTable, Loading, useGet } from "@/components/kit";
import { Link } from "react-router-dom";

interface ClassItem { assignment_id: string | null; section_id: string; section: string; grade: string; subject: string | null; periods_per_week: number | null; student_count: number; is_coordinator: boolean }
interface Coord {
  section: { id: string; name: string; grade: string; capacity: number; room: string | null; student_count: number };
  students: { student_id: string; roll_number: number | null; admission_number: string; first_name: string; last_name: string; gender: string }[];
  attendance_today: { submitted: boolean; marked: number; unmarked: number };
  report_cards_missing_remarks: number;
}

function Coordinator() {
  const q = useGet<Coord>(["my-coordinator"], "/teachers/me/coordinator-section");
  if (q.isLoading || q.error) return null; // 404 simply means not a coordinator
  const d = q.data;
  if (!d) return null;
  return (
    <Section title={`My coordinated class – ${d.section.grade} ${d.section.name}`}>
      <div className="mb-4 grid gap-3 sm:grid-cols-4">
        <Stat label="Students" value={d.section.student_count} hint={`Capacity ${d.section.capacity}${d.section.room ? ` · Room ${d.section.room}` : ""}`} />
        <Stat label="Attendance today" value={d.attendance_today.submitted ? "Submitted" : "Pending"} tone={d.attendance_today.submitted ? "good" : "warn"} hint={`${d.attendance_today.marked} marked, ${d.attendance_today.unmarked} unmarked`} />
        <Stat label="Report cards without remarks" value={d.report_cards_missing_remarks} tone={d.report_cards_missing_remarks ? "warn" : "good"} />
      </div>
      <DataTable rows={d.students} rowKey={(s) => s.student_id} empty="No students in this class yet."
        columns={[
          { header: "Roll", cell: (s) => s.roll_number ?? "–" }, { header: "Adm. no.", cell: (s) => s.admission_number },
          { header: "Name", cell: (s) => <Link className="font-medium text-brand-700 hover:underline" to={`/students/${s.student_id}`}>{s.first_name} {s.last_name}</Link> },
          { header: "Gender", cell: (s) => <span className="capitalize">{s.gender}</span> },
        ]} />
    </Section>
  );
}

export default function MyClasses() {
  const q = useGet<{ items: ClassItem[] }>(["my-classes"], "/teachers/me/classes");
  return (
    <>
      <PageHeader title="My classes" subtitle="Sections and subjects assigned to you this academic year." />
      <div className="space-y-4">
        <Section title="Teaching assignments">
          <Loading q={q}>{(d) => (
            <DataTable rows={d.items} rowKey={(c) => `${c.section_id}-${c.assignment_id ?? "coord"}`} empty="You have no classes assigned yet."
              columns={[
                { header: "Class", cell: (c) => <span className="font-medium">{c.grade} – {c.section}</span> },
                { header: "Subject", cell: (c) => c.subject ?? "Class coordinator only" },
                { header: "Periods / week", cell: (c) => c.periods_per_week ?? "–" },
                { header: "Students", cell: (c) => c.student_count },
                { header: "", cell: (c) => c.is_coordinator && <Badge tone="good">coordinator</Badge> },
              ]} />
          )}</Loading>
        </Section>
        <Coordinator />
      </div>
    </>
  );
}
