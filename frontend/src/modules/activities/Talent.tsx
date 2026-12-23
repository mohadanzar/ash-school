import { useState } from "react";
import { PageHeader } from "@/components/ui";
import { Badge, DataTable, Loading, SelectInput, opts, useGet } from "@/components/kit";
import { useGrades } from "../communication/lib";
import { useSports } from "./lib";

interface Row { id: string; student_id: string; name: string; grade: string; section: string; sport: string; skill_level: string; rating: number | null; strengths: string | null; recommended_for_training: boolean }

export default function Talent() {
  const sports = useSports();
  const grades = useGrades();
  const [f, setF] = useState({ sport_id: "", grade_id: "", min_level: "advanced" });
  const q = useGet<{ items: Row[] }>(["talent-search"], "/talent/sports", f);
  return (
    <>
      <PageHeader title="Sports talent" subtitle="Find students for training and selection" />
      <div className="mb-4 flex flex-wrap gap-3">
        <div className="w-48"><SelectInput label="Sport" value={f.sport_id} placeholder="All sports" onChange={(v) => setF({ ...f, sport_id: v })} options={opts(sports.data?.items, (s) => String(s.id), (s) => s.name)} /></div>
        <div className="w-40"><SelectInput label="Grade" value={f.grade_id} placeholder="All grades" onChange={(v) => setF({ ...f, grade_id: v })} options={opts(grades.data?.items, (g) => String(g.id), (g) => g.name)} /></div>
        <div className="w-44"><SelectInput label="Minimum level" value={f.min_level} onChange={(v) => setF({ ...f, min_level: v || "advanced" })} options={["beginner", "intermediate", "advanced", "elite"].map((l) => ({ value: l, label: l }))} placeholder="Advanced" /></div>
      </div>
      <div className="card">
        <Loading q={q}>{(d) => (
          <DataTable rows={d.items} rowKey={(r) => r.id} empty="No students match these filters."
            columns={[
              { header: "Student", cell: (r) => r.name }, { header: "Class", cell: (r) => `${r.grade} ${r.section}` }, { header: "Sport", cell: (r) => r.sport },
              { header: "Level", cell: (r) => <Badge tone="neutral">{r.skill_level}</Badge> }, { header: "Rating", cell: (r) => r.rating ?? "–" },
              { header: "Strengths", cell: (r) => r.strengths ?? "–" }, { header: "Training", cell: (r) => r.recommended_for_training ? <Badge tone="good">recommended</Badge> : "–" },
            ]} />
        )}</Loading>
      </div>
    </>
  );
}
