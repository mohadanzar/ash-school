import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Plus, Search } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { PageHeader, Section } from "@/components/ui";
import { Badge, Checkbox, DataTable, Loading, Modal, Pager, SelectInput, TextInput, fmtDate, useAction, useGet, usePaged, useToast } from "@/components/kit";
import { CredentialsModal, FormActions } from "./shared";

interface User { id: string; email: string | null; phone: string | null; full_name: string; user_type: string; is_active: boolean; last_login_at: string | null; roles: string[] }
interface Role { id: number; name: string; description: string | null }

function RolePicker({ roles, value, onChange }: { roles: Role[]; value: string[]; onChange: (v: string[]) => void }) {
  return (
    <div className="grid gap-2 sm:grid-cols-2">
      {roles.map((r) => (
        <Checkbox key={r.id} label={r.name.replace(/_/g, " ")} checked={value.includes(r.name)}
          onChange={(on) => onChange(on ? [...value, r.name] : value.filter((n) => n !== r.name))} />
      ))}
    </div>
  );
}

function CreateUser({ roles, onDone, onCreated }: { roles: Role[]; onDone: () => void; onCreated: (id: string | null, pw: string) => void }) {
  const [f, setF] = useState({ full_name: "", email: "", phone: "", user_type: "staff" });
  const [rs, setRs] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const run = useAction();
  const toast = useToast();
  const qc = useQueryClient();
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!f.email.trim() && !f.phone.trim()) { toast("Enter an email or a phone number", "err"); return; }
    setBusy(true);
    let pw = ""; let ident: string | null = null;
    const ok = await run(async () => {
      const { data } = await api.post("/users", { full_name: f.full_name, email: f.email.trim() || null, phone: f.phone.trim() || null, user_type: f.user_type, role_names: rs });
      pw = data.temporary_password; ident = data.user.email || data.user.phone;
    }, "User created");
    setBusy(false);
    if (ok) { qc.invalidateQueries({ queryKey: ["users"] }); onDone(); onCreated(ident, pw); }
  };
  return (
    <form onSubmit={submit} className="space-y-3">
      <TextInput label="Full name" required value={f.full_name} onChange={(v) => setF({ ...f, full_name: v })} />
      <div className="grid gap-3 sm:grid-cols-2">
        <TextInput label="Email" type="email" value={f.email} onChange={(v) => setF({ ...f, email: v })} />
        <TextInput label="Phone" value={f.phone} onChange={(v) => setF({ ...f, phone: v })} />
      </div>
      <p className="text-xs text-ink-faint">An email or a phone number is required; it is the sign-in identifier.</p>
      <SelectInput label="Type" value={f.user_type} onChange={(v) => setF({ ...f, user_type: v })} options={[{ value: "staff", label: "Staff" }, { value: "guardian", label: "Parent / guardian" }]} />
      <div><label className="label">Roles</label><RolePicker roles={roles} value={rs} onChange={setRs} /></div>
      <FormActions onCancel={onDone} busy={busy} label="Create user" />
    </form>
  );
}

function RolesForm({ user, roles, onDone }: { user: User; roles: Role[]; onDone: () => void }) {
  const [rs, setRs] = useState<string[]>(user.roles);
  const [busy, setBusy] = useState(false);
  const run = useAction();
  const qc = useQueryClient();
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    const ok = await run(() => api.put(`/users/${user.id}/roles`, { role_names: rs }), "Roles updated");
    setBusy(false);
    if (ok) { qc.invalidateQueries({ queryKey: ["users"] }); onDone(); }
  };
  return (
    <form onSubmit={submit} className="space-y-3">
      <RolePicker roles={roles} value={rs} onChange={setRs} />
      <FormActions onCancel={onDone} busy={busy} />
    </form>
  );
}

