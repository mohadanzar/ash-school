import { FormEvent, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { Plus, Send, Trash2, Wrench } from "lucide-react";
import clsx from "clsx";
import { api, tokens } from "@/lib/api";
import { siteUrl } from "@/lib/apiBase";
import { PageHeader } from "@/components/ui";
import { useAction, useGet, useToast } from "@/components/kit";
import { Markdown } from "./shared";

interface Source { tool: string; args?: Record<string, unknown>; refused?: boolean }
interface Msg { role: "user" | "assistant"; content: string; sources?: Source[] | null; pending?: boolean }
interface Conv { id: string; title: string; created_at: string }

const TOOL_LABEL: Record<string, string> = {
  attendance_below: "Attendance check", student_attendance: "Student attendance", student_performance: "Student performance", fee_balance: "Fee balance",
  pending_fees: "Pending fees", school_strength: "School strength", upcoming_events: "Upcoming events",
};
const SUGGESTIONS = ["Which students in Grade 3 have attendance below 75%?", "How many students are in each class?", "What events are coming up?"];

async function postChat(body: unknown, signal: AbortSignal): Promise<Response> {
  const send = () => fetch(siteUrl("/api/v1/ai/assistant/chat"), {
    method: "POST", signal,
    headers: { "Content-Type": "application/json", Accept: "text/event-stream", Authorization: `Bearer ${tokens.access ?? ""}` },
    body: JSON.stringify(body),
  });
  let res = await send();
  if (res.status === 401) { try { await api.get("/me"); } catch { /* interceptor refreshes or logs out */ } res = await send(); }
  return res;
}

export default function AssistantPage() {
  const qc = useQueryClient();
  const run = useAction();
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const [convId, setConvId] = useState<string | null>(null);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [loadingConv, setLoadingConv] = useState(false);
  const abort = useRef<AbortController | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const convs = useGet<{ items: Conv[] }>(["ai-convs"], "/ai/assistant/conversations");

  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth" }); }, [msgs]);
  useEffect(() => () => abort.current?.abort(), []);

  const open = async (id: string | null) => {
    abort.current?.abort();
    setConvId(id); setMsgs([]); setBusy(false);
    if (!id) return;
    setLoadingConv(true);
    try {
      const d = (await api.get<{ messages: Msg[] }>(`/ai/assistant/conversations/${id}`)).data;
      setMsgs(d.messages.filter((m) => m.role === "user" || m.role === "assistant"));
    } catch { toast("Could not load that conversation", "err"); }
    setLoadingConv(false);
  };

  const send = async (e?: FormEvent, preset?: string) => {
    e?.preventDefault();
    const message = (preset ?? text).trim();
    if (!message || busy) return;
    setText(""); setBusy(true);
    setMsgs((m) => [...m, { role: "user", content: message }, { role: "assistant", content: "", pending: true }]);
    const ctl = new AbortController(); abort.current = ctl;
    const patch = (fn: (m: Msg) => Msg) => setMsgs((all) => all.map((m, i) => (i === all.length - 1 ? fn(m) : m)));
    try {
      const res = await postChat({ conversation_id: convId, message, stream: true }, ctl.signal);
      if (!res.ok || !res.body) {
        let msg = "The assistant could not answer. Please try again.";
        try { msg = (await res.json())?.error?.message ?? msg; } catch { /* keep default */ }
        throw new Error(msg);
      }
      const reader = res.body.getReader(); const dec = new TextDecoder(); let buf = "";
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        let idx: number;
        while ((idx = buf.indexOf("\n\n")) >= 0) {
          const raw = buf.slice(0, idx); buf = buf.slice(idx + 2);
          let ev = "message"; let data = "";
          for (const line of raw.split("\n")) { if (line.startsWith("event:")) ev = line.slice(6).trim(); else if (line.startsWith("data:")) data += line.slice(5).trim(); }
          if (!data) continue;
          const payload = JSON.parse(data);
          if (ev === "meta") { setConvId(payload.conversation_id); patch((m) => ({ ...m, sources: payload.sources })); }
          else if (ev === "token") patch((m) => ({ ...m, content: m.content + String(payload) }));
        }
      }
      patch((m) => ({ ...m, pending: false }));
      qc.invalidateQueries({ queryKey: ["ai-convs"] });
    } catch (err) {
      if ((err as Error).name !== "AbortError") {
        toast((err as Error).message || "The assistant could not answer.", "err");
        setMsgs((all) => all.slice(0, -1).concat({ role: "assistant", content: "Sorry, I could not answer that. Please try again." }));
      }
    }
    setBusy(false);
  };

  const startQuery = useRef(params.get("q"));
  useEffect(() => {
    const q = startQuery.current;
    if (q) { startQuery.current = null; setParams({}, { replace: true }); send(undefined, q); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <>
      <PageHeader title="AI assistant" subtitle="Ask about attendance, results, fees, class strength and events. Answers only use data you are allowed to see." />
      <div className="grid gap-4 md:grid-cols-[16rem_1fr]">
        <aside className="card !p-3">
          <button className="btn-primary mb-3 w-full" onClick={() => open(null)}><Plus className="mr-1 h-4 w-4" />New chat</button>
          <div className="max-h-[28rem] space-y-1 overflow-y-auto">
            {convs.isLoading && <p className="p-2 text-xs text-ink-faint">Loading…</p>}
            {convs.data?.items.length === 0 && <p className="p-2 text-xs text-ink-faint">No conversations yet.</p>}
            {convs.data?.items.map((c) => (
              <div key={c.id} className={clsx("group flex items-center gap-1 rounded-lg px-2 py-1.5 text-sm", convId === c.id ? "bg-brand-100" : "hover:bg-black/5")}>
                <button className="min-w-0 flex-1 truncate text-left" onClick={() => open(c.id)} title={c.title}>{c.title}</button>
                <button className="btn-ghost !p-1" aria-label="Delete conversation" onClick={() => run(async () => { await api.delete(`/ai/assistant/conversations/${c.id}`); if (convId === c.id) open(null); qc.invalidateQueries({ queryKey: ["ai-convs"] }); }, "Conversation deleted")}><Trash2 className="h-3.5 w-3.5" /></button>
              </div>
            ))}
          </div>
        </aside>
        <section className="card flex h-[34rem] flex-col !p-0">
          <div className="flex-1 space-y-4 overflow-y-auto p-4" aria-live="polite">
            {loadingConv && <p className="text-sm text-ink-faint">Loading conversation…</p>}
            {!loadingConv && msgs.length === 0 && (
              <div className="py-8 text-center">
                <p className="mb-3 text-sm text-ink-soft">Try asking:</p>
                <div className="flex flex-wrap justify-center gap-2">{SUGGESTIONS.map((s) => <button key={s} className="btn-ghost border border-black/10" onClick={() => send(undefined, s)}>{s}</button>)}</div>
              </div>
            )}
            {msgs.map((m, i) => (
              <div key={i} className={clsx("flex", m.role === "user" ? "justify-end" : "justify-start")}>
                <div className={clsx("max-w-[85%] rounded-2xl px-4 py-2", m.role === "user" ? "bg-brand-600 text-white" : "bg-black/5")}>
                  {m.role === "user" ? <p className="whitespace-pre-wrap text-sm">{m.content}</p> : m.pending && !m.content ? <span className="text-sm text-ink-faint">Thinking…</span> : <Markdown text={m.content} />}
                  {m.sources && m.sources.length > 0 && (
                    <div className="mt-2 flex flex-wrap gap-1">
                      {m.sources.map((s, j) => (
                        <span key={j} title={JSON.stringify(s.args ?? {})} className={clsx("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs", s.refused ? "bg-amber-500/20 text-amber-900" : "bg-brand-100 text-brand-900")}>
                          <Wrench className="h-3 w-3" />{TOOL_LABEL[s.tool] ?? s.tool}{s.refused ? " (not permitted)" : ""}
                        </span>))}
                    </div>)}
                </div>
              </div>
            ))}
            <div ref={end} />
          </div>
          <form onSubmit={send} className="flex gap-2 border-t border-black/10 p-3">
            <input className="input" value={text} maxLength={2000} placeholder="Ask a question…" onChange={(e) => setText(e.target.value)} disabled={busy} aria-label="Message" />
            <button className="btn-primary" disabled={busy || !text.trim()} aria-label="Send"><Send className="h-4 w-4" /></button>
          </form>
        </section>
      </div>
    </>
  );
}
