import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Section, money } from "@/components/ui";
import { Checkbox, DataTable, Loading, Modal, SelectInput, Tabs, TextInput, opts, useAction, useGet } from "@/components/kit";
import { freqOpts, num, useGrades, useSections, useYears } from "./common";

interface Cat { id: number; name: string; is_recurring: boolean; is_refundable: boolean }
interface Item { id?: number; fee_category_id: number; category?: string; amount: number; frequency: string; due_day: number | null; due_date: string | null }
interface Structure { id: string; academic_year_id: string; grade_id: number; name: string | null; items: Item[] }
interface Concession { id: number; name: string; concession_type: string; value: number; applies_to_category_id: number | null }

export function SetupTab() {
  const { can } = useAuth();
  const [tab, setTab] = useState("structures");
  return (
    <>
      <Tabs value={tab} onChange={setTab} tabs={[
        { id: "structures", label: "Fee structures" }, { id: "categories", label: "Categories" },
        { id: "concessions", label: "Concessions" }, ...(can("fees:manage") ? [{ id: "assign", label: "Student assignment" }] : []),
      ]} />
      {tab === "structures" && <Structures />}
      {tab === "categories" && <Categories />}
      {tab === "concessions" && <Concessions />}
      {tab === "assign" && <Assign />}
    </>
  );
}

function Categories() {
  const { can } = useAuth();
  const run = useAction();
  const qc = useQueryClient();
  const q = useGet<{ items: Cat[] }>(["fee-categories"], "/fees/categories");
  const [open, setOpen] = useState<Cat | "new" | null>(null);
  return (
    <Section title="Fee categories" action={can("fees:manage") && <button className="btn-primary" onClick={() => setOpen("new")}>Add category</button>}>
      <Loading q={q}>{(d) => (
        <DataTable rows={d.items} rowKey={(r) => String(r.id)} empty="No fee categories yet." onRowClick={can("fees:manage") ? (r) => setOpen(r) : undefined} columns={[
          { header: "Name", cell: (r) => r.name }, { header: "Recurring", cell: (r) => (r.is_recurring ? "Yes" : "No") }, { header: "Refundable", cell: (r) => (r.is_refundable ? "Yes" : "No") },
        ]} />
      )}</Loading>
      {open && <CatForm cat={open === "new" ? null : open} onClose={() => setOpen(null)} onSave={async (b) => {
        const ok = await run(async () => { open === "new" ? await api.post("/fees/categories", b) : await api.patch(`/fees/categories/${(open as Cat).id}`, b); qc.invalidateQueries({ queryKey: ["fee-categories"] }); });
        if (ok) setOpen(null);
      }} />}
    </Section>
  );
}
function CatForm({ cat, onClose, onSave }: { cat: Cat | null; onClose: () => void; onSave: (b: Record<string, unknown>) => void }) {
  const [name, setName] = useState(cat?.name ?? "");
  const [rec, setRec] = useState(cat?.is_recurring ?? false);
  const [ref, setRef] = useState(cat?.is_refundable ?? false);
  return (
    <Modal title={cat ? "Edit category" : "New fee category"} open onClose={onClose}>
      <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); onSave({ name, is_recurring: rec, is_refundable: ref }); }}>
        <TextInput label="Name" value={name} onChange={setName} required />
        <Checkbox label="Recurring (billed periodically)" checked={rec} onChange={setRec} />
        <Checkbox label="Refundable (e.g. security deposit)" checked={ref} onChange={setRef} />
        <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={onClose}>Cancel</button><button className="btn-primary" disabled={name.trim().length < 2}>Save</button></div>
      </form>
    </Modal>
  );
}