export default function UsersPage() {
  const { can, me } = useAuth();
  const [q, setQ] = useState("");
  const [type, setType] = useState("");
  const list = usePaged<User>("users", "/users", { q, user_type: type });
  const roles = useGet<{ items: Role[] }>(["roles"], "/roles", {}, can("roles:read"));
  const run = useAction();
  const qc = useQueryClient();
  const [modal, setModal] = useState<"new" | { user: User } | null>(null);
  const [cred, setCred] = useState<{ identifier: string | null; password: string } | null>(null);
  const roleList = roles.data?.items ?? [];

  const reset = async (u: User) => {
    if (!window.confirm(`Reset the password for ${u.full_name}? They will be signed out.`)) return;
    let pw = "";
    const ok = await run(async () => { pw = (await api.post(`/users/${u.id}/reset-password`)).data.temporary_password; }, "Password reset");
    if (ok) setCred({ identifier: u.email || u.phone, password: pw });
  };
  const toggle = async (u: User) => {
    if (await run(() => api.patch(`/users/${u.id}`, { is_active: !u.is_active }), u.is_active ? "User deactivated" : "User activated")) qc.invalidateQueries({ queryKey: ["users"] });
  };

  return (
    <>
      <PageHeader title="Users & roles" subtitle="Sign-in accounts, role assignment and password resets."
        actions={can("users:create") && <button className="btn-primary" onClick={() => setModal("new")}><Plus className="h-4 w-4" /> New user</button>} />
      <Section title="Users">
        <div className="mb-3 flex flex-wrap gap-3">
          <div className="relative min-w-[14rem] flex-1">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-ink-faint" />
            <input className="input !pl-9" placeholder="Search name, email or phone" value={q} onChange={(e) => { setQ(e.target.value); list.setPage(1); }} />
          </div>
          <select className="input !w-44" value={type} onChange={(e) => { setType(e.target.value); list.setPage(1); }}>
            <option value="">All types</option><option value="staff">Staff</option><option value="guardian">Parents</option>
          </select>
        </div>
        <Loading q={list}>{(d) => (
          <>
            <DataTable rows={d.items} rowKey={(u) => u.id} empty="No users match."
              columns={[
                { header: "Name", cell: (u) => <span className="font-medium">{u.full_name}</span> },
                { header: "Sign-in", cell: (u) => u.email || u.phone || "–" },
                { header: "Type", cell: (u) => <Badge tone="neutral">{u.user_type}</Badge> },
                { header: "Roles", cell: (u) => u.roles.length ? u.roles.map((r) => r.replace(/_/g, " ")).join(", ") : "–" },
                { header: "Last login", cell: (u) => fmtDate(u.last_login_at) },
                { header: "Status", cell: (u) => <Badge>{u.is_active ? "active" : "inactive"}</Badge> },
                { header: "", className: "text-right", cell: (u) => (
                  <div className="flex flex-wrap justify-end gap-1">
                    {can("roles:assign") && <button className="btn-ghost !py-1" onClick={() => setModal({ user: u })}>Roles</button>}
                    {can("users:update") && <button className="btn-ghost !py-1" onClick={() => reset(u)}>Reset password</button>}
                    {can("users:update") && u.id !== me?.id && <button className="btn-ghost !py-1" onClick={() => toggle(u)}>{u.is_active ? "Deactivate" : "Activate"}</button>}
                  </div>
                ) },
              ]} />
            <Pager page={d.page} pageSize={d.page_size} total={d.total} onPage={list.setPage} />
          </>
        )}</Loading>
      </Section>
      <Modal title="New user" open={modal === "new"} onClose={() => setModal(null)} wide>
        {modal === "new" && <CreateUser roles={roleList} onDone={() => setModal(null)} onCreated={(identifier, password) => setCred({ identifier, password })} />}
      </Modal>
      <Modal title={modal && modal !== "new" ? `Roles for ${modal.user.full_name}` : "Roles"} open={modal !== null && modal !== "new"} onClose={() => setModal(null)}>
        {modal && modal !== "new" && <RolesForm user={modal.user} roles={roleList} onDone={() => setModal(null)} />}
      </Modal>
      <CredentialsModal identifier={cred?.identifier} password={cred?.password ?? null} onClose={() => setCred(null)} />
    </>
  );
}
