import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Plus, Search, ArrowUpCircle } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { PageHeader, Section } from "@/components/ui";
import { Badge, DataTable, Loading, Pager, opts, usePaged } from "@/components/kit";
import { useGrades, useSections, sectionLabel } from "../administration/lookups";

export interface StudentRow {
  id: string; admission_number: string; first_name: string; middle_name: string | null; last_name: string; gender: string;
  date_of_birth: string; status: string; roll_number: number | null; section: string | null; grade: string | null;
}

export default function StudentList() {
  const nav = useNavigate();
  const { can, persona } = useAuth();
  const [q, setQ] = useState("");
  const [grade, setGrade] = useState("");
  const [section, setSection] = useState("");
  const [status, setStatus] = useState("");
  const list = usePaged<StudentRow>("students", "/students", { q, grade_id: grade, section_id: section, status });
  const grades = useGrades();
  const sections = useSections(undefined, can("sections:read"));
  const showFilters = persona !== "parent";
  const secs = (sections.data?.items ?? []).filter((s) => !grade || String(s.grade_id) === grade);
  const reset = (fn: () => void) => { fn(); list.setPage(1); };

  return (
    <>
      <PageHeader title={persona === "parent" ? "My children" : "Students"} subtitle={persona === "parent" ? "Tap a child to see their profile." : "Search and manage student records for the current academic year."}
        actions={<div className="flex gap-2">
          {can("promotions:run") && <button className="btn-ghost" onClick={() => nav("/students/promotions")}><ArrowUpCircle className="h-4 w-4" /> Promotions</button>}
          {can("students:create") && <button className="btn-primary" onClick={() => nav("/students/new")}><Plus className="h-4 w-4" /> Admit student</button>}
        </div>} />
      <Section title="Student list">
        {showFilters && (
          <div className="mb-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-ink-faint" />
              <input className="input !pl-9" placeholder="Name or admission no." value={q} onChange={(e) => reset(() => setQ(e.target.value))} />
            </div>
            <select className="input" value={grade} onChange={(e) => reset(() => { setGrade(e.target.value); setSection(""); })}>
              <option value="">All grades</option>
              {opts(grades.data?.items, (g) => String(g.id), (g) => g.name).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
            </select>
            {can("sections:read") && (
              <select className="input" value={section} onChange={(e) => reset(() => setSection(e.target.value))}>
                <option value="">All sections</option>
                {secs.map((s) => <option key={s.id} value={s.id}>{sectionLabel(s)}</option>)}
              </select>
            )}
            <select className="input" value={status} onChange={(e) => reset(() => setStatus(e.target.value))}>
              <option value="">All statuses</option>
              {["active", "transferred", "withdrawn", "graduated", "inactive"].map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          </div>
        )}
        <Loading q={list}>{(d) => (
          <>
            <DataTable rows={d.items} rowKey={(s) => s.id} onRowClick={(s) => nav(`/students/${s.id}`)} empty="No students found."
              columns={[
                { header: "Adm. no.", cell: (s) => s.admission_number },
                { header: "Name", cell: (s) => <span className="font-medium">{[s.first_name, s.middle_name, s.last_name].filter(Boolean).join(" ")}</span> },
                { header: "Class", cell: (s) => (s.grade ? `${s.grade} – ${s.section}` : "Not allocated") },
                { header: "Roll", cell: (s) => s.roll_number ?? "–" },
                { header: "Gender", cell: (s) => <span className="capitalize">{s.gender}</span> },
                { header: "Status", cell: (s) => <Badge>{s.status}</Badge> },
              ]} />
            <Pager page={d.page} pageSize={d.page_size} total={d.total} onPage={list.setPage} />
          </>
        )}</Loading>
      </Section>
    </>
  );
}
