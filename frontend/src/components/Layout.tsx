import { NavLink, Outlet } from "react-router-dom";
import { LogOut, GraduationCap } from "lucide-react";
import clsx from "clsx";
import { useAuth } from "@/lib/auth";
import { allNav } from "@/modules/registry";
import NotificationBell from "@/modules/communication/NotificationBell";

const GROUPS: { title: string; match: (to: string) => boolean }[] = [
  { title: "", match: (to) => to === "/" },
  { title: "People", match: (to) => to.startsWith("/students") || to.startsWith("/teachers") },
  { title: "Attendance", match: (to) => to.startsWith("/attendance") },
  { title: "Academics", match: (to) => ["/timetable", "/assignments", "/exams", "/report-cards"].some((p) => to.startsWith(p)) },
  { title: "Communication", match: (to) => ["/announcements", "/messages", "/calendar"].some((p) => to.startsWith(p)) },
  { title: "Activities", match: (to) => ["/events", "/achievements", "/talent", "/sports"].some((p) => to.startsWith(p)) },
  { title: "Finance", match: (to) => ["/fees", "/my-fees", "/expenses", "/finance-reports"].some((p) => to.startsWith(p)) },
  { title: "Settings", match: (to) => to.startsWith("/admin") },
];

export default function Layout() {
  const { me, persona, can, logout } = useAuth();
  const items = allNav.filter((n) => (!n.personas || (persona && n.personas.includes(persona))) && (!n.permission || can(n.permission)));
  const grouped = GROUPS.map((g) => ({ ...g, items: items.filter((n) => g.match(n.to)) })).filter((g) => g.items.length > 0);
  const known = new Set(grouped.flatMap((g) => g.items));
  const other = items.filter((n) => !known.has(n));
  if (other.length) grouped.push({ title: "More", match: () => false, items: other });
  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 flex-col bg-brand-900 text-white md:flex">
        <div className="flex items-center gap-3 px-6 py-6">
          <GraduationCap className="h-7 w-7 text-amber-500" />
          <div>
            <div className="font-display text-lg leading-tight">School ERP</div>
            <div className="text-xs text-white/60">{me?.current_academic_year?.name ?? "No active year"}</div>
          </div>
        </div>
        <nav className="flex-1 overflow-y-auto px-3 pb-4">
          {grouped.map((g) => (
            <div key={g.title || "top"} className="mb-3">
              {g.title && <div className="px-3 pb-1 pt-2 text-[11px] font-semibold uppercase tracking-wider text-white/40">{g.title}</div>}
              <div className="space-y-0.5">
                {g.items.map((n) => (
                  <NavLink key={n.to} to={n.to} end={n.to === "/"}
                    className={({ isActive }) => clsx("flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition",
                      isActive ? "bg-white/15 font-medium" : "text-white/75 hover:bg-white/10")}>
                    <n.icon className="h-4 w-4" /> {n.label}
                  </NavLink>
                ))}
              </div>
            </div>
          ))}
        </nav>
        <div className="border-t border-white/10 p-4">
          <div className="truncate text-sm font-medium">{me?.full_name}</div>
          <div className="mb-3 truncate text-xs capitalize text-white/60">{persona}</div>
          <button onClick={logout} className="flex items-center gap-2 text-xs text-white/70 hover:text-white"><LogOut className="h-3.5 w-3.5" /> Sign out</button>
        </div>
      </aside>
      <div className="min-w-0 flex-1">
        <header className="flex items-center justify-between border-b border-black/10 bg-white px-4 py-3 md:hidden">
          <span className="font-display text-brand-900">School ERP</span>
          <NotificationBell />
          <button onClick={logout} className="btn-ghost"><LogOut className="h-4 w-4" /></button>
        </header>
        <nav className="flex gap-1 overflow-x-auto border-b border-black/10 bg-white px-2 py-2 md:hidden">
          {items.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.to === "/"}
              className={({ isActive }) => clsx("whitespace-nowrap rounded-md px-3 py-1.5 text-sm", isActive ? "bg-brand-100 text-brand-900" : "text-ink-soft")}>
              {n.label}
            </NavLink>
          ))}
        </nav>
        <div className="hidden justify-end px-8 pt-4 md:flex"><NotificationBell /></div>
        <main className="mx-auto max-w-6xl p-4 md:p-8"><Outlet /></main>
      </div>
    </div>
  );
}
