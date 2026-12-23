import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Mail, Phone, Plus } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Badge, Modal, useAction } from "@/components/kit";
import { Empty } from "@/components/ui";
import { CredentialsModal, FormActions } from "../administration/shared";
import { GuardianDraft, GuardianFields, blankGuardian, guardianPayload } from "./AdmissionForm";
import type { Guardian } from "./types";

const draftOf = (g: Guardian): GuardianDraft => ({
  first_name: g.first_name, last_name: g.last_name, phone: g.phone, alternate_phone: g.alternate_phone ?? "", email: g.email ?? "",
  occupation: g.occupation ?? "", address: g.address ?? "", relationship: g.relationship, is_primary: g.is_primary,
  is_emergency_contact: g.is_emergency_contact, can_pickup: g.can_pickup, has_fee_responsibility: g.has_fee_responsibility,
});

function GuardianForm({ studentId, guardian, onDone }: { studentId: string; guardian?: Guardian; onDone: () => void }) {
  const [g, setG] = useState<GuardianDraft>(guardian ? draftOf(guardian) : blankGuardian());
  const [busy, setBusy] = useState(false);
  const run = useAction();
  const qc = useQueryClient();
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const p = guardianPayload(g);
    setBusy(true);
    const ok = await run(async () => {
      if (!guardian) { await api.post(`/students/${studentId}/guardians`, p); return; }
      const { relationship, is_primary, is_emergency_contact, can_pickup, has_fee_responsibility, ...contact } = p;
      await api.patch(`/guardians/${guardian.id}`, { ...contact, occupation: contact.occupation, address: contact.address });
      await api.patch(`/students/${studentId}/guardians/${guardian.id}`, { relationship, is_primary, is_emergency_contact, can_pickup, has_fee_responsibility });
    }, guardian ? "Guardian updated" : "Guardian added");
    setBusy(false);
    if (ok) { qc.invalidateQueries({ queryKey: ["student", studentId] }); onDone(); }
  };
  return (
    <form onSubmit={submit} className="space-y-3">
      <GuardianFields g={g} set={(p) => setG({ ...g, ...p })} />
      <FormActions onCancel={onDone} busy={busy} />
    </form>
  );
}

export default function GuardiansTab({ studentId, guardians }: { studentId: string; guardians: Guardian[] }) {
  const { can } = useAuth();
  const run = useAction();
  const qc = useQueryClient();
  const [modal, setModal] = useState<"new" | Guardian | null>(null);
  const [cred, setCred] = useState<{ identifier: string | null; password: string } | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["student", studentId] });

  const unlink = async (g: Guardian) => {
    if (!window.confirm(`Remove ${g.first_name} ${g.last_name} from this student?`)) return;
    if (await run(() => api.delete(`/students/${studentId}/guardians/${g.id}`), "Guardian removed")) refresh();
  };
  const login = async (g: Guardian) => {
    let out: { identifier: string | null; password: string } | null = null;
    const ok = await run(async () => { const d = (await api.post(`/guardians/${g.id}/create-login`, {})).data; out = { identifier: d.login.identifier, password: d.login.temporary_password }; }, "Parent login created");
    if (ok && out) { setCred(out); refresh(); }
  };

  return (
    <div>
      {can("guardians:create") && can("guardians:update") && (
        <div className="mb-3 flex justify-end"><button className="btn-primary" onClick={() => setModal("new")}><Plus className="h-4 w-4" /> Add guardian</button></div>
      )}
      {guardians.length === 0 ? <Empty>No guardians on record.</Empty> : (
        <div className="grid gap-3 md:grid-cols-2">
          {guardians.map((g) => (
            <div key={g.id} className="card">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="font-medium">{g.first_name} {g.last_name}</div>
                  <div className="text-xs capitalize text-ink-soft">{g.relationship}</div>
                </div>
                <div className="flex flex-wrap justify-end gap-1">
                  {g.is_primary && <Badge tone="good">primary</Badge>}
                  {g.is_emergency_contact && <Badge tone="warn">emergency</Badge>}
                  {g.has_fee_responsibility && <Badge tone="neutral">fees</Badge>}
                  {!g.can_pickup && <Badge tone="bad">no pickup</Badge>}
                </div>
              </div>
              <div className="mt-3 space-y-1 text-sm text-ink-soft">
                <div className="flex items-center gap-2"><Phone className="h-3.5 w-3.5" /> {g.phone}{g.alternate_phone ? ` / ${g.alternate_phone}` : ""}</div>
                {g.email && <div className="flex items-center gap-2"><Mail className="h-3.5 w-3.5" /> {g.email}</div>}
                {g.occupation && <div>Occupation: {g.occupation}</div>}
                {g.address && <div>{g.address}</div>}
                <div className="text-xs">{g.has_login ? "Has parent portal login" : "No portal login"}</div>
              </div>
              {(can("guardians:update") || can("users:create")) && (
                <div className="mt-3 flex flex-wrap gap-1">
                  {can("guardians:update") && <button className="btn-ghost !py-1" onClick={() => setModal(g)}>Edit</button>}
                  {can("users:create") && !g.has_login && <button className="btn-ghost !py-1" onClick={() => login(g)}>Create login</button>}
                  {can("guardians:update") && <button className="btn-ghost !py-1 text-red-600" onClick={() => unlink(g)}>Remove</button>}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
      <Modal wide title={modal === "new" ? "Add guardian" : "Edit guardian"} open={modal !== null} onClose={() => setModal(null)}>
        {modal !== null && <GuardianForm studentId={studentId} guardian={modal === "new" ? undefined : modal} onDone={() => setModal(null)} />}
      </Modal>
      <CredentialsModal title="Parent login created" identifier={cred?.identifier} password={cred?.password ?? null} onClose={() => setCred(null)} />
    </div>
  );
}
