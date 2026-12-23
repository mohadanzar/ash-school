import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { PageHeader } from "@/components/ui";
import { Badge, DataTable, Loading, Modal, SelectInput, TextInput, useAction } from "@/components/kit";
import { useGrades } from "../communication/lib";
import { Sport, useCategories, useSports } from "./lib";

export default function Sports() {
  const { can } = useAuth();
  const manage = can("activities:manage");
  const q = useSports();
  const cats = useCategories();
  const grades = useGrades();
  const gname = (id: number | null) => grades.data?.items.find((g) => g.id === id)?.name ?? "Any";
  const [form, setForm] = useState<Sport | "new" | null>(null);
  const qc = useQueryClient();
  return (
    <>
      <PageHeader title="Sports and categories" subtitle="Catalogue used when planning events"
        actions={manage ? <button className="btn-primary" onClick={() => setForm("new")}><Plus className="mr-1 h-4 w-4" />Add sport</button> : undefined} />
      <div className="grid gap-4 lg:grid-cols-[2fr_1fr]">
        <div className="card">
          <Loading q={q}>{(d) => (
            <DataTable rows={d.items} rowKey={(s) => String(s.id)} empty="No sports yet."
              columns={[
                { header: "Sport", cell: (s) => s.name },
                { header: "Type", cell: (s) => <Badge tone="neutral">{s.sport_type}</Badge> },
                { header: "From grade", cell: (s) => gname(s.min_grade_id) },
                { header: "To grade", cell: (s) => gname(s.max_grade_id) },
                ...(manage ? [{ header: "", cell: (s: Sport) => <button className="btn-ghost !py-1" onClick={() => setForm(s)}>Edit</button> }] : []),
              ]} />
          )}</Loading>
        </div>
        <div className="card">
          <h2 className="mb-2 text-sm font-semibold">Activity categories</h2>
          <Loading q={cats}>{(d) => <ul className="space-y-1 text-sm">{d.items.map((c) => <li key={c.id}>{c.name} <span className="text-xs text-ink-faint">{c.code}</span></li>)}</ul>}</Loading>
        </div>
      </div>
      {form && <SportForm existing={form === "new" ? null : form} onClose={() => setForm(null)} onSaved={() => { setForm(null); qc.invalidateQueries({ queryKey: ["sports"] }); }} />}
    </>
  );
}

function SportForm({ existing, onClose, onSaved }: { existing: Sport | null; onClose: () => void; onSaved: () => void }) {
  const run = useAction();
  const grades = useGrades();
  const [f, setF] = useState({ name: existing?.name ?? "", sport_type: existing?.sport_type ?? "individual", min: String(existing?.min_grade_id ?? ""), max: String(existing?.max_grade_id ?? "") });
  const gopts = (grades.data?.items ?? []).map((g) => ({ value: String(g.id), label: g.name }));
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const body = { name: f.name, sport_type: f.sport_type, min_grade_id: f.min ? Number(f.min) : null, max_grade_id: f.max ? Number(f.max) : null };
    if (await run(async () => { if (existing) await api.patch(`/sports/${existing.id}`, body); else await api.post("/sports", body); }, "Saved")) onSaved();
  };
  return (
    <Modal title={existing ? "Edit sport" : "Add sport"} open onClose={onClose}>
      <form onSubmit={submit} className="space-y-3">
        <TextInput label="Name" value={f.name} onChange={(v) => setF({ ...f, name: v })} required />
        <SelectInput label="Type" value={f.sport_type} onChange={(v) => setF({ ...f, sport_type: v })} options={[{ value: "individual", label: "Individual" }, { value: "team", label: "Team" }]} required />
        <div className="grid grid-cols-2 gap-3">
          <SelectInput label="Minimum grade" value={f.min} onChange={(v) => setF({ ...f, min: v })} options={gopts} placeholder="Any" />
          <SelectInput label="Maximum grade" value={f.max} onChange={(v) => setF({ ...f, max: v })} options={gopts} placeholder="Any" />
        </div>
        <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={onClose}>Cancel</button><button className="btn-primary">Save</button></div>
      </form>
    </Modal>
  );
}
