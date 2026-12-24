import { FormEvent, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Sparkles, ArrowRight } from "lucide-react";
import { useAuth } from "@/lib/auth";

const EXAMPLES: Record<string, string[]> = {
  admin: ["Which students have attendance below 75%?", "How much fee is pending?", "How is Grade 3 performing?"],
  teacher: ["Which of my students are often absent?", "How did my class do in the last exam?", "What events are coming up?"],
  parent: ["How is my child's attendance?", "How did my child do in the last exam?", "What fees are pending?"],
};

export default function AiCard() {
  const { persona, can } = useAuth();
  const nav = useNavigate();
  const [q, setQ] = useState("");
  const staff = persona === "admin" || persona === "teacher";
  const links = [
    { to: "/ai/insights", label: "Insights", show: staff && can("ai:read") },
    { to: "/ai/risk", label: "Attendance risk", show: staff && can("ai:read") },
    { to: "/ai/analysis", label: "Academic analysis", show: staff && can("ai:read") },
    { to: "/ai/finance", label: "Finance insights", show: staff && can("ai:finance") },
  ].filter((l) => l.show);

  const ask = (text: string) => { const t = text.trim(); if (t) nav(`/ai/assistant?q=${encodeURIComponent(t)}`); };
  const submit = (e: FormEvent) => { e.preventDefault(); ask(q); };

  return (
    <section className="rounded-2xl bg-gradient-to-br from-brand-900 to-brand-700 p-6 text-white shadow-sm">
      <div className="flex items-center gap-2 text-sm font-medium text-accent-500"><Sparkles className="h-4 w-4" /> AI insights</div>
      <h2 className="mt-1 font-display text-xl">What would you like to know?</h2>
      <form onSubmit={submit} className="mt-4 flex gap-2">
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask a question about your school…" aria-label="Ask the AI assistant"
          className="min-w-0 flex-1 rounded-lg border-0 bg-white px-4 py-2.5 text-sm text-ink outline-none focus:ring-2 focus:ring-accent-500" />
        <button className="btn bg-accent-500 text-ink hover:bg-accent-500/90"><span className="hidden sm:inline">Ask</span><ArrowRight className="h-4 w-4" /></button>
      </form>
      <div className="mt-3 flex flex-wrap gap-2">
        {(EXAMPLES[persona ?? "teacher"] ?? []).map((e) => (
          <button key={e} onClick={() => ask(e)} className="rounded-full bg-white/10 px-3 py-1 text-xs text-white/90 hover:bg-white/20">{e}</button>
        ))}
      </div>
      {links.length > 0 && (
        <div className="mt-4 flex flex-wrap gap-x-5 gap-y-1 border-t border-white/15 pt-3 text-xs text-white/75">
          {links.map((l) => <Link key={l.to} to={l.to} className="hover:text-white hover:underline">{l.label} →</Link>)}
        </div>
      )}
    </section>
  );
}
