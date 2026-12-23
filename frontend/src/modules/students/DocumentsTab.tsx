import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Upload } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Badge, DataTable, Loading, SelectInput, fmtDate, useAction, useGet, useToast } from "@/components/kit";
import { openFile } from "./files";

const TYPES = ["birth_certificate", "transfer_certificate", "photo", "address_proof", "medical", "other"].map((t) => ({ value: t, label: t.replace(/_/g, " ") }));
interface Doc { id: string; doc_type: string; file_url: string; verified: boolean; created_at: string }

export default function DocumentsTab({ studentId }: { studentId: string }) {
  const { can } = useAuth();
  const toast = useToast();
  const run = useAction();
  const qc = useQueryClient();
  const q = useGet<{ items: Doc[] }>(["docs", studentId], `/students/${studentId}/documents`);
  const [type, setType] = useState("birth_certificate");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const canEdit = can("students:update");

  const upload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) { toast("Choose a file first", "err"); return; }
    const fd = new FormData();
    fd.append("doc_type", type);
    fd.append("file", file);
    setBusy(true);
    const ok = await run(() => api.post(`/students/${studentId}/documents`, fd), "Document uploaded");
    setBusy(false);
    if (ok) { setFile(null); (e.target as HTMLFormElement).reset(); qc.invalidateQueries({ queryKey: ["docs", studentId] }); }
  };
  const remove = async (d: Doc) => {
    if (!window.confirm("Delete this document?")) return;
    if (await run(() => api.delete(`/students/${studentId}/documents/${d.id}`), "Document deleted")) qc.invalidateQueries({ queryKey: ["docs", studentId] });
  };
  const view = (d: Doc) => { openFile(d.file_url).catch(() => toast("Could not open the file", "err")); };

  return (
    <div className="space-y-4">
      {canEdit && (
        <form onSubmit={upload} className="card flex flex-wrap items-end gap-3">
          <div className="w-56"><SelectInput label="Document type" value={type} onChange={setType} options={TYPES} placeholder="Type" /></div>
          <div><label className="label">File</label><input type="file" className="text-sm" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></div>
          <button className="btn-primary" disabled={busy}><Upload className="h-4 w-4" /> {busy ? "Uploading…" : "Upload"}</button>
        </form>
      )}
      <div className="card">
        <Loading q={q}>{(d) => (
          <DataTable rows={d.items} rowKey={(x) => x.id} empty="No documents uploaded."
            columns={[
              { header: "Type", cell: (x) => <span className="capitalize">{x.doc_type.replace(/_/g, " ")}</span> },
              { header: "Uploaded", cell: (x) => fmtDate(x.created_at) },
              { header: "Verified", cell: (x) => <Badge tone={x.verified ? "good" : "neutral"}>{x.verified ? "verified" : "unverified"}</Badge> },
              { header: "", className: "text-right", cell: (x) => (
                <div className="flex justify-end gap-1">
                  <button className="btn-ghost !py-1" onClick={() => view(x)}>View</button>
                  {canEdit && <button className="btn-ghost !py-1 text-red-600" onClick={() => remove(x)}>Delete</button>}
                </div>
              ) },
            ]} />
        )}</Loading>
      </div>
    </div>
  );
}
