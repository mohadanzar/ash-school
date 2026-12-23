import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { ErrorBox, PageHeader, Section, Spinner, money } from "@/components/ui";
import { Badge, DataTable, Loading, Modal, Pager, SelectInput, Tabs, TextArea, TextInput, fmtDate, opts, today, useAction, useGet, usePaged } from "@/components/kit";
import { Filters, Inline, ReasonModal, modeOpts, num } from "./common";

interface Cat { id: number; name: string; parent_id: number | null }
interface Vendor { id: string; name: string; contact_person: string | null; phone: string | null; email: string | null; address: string | null; gstin: string | null }
interface Expense { id: string; category_id: number; vendor_id: string | null; expense_date: string; amount: number; description: string | null; payment_mode: string | null; reference_number: string | null; status: string; submitted_by: string }

export default function ExpensesPage() {
  const { can } = useAuth();
  const [tab, setTab] = useState("expenses");
  return (
    <>
      <PageHeader title="Expenses" subtitle="Spending, approvals, vendors and budgets" />
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "expenses", label: "Expenses" }, { id: "cats", label: "Categories & vendors" }, ...(can("expenses:manage") ? [{ id: "budgets", label: "Budgets" }] : [])]} />
      {tab === "expenses" && <ExpenseList />}
      {tab === "cats" && <CatsVendors />}
      {tab === "budgets" && <Budgets />}
    </>
  );
}

const useCats = () => useGet<{ items: Cat[] }>(["expense-categories"], "/expenses/categories");
const useVendors = () => useGet<{ items: Vendor[] }>(["vendors"], "/vendors");
const EXP_STATUS = ["pending_approval", "approved", "rejected"];