function Structures() {
  const { can } = useAuth();
  const [edit, setEdit] = useState<Structure | "new" | null>(null);
  const [clone, setClone] = useState<Structure | null>(null);
  const grades = useGrades();
  const cats = useGet<{ items: Cat[] }>(["fee-categories"], "/fees/categories");
  const q = useGet<{ items: Structure[] }>(["fee-structures"], "/fees/structures");
  const gname = (id: number) => grades.data?.items.find((g) => g.id === id)?.name ?? `Grade ${id}`;
  return (
    <>
      <div className="mb-3 flex justify-end">{can("fees:manage") && <button className="btn-primary" onClick={() => setEdit("new")}>New structure</button>}</div>
      <Loading q={q}>{(d) => d.items.length === 0 ? <div className="card text-center text-sm text-ink-faint">No fee structures for the current year.</div> : (
        <div className="grid gap-4 lg:grid-cols-2">
          {d.items.map((s) => (
            <Section key={s.id} title={`${gname(s.grade_id)}${s.name ? ` · ${s.name}` : ""}`} action={can("fees:manage") && (
              <div className="flex gap-1"><button className="btn-ghost !py-1" onClick={() => setEdit(s)}>Edit</button><button className="btn-ghost !py-1" onClick={() => setClone(s)}>Clone to year</button></div>)}>
              <DataTable rows={s.items} rowKey={(r) => String(r.fee_category_id)} columns={[
                { header: "Fee", cell: (r) => r.category }, { header: "Amount", cell: (r) => money(r.amount), className: "text-right" },
                { header: "Frequency", cell: (r) => r.frequency.replace(/_/g, " ") }, { header: "Due", cell: (r) => r.due_date ?? (r.due_day ? `day ${r.due_day}` : "–") },
              ]} />
            </Section>
          ))}
        </div>
      )}</Loading>
      {edit && <StructureForm s={edit === "new" ? null : edit} cats={cats.data?.items ?? []} onClose={() => setEdit(null)} />}
      {clone && <CloneForm s={clone} onClose={() => setClone(null)} />}
    </>
  );
}

function StructureForm({ s, cats, onClose }: { s: Structure | null; cats: Cat[]; onClose: () => void }) {
  const run = useAction();
  const qc = useQueryClient();
  const grades = useGrades();
  const [grade, setGrade] = useState(s ? String(s.grade_id) : "");
  const [name, setName] = useState(s?.name ?? "");
  const [items, setItems] = useState<Item[]>(s?.items ?? [{ fee_category_id: 0, amount: 0, frequency: "monthly", due_day: 10, due_date: null }]);
  const set = (i: number, patch: Partial<Item>) => setItems(items.map((x, j) => (j === i ? { ...x, ...patch } : x)));
  const valid = (s || grade) && items.length > 0 && items.every((i) => i.fee_category_id && num(i.amount) > 0);
  return (
    <Modal wide title={s ? "Edit fee structure" : "New fee structure"} open onClose={onClose}>
      <form className="space-y-3" onSubmit={async (e) => {
        e.preventDefault();
        const payload = items.map((i) => ({ fee_category_id: i.fee_category_id, amount: num(i.amount), frequency: i.frequency, due_day: i.due_day || null, due_date: i.due_date || null }));
        const ok = await run(async () => {
          if (s) await api.put(`/fees/structures/${s.id}`, { name: name || null, items: payload });
          else await api.post("/fees/structures", { grade_id: Number(grade), name: name || null, items: payload });
          qc.invalidateQueries({ queryKey: ["fee-structures"] });
        });
        if (ok) onClose();
      }}>
        <div className="grid gap-3 sm:grid-cols-2">
          {!s && <SelectInput label="Grade" value={grade} onChange={setGrade} options={opts(grades.data?.items, (g) => String(g.id), (g) => g.name)} required />}
          <TextInput label="Name (optional)" value={name} onChange={setName} />
        </div>
        <div className="space-y-2">
          {items.map((it, i) => (
            <div key={i} className="grid grid-cols-2 items-end gap-2 rounded-lg border border-black/10 p-2 sm:grid-cols-6">
              <div className="col-span-2"><SelectInput label="Category" value={it.fee_category_id ? String(it.fee_category_id) : ""} onChange={(v) => set(i, { fee_category_id: Number(v) })} options={opts(cats, (c) => String(c.id), (c) => c.name)} /></div>
              <TextInput label="Amount" type="number" value={it.amount || ""} onChange={(v) => set(i, { amount: num(v) })} />
              <SelectInput label="Frequency" value={it.frequency} onChange={(v) => set(i, { frequency: v })} options={freqOpts} />
              <TextInput label="Due day (1-28)" type="number" value={it.due_day ?? ""} onChange={(v) => set(i, { due_day: v ? num(v) : null })} />
              <div className="flex items-end gap-1"><TextInput label="Due date" type="date" value={it.due_date ?? ""} onChange={(v) => set(i, { due_date: v || null })} />
                <button type="button" className="btn-ghost !px-2" aria-label="Remove item" disabled={items.length === 1} onClick={() => setItems(items.filter((_, j) => j !== i))}><Trash2 className="h-4 w-4" /></button></div>
            </div>
          ))}
          <button type="button" className="btn-ghost" onClick={() => setItems([...items, { fee_category_id: 0, amount: 0, frequency: "monthly", due_day: 10, due_date: null }])}><Plus className="mr-1 h-4 w-4" />Add item</button>
        </div>
        <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={onClose}>Cancel</button><button className="btn-primary" disabled={!valid}>Save structure</button></div>
      </form>
    </Modal>
  );
}

