import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { PageHeader, Section, Stat } from "@/components/ui";
import { DataTable, Loading, Tabs, opts, useGet } from "@/components/kit";

const COLORS = { a: "#3b8f6a", b: "#d97706", c: "#6366f1" };

interface Strength { total: number; sections: { grade: string; section: string; capacity: number | null; students: number; boys: number; girls: number; other: number }[] }
interface Perf {
  exam: string | null; narrative: string; students: number; pass_percentage: number | null; students_below_40_percent: number;
  distribution: Record<string, number>;
  subjects: { subject: string; students: number; average: number; highest: number; lowest: number; pass_percentage: number | null }[];
  sections: { section: string; average: number; students: number }[];
}

export default function ReportsPage({ embedded = false }: { embedded?: boolean }) {
  const [tab, setTab] = useState("strength");
  return (
    <>
      {!embedded && <PageHeader title="Reports" subtitle="Student strength and class performance" />}
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "strength", label: "Student strength" }, { id: "performance", label: "Class performance" }]} />
      {tab === "strength" ? <StrengthReport /> : <PerformanceReport />}
    </>
  );
}

function StrengthReport() {
  const q = useGet<Strength>(["rep-strength"], "/reports/students/strength");
  return (
    <Loading q={q}>{(d) => {
      const rows = d.sections.map((s) => ({ ...s, label: `${s.grade} ${s.section}` }));
      return (
        <>
          <div className="mb-4 grid gap-4 sm:grid-cols-3">
            <Stat label="Total students" value={d.total} />
            <Stat label="Sections" value={d.sections.length} />
            <Stat label="Boys / Girls" value={`${d.sections.reduce((a, s) => a + s.boys, 0)} / ${d.sections.reduce((a, s) => a + s.girls, 0)}`} />
          </div>
          <Section title="Strength by section">
            {rows.length === 0 ? <p className="py-4 text-center text-sm text-ink-faint">No sections for the current academic year.</p> : (
              <div className="h-72"><ResponsiveContainer><BarChart data={rows}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="label" fontSize={11} /><YAxis allowDecimals={false} fontSize={11} /><Tooltip /><Legend />
                <Bar dataKey="boys" name="Boys" stackId="g" fill={COLORS.c} /><Bar dataKey="girls" name="Girls" stackId="g" fill={COLORS.b} /><Bar dataKey="other" name="Other" stackId="g" fill={COLORS.a} /></BarChart></ResponsiveContainer></div>)}
          </Section>
          <div className="card mt-4">
            <DataTable rows={rows} rowKey={(r) => r.label} empty="No data." columns={[
              { header: "Grade", cell: (r) => r.grade }, { header: "Section", cell: (r) => r.section }, { header: "Students", cell: (r) => r.students },
              { header: "Capacity", cell: (r) => r.capacity ?? "–" }, { header: "Boys", cell: (r) => r.boys }, { header: "Girls", cell: (r) => r.girls }, { header: "Other", cell: (r) => r.other },
              { header: "Fill", cell: (r) => (r.capacity ? `${Math.round((r.students * 100) / r.capacity)}%` : "–") },
            ]} />
          </div>
        </>
      );
    }}</Loading>
  );
}

function PerformanceReport() {
  const [exam, setExam] = useState("");
  const exams = useGet<{ items: { id: string; name: string }[] }>(["exams-all"], "/exams", { page_size: 100 });
  const q = useGet<Perf>(["rep-perf", exam], "/reports/academics/class-performance", { exam_id: exam }, !!exam);
  return (
    <>
      <div className="mb-4 min-w-[14rem] max-w-sm"><label className="label">Exam</label>
        <select className="input" value={exam} onChange={(e) => setExam(e.target.value)}><option value="">Select exam…</option>{opts(exams.data?.items, (x) => x.id, (x) => x.name).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select></div>
      {!exam ? <div className="card text-center text-sm text-ink-faint">Choose an exam to see class performance.</div> : (
        <Loading q={q}>{(d) => (
          <>
            {d.narrative && <div className="mb-4 rounded-lg border border-brand-100 bg-brand-50 px-4 py-3 text-sm text-brand-900">{d.narrative}</div>}
            <div className="mb-4 grid gap-4 sm:grid-cols-3">
              <Stat label="Students assessed" value={d.students} />
              <Stat label="Pass percentage" value={d.pass_percentage != null ? `${d.pass_percentage}%` : "–"} tone="good" />
              <Stat label="Below 40%" value={d.students_below_40_percent} tone={d.students_below_40_percent ? "warn" : "default"} />
            </div>
            <div className="grid gap-4 lg:grid-cols-2">
              <Section title="Score distribution (students)">
                <div className="h-64"><ResponsiveContainer><BarChart data={Object.entries(d.distribution).map(([band, students]) => ({ band, students }))}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="band" fontSize={11} /><YAxis allowDecimals={false} fontSize={11} /><Tooltip /><Bar dataKey="students" name="Students" fill={COLORS.a} /></BarChart></ResponsiveContainer></div>
              </Section>
              <Section title="Subject averages">
                <div className="h-64"><ResponsiveContainer><BarChart data={d.subjects}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="subject" fontSize={11} /><YAxis domain={[0, 100]} fontSize={11} /><Tooltip /><Bar dataKey="average" name="Average %" fill={COLORS.b} /></BarChart></ResponsiveContainer></div>
              </Section>
            </div>
            <div className="mt-4 grid gap-4 lg:grid-cols-2">
              <Section title="Subjects"><DataTable rows={d.subjects} rowKey={(r) => r.subject} columns={[{ header: "Subject", cell: (r) => r.subject }, { header: "Students", cell: (r) => r.students }, { header: "Avg %", cell: (r) => r.average }, { header: "High", cell: (r) => r.highest }, { header: "Low", cell: (r) => r.lowest }, { header: "Pass %", cell: (r) => r.pass_percentage ?? "–" }]} /></Section>
              <Section title="Sections"><DataTable rows={d.sections} rowKey={(r) => r.section} columns={[{ header: "Section", cell: (r) => r.section }, { header: "Average %", cell: (r) => r.average }, { header: "Students", cell: (r) => r.students }]} /></Section>
            </div>
          </>
        )}</Loading>
      )}
    </>
  );
}