function ExpenseList() {
  const { can, me } = useAuth();
  const run = useAction();
  const qc = useQueryClient();
  const [cat, setCat] = useState("");
  const [status, setStatus] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [edit, setEdit] = useState<Expense | "new" | null>(null);
  const [rejecting, setRejecting] = useState<Expense | null>(null);
  const cats = useCats();
  const vendors = useVendors();
  const q = usePaged<Expense>("expenses", "/expenses", { category_id: cat, status, from_: from, to });
  const catName = (id: number) => cats.data?.items.find((c) => c.id === id)?.name ?? "–";
  const vendorName = (id: string | null) => vendors.data?.items.find((v) => v.id === id)?.name ?? "–";
  const refresh = () => qc.invalidateQueries({ queryKey: ["expenses"] });
  return (
    <>
      <Filters>
        <Inline label="Category"><select className="input" value={cat} onChange={(e) => { setCat(e.target.value); q.setPage(1); }}><option value="">All</option>{opts(cats.data?.items, (c) => String(c.id), (c) => c.name).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select></Inline>
        <Inline label="Status"><select className="input" value={status} onChange={(e) => { setStatus(e.target.value); q.setPage(1); }}><option value="">All</option>{EXP_STATUS.map((s) => <option key={s} value={s}>{s.replace(/_/g, " ")}</option>)}</select></Inline>
        <Inline label="From"><input className="input" type="date" value={from} onChange={(e) => { setFrom(e.target.value); q.setPage(1); }} /></Inline>
        <Inline label="To"><input className="input" type="date" value={to} onChange={(e) => { setTo(e.target.value); q.setPage(1); }} /></Inline>
        {can("expenses:create") && <button className="btn-primary ml-auto" onClick={() => setEdit("new")}>New expense</button>}
      </Filters>
      <div className="card">
        {q.isLoading ? <Spinner /> : q.error ? <ErrorBox message={errorMessage(q.error)} /> : (
          <>
            <DataTable rows={q.data?.items ?? []} rowKey={(r) => r.id} empty="No expenses found." columns={[
              { header: "Date", cell: (r) => fmtDate(r.expense_date) },
              { header: "Category", cell: (r) => catName(r.category_id) },
              { header: "Vendor", cell: (r) => vendorName(r.vendor_id) },
              { header: "Description", cell: (r) => r.description ?? "–" },
              { header: "Amount", cell: (r) => money(r.amount), className: "text-right" },
              { header: "Status", cell: (r) => <Badge>{r.status}</Badge> },
              { header: "", cell: (r) => (
                <div className="flex flex-wrap gap-1">
                  {can("expenses:update") && (r.status === "pending_approval" || r.status === "rejected") && <button className="btn-ghost !px-2 !py-1 text-xs" onClick={() => setEdit(r)}>Edit</button>}
                  {can("expenses:approve") && r.status === "pending_approval" && <>
                    <button className="btn-ghost !px-2 !py-1 text-xs" title={r.submitted_by === me?.id ? "You submitted this expense; another approver is required" : undefined}
                      onClick={() => run(async () => { await api.post(`/expenses/${r.id}/approve`); refresh(); }, "Expense approved")}>Approve</button>
                    <button className="btn-ghost !px-2 !py-1 text-xs text-red-700" onClick={() => setRejecting(r)}>Reject</button>
                  </>}
                </div>) },
            ]} />
            <Pager page={q.page} pageSize={20} total={q.data?.total ?? 0} onPage={q.setPage} />
          </>
        )}
      </div>
      {edit && <ExpenseForm e={edit === "new" ? null : edit} cats={cats.data?.items ?? []} vendors={vendors.data?.items ?? []} onClose={() => setEdit(null)} onDone={refresh} />}
      <ReasonModal title="Reject expense" open={!!rejecting} onClose={() => setRejecting(null)} submitLabel="Reject"
        onSubmit={(reason) => run(async () => { await api.post(`/expenses/${rejecting!.id}/reject`, { reason }); refresh(); }, "Expense rejected")} />
    </>
  );
}

function ExpenseForm({ e, cats, vendors, onClose, onDone }: { e: Expense | null; cats: Cat[]; vendors: Vendor[]; onClose: () => void; onDone: () => void }) {
  const run = useAction();
  const [f, setF] = useState({
    category_id: e ? String(e.category_id) : "", vendor_id: e?.vendor_id ?? "", expense_date: e?.expense_date ?? today(), amount: e ? String(e.amount) : "",
    description: e?.description ?? "", payment_mode: e?.payment_mode ?? "", reference_number: e?.reference_number ?? "",
  });
  const s = (k: keyof typeof f) => (v: string) => setF({ ...f, [k]: v });
  return (
    <Modal title={e ? "Edit expense" : "New expense"} open onClose={onClose}>
      <form className="space-y-3" onSubmit={async (ev) => {
        ev.preventDefault();
        const body = { category_id: Number(f.category_id), vendor_id: f.vendor_id || null, expense_date: f.expense_date, amount: num(f.amount), description: f.description || null, payment_mode: f.payment_mode || null, reference_number: f.reference_number || null };
        const ok = await run(async () => { e ? await api.patch(`/expenses/${e.id}`, body) : await api.post("/expenses", body); onDone(); }, e ? "Expense updated" : "Expense submitted for approval");
        if (ok) onClose();
      }}>
        <SelectInput label="Category" value={f.category_id} onChange={s("category_id")} options={opts(cats, (c) => String(c.id), (c) => c.name)} required />
        <SelectInput label="Vendor" value={f.vendor_id} onChange={s("vendor_id")} options={opts(vendors, (v) => v.id, (v) => v.name)} placeholder="None" />
        <div className="grid grid-cols-2 gap-3">
          <TextInput label="Date" type="date" value={f.expense_date} onChange={s("expense_date")} required />
          <TextInput label="Amount" type="number" value={f.amount} onChange={s("amount")} required />
          <SelectInput label="Payment mode" value={f.payment_mode} onChange={s("payment_mode")} options={modeOpts} placeholder="Not specified" />
          <TextInput label="Reference" value={f.reference_number} onChange={s("reference_number")} />
        </div>
        <TextArea label="Description" value={f.description} onChange={s("description")} rows={2} />
        <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={onClose}>Cancel</button><button className="btn-primary" disabled={!f.category_id || num(f.amount) <= 0}>{e ? "Save" : "Submit"}</button></div>
      </form>
    </Modal>
  );
}

function CatsVendors() {
  const { can } = useAuth();
  const run = useAction();
  const qc = useQueryClient();
  const cats = useCats();
  const vendors = useVendors();
  const [catOpen, setCatOpen] = useState<Cat | "new" | null>(null);
  const [venOpen, setVenOpen] = useState<Vendor | "new" | null>(null);
  const manage = can("expenses:manage");
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Section title="Expense categories" action={manage && <button className="btn-primary" onClick={() => setCatOpen("new")}>Add</button>}>
        <Loading q={cats}>{(d) => <DataTable rows={d.items} rowKey={(r) => String(r.id)} empty="No categories." onRowClick={manage ? setCatOpen : undefined} columns={[
          { header: "Name", cell: (r) => r.name }, { header: "Parent", cell: (r) => d.items.find((c) => c.id === r.parent_id)?.name ?? "–" }]} />}</Loading>
      </Section>
      <Section title="Vendors" action={manage && <button className="btn-primary" onClick={() => setVenOpen("new")}>Add</button>}>
        <Loading q={vendors}>{(d) => <DataTable rows={d.items} rowKey={(r) => r.id} empty="No vendors." onRowClick={manage ? setVenOpen : undefined} columns={[
          { header: "Name", cell: (r) => r.name }, { header: "Contact", cell: (r) => r.contact_person ?? "–" }, { header: "Phone", cell: (r) => r.phone ?? "–" }]} />}</Loading>
      </Section>
      {catOpen && <CatForm c={catOpen === "new" ? null : catOpen} cats={cats.data?.items ?? []} onClose={() => setCatOpen(null)} onSave={async (b) => {
        if (await run(async () => { catOpen === "new" ? await api.post("/expenses/categories", b) : await api.patch(`/expenses/categories/${(catOpen as Cat).id}`, b); qc.invalidateQueries({ queryKey: ["expense-categories"] }); })) setCatOpen(null);
      }} />}
      {venOpen && <VendorForm v={venOpen === "new" ? null : venOpen} onClose={() => setVenOpen(null)} onSave={async (b) => {
        if (await run(async () => { venOpen === "new" ? await api.post("/vendors", b) : await api.patch(`/vendors/${(venOpen as Vendor).id}`, b); qc.invalidateQueries({ queryKey: ["vendors"] }); })) setVenOpen(null);
      }} />}
    </div>
  );
}