function CloneForm({ s, onClose }: { s: Structure; onClose: () => void }) {
  const run = useAction();
  const qc = useQueryClient();
  const years = useYears();
  const [year, setYear] = useState("");
  const [pct, setPct] = useState("0");
  return (
    <Modal title="Clone fee structure" open onClose={onClose}>
      <form className="space-y-3" onSubmit={async (e) => {
        e.preventDefault();
        if (await run(async () => { await api.post(`/fees/structures/${s.id}/clone`, { target_academic_year_id: year, percent_increase: num(pct) }); qc.invalidateQueries({ queryKey: ["fee-structures"] }); }, "Structure cloned")) onClose();
      }}>
        <SelectInput label="Target academic year" value={year} onChange={setYear} options={opts((years.data?.items ?? []).filter((y) => y.id !== s.academic_year_id), (y) => y.id, (y) => y.name)} required />
        <TextInput label="Percent increase" type="number" value={pct} onChange={setPct} hint="0 to 100. Specific due dates are cleared in the copy." />
        <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={onClose}>Cancel</button><button className="btn-primary" disabled={!year}>Clone</button></div>
      </form>
    </Modal>
  );
}

function Concessions() {
  const { can } = useAuth();
  const run = useAction();
  const qc = useQueryClient();
  const q = useGet<{ items: Concession[] }>(["fee-concessions"], "/fees/concessions");
  const cats = useGet<{ items: Cat[] }>(["fee-categories"], "/fees/categories");
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ name: "", type: "percent", value: "", cat: "" });
  return (
    <Section title="Concession schemes" action={can("fees:manage") && <button className="btn-primary" onClick={() => setOpen(true)}>Add concession</button>}>
      <Loading q={q}>{(d) => (
        <DataTable rows={d.items} rowKey={(r) => String(r.id)} empty="No concessions defined." columns={[
          { header: "Name", cell: (r) => r.name }, { header: "Type", cell: (r) => r.concession_type },
          { header: "Value", cell: (r) => (r.concession_type === "percent" ? `${num(r.value)}%` : money(r.value)) },
          { header: "Applies to", cell: (r) => cats.data?.items.find((c) => c.id === r.applies_to_category_id)?.name ?? "All fees" },
        ]} />
      )}</Loading>
      <Modal title="New concession" open={open} onClose={() => setOpen(false)}>
        <form className="space-y-3" onSubmit={async (e) => {
          e.preventDefault();
          const ok = await run(async () => { await api.post("/fees/concessions", { name: f.name, concession_type: f.type, value: num(f.value), applies_to_category_id: f.cat ? Number(f.cat) : null }); qc.invalidateQueries({ queryKey: ["fee-concessions"] }); }, "Concession added");
          if (ok) { setOpen(false); setF({ name: "", type: "percent", value: "", cat: "" }); }
        }}>
          <TextInput label="Name" value={f.name} onChange={(v) => setF({ ...f, name: v })} required />
          <SelectInput label="Type" value={f.type} onChange={(v) => setF({ ...f, type: v })} options={[{ value: "percent", label: "Percent" }, { value: "fixed", label: "Fixed amount" }]} />
          <TextInput label={f.type === "percent" ? "Percent (max 100)" : "Amount"} type="number" value={f.value} onChange={(v) => setF({ ...f, value: v })} required />
          <SelectInput label="Applies to" value={f.cat} onChange={(v) => setF({ ...f, cat: v })} options={opts(cats.data?.items, (c) => String(c.id), (c) => c.name)} placeholder="All fee categories" />
          <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={() => setOpen(false)}>Cancel</button><button className="btn-primary" disabled={f.name.trim().length < 2 || num(f.value) <= 0}>Save</button></div>
        </form>
      </Modal>
    </Section>
  );
}

