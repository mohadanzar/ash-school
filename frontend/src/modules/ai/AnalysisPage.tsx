import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { PageHeader, Section, Stat } from "@/components/ui";
import { DataTable, Loading, Tabs, opts, useGet } from "@/components/kit";
import { CHART, Narrative, useExams, useSectionList } from "./shared";

interface Analysis {
  exam: string | null; narrative: string; students_below_40_percent: number;
  subjects: { subject: string; students: number; average: number; highest: number; lowest: number; pass_percentage: number | null }[];
  sections: { section: string; average: number; students: number }[];
}
interface Perf {
  student: string; overall_average: number | null; direction: string | null; narrative: string; attendance_percentage: number | null;
  trend: { exam: string; percentage: number }[]; strengths: string[]; weak_subjects: string[];
  subjects: { subject: string; average: number; class_average: number | null; vs_class: number | null }[];
}

export default function AnalysisPage() {
  const [tab, setTab] = useState("academic");
  return (
    <>
      <PageHeader title="Academic analysis" subtitle="Where classes and individual students stand" />
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "academic", label: "Exam analysis" }, { id: "student", label: "Student performance" }]} />
      {tab === "academic" ? <Academic /> : <Student />}
    </>
  );
}

function Academic() {
  const [exam, setExam] = useState("");
  const [section, setSection] = useState("");
  const exams = useExams();
  const sections = useSectionList();
  const q = useGet<Analysis>(["ai-analysis", exam], "/ai/academics/analysis", { exam_id: exam, section_id: section }, !!exam);
  return (
    <>
      <div className="mb-4 flex flex-wrap gap-3">
        <div className="min-w-[14rem]"><label className="label">Exam</label><select className="input" value={exam} onChange={(e) => setExam(e.target.value)}><option value="">Select exam…</option>{opts(exams.data?.items, (x) => x.id, (x) => x.name).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select></div>
        <div className="min-w-[10rem]"><label className="label">Section</label><select className="input" value={section} onChange={(e) => setSection(e.target.value)}><option value="">All my sections</option>{opts(sections.data?.items, (s) => s.id, (s) => `${s.grade} ${s.name}`).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select></div>
      </div>
      {!exam ? <div className="card text-center text-sm text-ink-faint">Choose an exam to see the analysis.</div> : (
        <Loading q={q}>{(d) => (
          <>
            {d.narrative && <Narrative>{d.narrative}</Narrative>}
            <div className="mb-4 grid gap-4 sm:grid-cols-3"><Stat label="Exam" value={<span className="text-xl">{d.exam}</span>} /><Stat label="Subjects analysed" value={d.subjects.length} /><Stat label="Students below 40%" value={d.students_below_40_percent} tone={d.students_below_40_percent ? "warn" : "default"} /></div>
            <div className="grid gap-4 lg:grid-cols-2">
              <Section title="Subject averages (weakest first)">
                <div className="h-64"><ResponsiveContainer><BarChart data={d.subjects}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="subject" fontSize={11} /><YAxis domain={[0, 100]} fontSize={11} /><Tooltip /><Bar dataKey="average" name="Average %" fill={CHART.a} /></BarChart></ResponsiveContainer></div>
                <DataTable rows={d.subjects} rowKey={(r) => r.subject} columns={[{ header: "Subject", cell: (r) => r.subject }, { header: "Avg %", cell: (r) => r.average }, { header: "High", cell: (r) => r.highest }, { header: "Low", cell: (r) => r.lowest }, { header: "Pass %", cell: (r) => r.pass_percentage ?? "–" }]} />
              </Section>
              <Section title="Sections">
                <DataTable rows={d.sections} rowKey={(r) => r.section} empty="No section data." columns={[{ header: "Section", cell: (r) => r.section }, { header: "Average %", cell: (r) => r.average }, { header: "Students", cell: (r) => r.students }]} />
              </Section>
            </div>
          </>
        )}</Loading>
      )}
    </>
  );
}

function Student() {
  const [section, setSection] = useState("");
  const [student, setStudent] = useState("");
  const sections = useSectionList();
  const students = useGet<{ items: { student_id: string; name: string }[] }>(["section-students", section], `/sections/${section}/students`, {}, !!section);
  const q = useGet<Perf>(["ai-perf", student], `/ai/students/${student}/performance`, {}, !!student);
  return (
    <>
      <div className="mb-4 flex flex-wrap gap-3">
        <div className="min-w-[10rem]"><label className="label">Section</label><select className="input" value={section} onChange={(e) => { setSection(e.target.value); setStudent(""); }}><option value="">Select…</option>{opts(sections.data?.items, (s) => s.id, (s) => `${s.grade} ${s.name}`).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select></div>
        <div className="min-w-[14rem]"><label className="label">Student</label><select className="input" value={student} disabled={!section} onChange={(e) => setStudent(e.target.value)}><option value="">Select…</option>{opts(students.data?.items, (s) => s.student_id, (s) => s.name).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select></div>
      </div>
      {!student ? <div className="card text-center text-sm text-ink-faint">Choose a section and student.</div> : (
        <Loading q={q}>{(d) => (
          <>
            <Narrative>{d.narrative}</Narrative>
            <div className="mb-4 grid gap-4 sm:grid-cols-3"><Stat label="Overall average" value={d.overall_average != null ? `${d.overall_average}%` : "–"} hint={d.direction ?? undefined} /><Stat label="Attendance" value={d.attendance_percentage != null ? `${d.attendance_percentage}%` : "–"} /><Stat label="Needs support in" value={<span className="text-lg">{d.weak_subjects.join(", ") || "None"}</span>} /></div>
            <div className="grid gap-4 lg:grid-cols-2">
              <Section title="Exam trend">
                {d.trend.length === 0 ? <p className="py-4 text-center text-sm text-ink-faint">No published results yet.</p> : <div className="h-60"><ResponsiveContainer><LineChart data={d.trend}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="exam" fontSize={11} /><YAxis domain={[0, 100]} fontSize={11} /><Tooltip /><Line dataKey="percentage" name="%" stroke={CHART.a} strokeWidth={2} /></LineChart></ResponsiveContainer></div>}
              </Section>
              <Section title="Subjects vs class average">
                <div className="h-60"><ResponsiveContainer><BarChart data={d.subjects}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="subject" fontSize={11} /><YAxis domain={[0, 100]} fontSize={11} /><Tooltip /><Legend /><Bar dataKey="average" name="Student" fill={CHART.a} /><Bar dataKey="class_average" name="Class" fill={CHART.b} /></BarChart></ResponsiveContainer></div>
              </Section>
            </div>
          </>
        )}</Loading>
      )}
    </>
  );
}