function CatForm({ c, cats, onClose, onSave }: { c: Cat | null; cats: Cat[]; onClose: () => void; onSave: (b: Record<string, unknown>) => void }) {
  const [name, setName] = useState(c?.name ?? "");
  const [parent, setParent] = useState(c?.parent_id ? String(c.parent_id) : "");
  return (
    <Modal title={c ? "Edit category" : "New expense category"} open onClose={onClose}>
      <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); onSave({ name, parent_id: parent ? Number(parent) : null }); }}>
        <TextInput label="Name" value={name} onChange={setName} required />
        <SelectInput label="Parent category" value={parent} onChange={setParent} options={opts(cats.filter((x) => x.id !== c?.id), (x) => String(x.id), (x) => x.name)} placeholder="None" />
        <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={onClose}>Cancel</button><button className="btn-primary" disabled={name.trim().length < 2}>Save</button></div>
      </form>
    </Modal>
  );
}

function VendorForm({ v, onClose, onSave }: { v: Vendor | null; onClose: () => void; onSave: (b: Record<string, unknown>) => void }) {
  const [f, setF] = useState({ name: v?.name ?? "", contact_person: v?.contact_person ?? "", phone: v?.phone ?? "", email: v?.email ?? "", address: v?.address ?? "", gstin: v?.gstin ?? "" });
  const s = (k: keyof typeof f) => (x: string) => setF({ ...f, [k]: x });
  return (
    <Modal title={v ? "Edit vendor" : "New vendor"} open onClose={onClose}>
      <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); onSave(Object.fromEntries(Object.entries(f).map(([k, x]) => [k, x || null]))); }}>
        <TextInput label="Name" value={f.name} onChange={s("name")} required />
        <div className="grid grid-cols-2 gap-3">
          <TextInput label="Contact person" value={f.contact_person} onChange={s("contact_person")} />
          <TextInput label="Phone" value={f.phone} onChange={s("phone")} />
          <TextInput label="Email" type="email" value={f.email} onChange={s("email")} />
          <TextInput label="GSTIN" value={f.gstin} onChange={s("gstin")} />
        </div>
        <TextArea label="Address" value={f.address} onChange={s("address")} rows={2} />
        <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={onClose}>Cancel</button><button className="btn-primary" disabled={f.name.trim().length < 2}>Save</button></div>
      </form>
    </Modal>
  );
}

function Budgets() {
  const run = useAction();
  const qc = useQueryClient();
  const cats = useCats();
  const q = useGet<{ academic_year_id: string; items: { category_id: number; planned_amount: number }[] }>(["budgets"], "/budgets");
  const [draft, setDraft] = useState<Record<number, string> | null>(null);
  return (
    <Section title="Budget for the current academic year">
      <Loading q={q}>{(d) => {
        const values: Record<number, string> = draft ?? Object.fromEntries(d.items.map((i) => [i.category_id, String(i.planned_amount)]));
        return (
          <form onSubmit={async (e) => {
            e.preventDefault();
            const items = Object.entries(values).filter(([, v]) => v !== "").map(([k, v]) => ({ category_id: Number(k), planned_amount: num(v) }));
            if (await run(async () => { await api.put("/budgets", { academic_year_id: d.academic_year_id, items }); setDraft(null); qc.invalidateQueries({ queryKey: ["budgets"] }); }, "Budget saved")) { /* done */ }
          }}>
            {(cats.data?.items ?? []).length === 0 ? <p className="text-sm text-ink-faint">Create expense categories first.</p> : (
              <div className="grid gap-3 sm:grid-cols-2">
                {(cats.data?.items ?? []).map((c) => (
                  <TextInput key={c.id} label={c.name} type="number" value={values[c.id] ?? ""} onChange={(v) => setDraft({ ...values, [c.id]: v })} placeholder="Planned amount" />
                ))}
              </div>
            )}
            <div className="mt-4 flex justify-end"><button className="btn-primary" disabled={Object.values(values).every((v) => v === "")}>Save budget</button></div>
          </form>
        );
      }}</Loading>
    </Section>
  );
}