function Assign() {
  const run = useAction();
  const grades = useGrades();
  const [grade, setGrade] = useState("");
  const [section, setSection] = useState("");
  const [result, setResult] = useState<string | null>(null);
  const sections = useSections(grade);
  const concessions = useGet<{ items: Concession[] }>(["fee-concessions"], "/fees/concessions");
  const students = useGet<{ items: { enrollment_id: string; name: string; roll_number: string | number | null; admission_number: string }[] }>(["section-students", section], `/sections/${section}/students`, {}, !!section);
  const [enr, setEnr] = useState("");
  const [con, setCon] = useState("");
  const [amt, setAmt] = useState("");
  const [reason, setReason] = useState("");
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Section title="Bulk assign fee structure">
        <p className="mb-3 text-sm text-ink-soft">Assigns the grade's fee structure to every active student without an assignment. Students already assigned are skipped.</p>
        <div className="space-y-3">
          <SelectInput label="Grade" value={grade} onChange={(v) => { setGrade(v); setSection(""); setEnr(""); }} options={opts(grades.data?.items, (g) => String(g.id), (g) => g.name)} />
          <SelectInput label="Section (optional)" value={section} onChange={(v) => { setSection(v); setEnr(""); }} options={opts(sections.data?.items, (s) => s.id, (s) => s.name)} placeholder="Whole grade" />
          <button className="btn-primary" disabled={!grade && !section} onClick={() => run(async () => {
            const r = (await api.post<{ assigned: number; already_assigned: number }>("/fees/assignments/bulk", section ? { section_id: section } : { grade_id: Number(grade) })).data;
            setResult(`Assigned ${r.assigned} student(s); ${r.already_assigned} already had an assignment.`);
          }, "Bulk assignment complete")}>Assign</button>
          {result && <div className="rounded-lg bg-brand-50 p-3 text-sm">{result}</div>}
        </div>
      </Section>
      <Section title="Assign one student (with concession)">
        {!section ? <p className="text-sm text-ink-faint">Select a grade and section on the left to choose a student.</p> : (
          <form className="space-y-3" onSubmit={async (e) => {
            e.preventDefault();
            const body: Record<string, unknown> = { enrollment_id: enr };
            if (con) body.concession_id = Number(con); else if (num(amt) > 0) body.concession_amount = num(amt);
            if (con || num(amt) > 0) body.concession_reason = reason;
            if (await run(async () => { await api.post("/fees/assignments", body); }, "Fee assignment saved")) { setEnr(""); setCon(""); setAmt(""); setReason(""); }
          }}>
            <SelectInput label="Student" value={enr} onChange={setEnr} options={opts(students.data?.items, (s) => s.enrollment_id, (s) => `${s.roll_number ?? ""} ${s.name} (${s.admission_number})`.trim())} required />
            <SelectInput label="Concession scheme" value={con} onChange={(v) => { setCon(v); if (v) setAmt(""); }} options={opts(concessions.data?.items, (c) => String(c.id), (c) => c.name)} placeholder="None" />
            {!con && <TextInput label="Or manual concession amount" type="number" value={amt} onChange={setAmt} />}
            {(con || num(amt) > 0) && <TextInput label="Concession reason" value={reason} onChange={setReason} required />}
            <button className="btn-primary" disabled={!enr}>Save assignment</button>
          </form>
        )}
      </Section>
    </div>
  );
}
