import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { LogOut, GraduationCap, ChevronDown } from "lucide-react";
import clsx from "clsx";
import { useAuth } from "@/lib/auth";
import { allNav } from "@/modules/registry";
import type { NavItem } from "@/modules/types";
import AppPageHeader from "@/components/AppPageHeader";
import { PageMetaProvider } from "@/lib/pageMeta";

type NavGroup = {
  id: string;
  title: string;
  collapsible: boolean;
  match: (to: string) => boolean;
};

const GROUPS: NavGroup[] = [
  { id: "top", title: "", collapsible: false, match: (to) => to === "/" },
  { id: "students", title: "Students", collapsible: true, match: (to) => to.startsWith("/students") },
  { id: "teachers", title: "Teachers", collapsible: true, match: (to) => to.startsWith("/teachers") },
  { id: "attendance", title: "Attendance", collapsible: true, match: (to) => to.startsWith("/attendance") },
  {
    id: "academics",
    title: "Academics",
    collapsible: true,
    match: (to) => ["/timetable", "/assignments", "/exams", "/report-cards"].some((p) => to.startsWith(p)),
  },
  {
    id: "communication",
    title: "Communication",
    collapsible: true,
    match: (to) => ["/announcements", "/messages", "/calendar"].some((p) => to.startsWith(p)),
  },
  {
    id: "activities",
    title: "Activities",
    collapsible: true,
    match: (to) => ["/events", "/achievements", "/talent", "/sports"].some((p) => to.startsWith(p)),
  },
  {
    id: "finance",
    title: "Finance",
    collapsible: true,
    match: (to) => ["/fees", "/my-fees", "/expenses", "/finance-reports"].some((p) => to.startsWith(p)),
  },
  { id: "settings", title: "Settings", collapsible: true, match: (to) => to.startsWith("/admin") },
];

function pathMatchesNav(pathname: string, to: string) {
  if (to === "/") return pathname === "/";
  if (pathname === to) return true;
  return pathname.startsWith(`${to}/`);
}

function groupHasActivePath(pathname: string, items: NavItem[]) {
  return items.some((n) => pathMatchesNav(pathname, n.to));
}

export default function Layout() {
  const { me, persona, can, logout } = useAuth();
  const location = useLocation();
  const items = allNav.filter(
    (n) => (!n.personas || (persona && n.personas.includes(persona))) && (!n.permission || can(n.permission)),
  );
  const grouped = GROUPS.map((g) => ({ ...g, items: items.filter((n) => g.match(n.to)) })).filter((g) => g.items.length > 0);
  const known = new Set(grouped.flatMap((g) => g.items));
  const other = items.filter((n) => !known.has(n));
  if (other.length) grouped.push({ id: "more", title: "More", collapsible: true, match: () => false, items: other });

  const [openSections, setOpenSections] = useState<Record<string, boolean>>(() => {
    const initial: Record<string, boolean> = {};
    for (const g of grouped) {
      if (g.collapsible) initial[g.id] = groupHasActivePath(location.pathname, g.items);
    }
    return initial;
  });

  useEffect(() => {
    setOpenSections((prev) => {
      const next = { ...prev };
      for (const g of grouped) {
        if (g.collapsible && groupHasActivePath(location.pathname, g.items)) next[g.id] = true;
      }
      return next;
    });
  }, [location.pathname]);

  const toggleSection = (id: string) => {
    setOpenSections((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  return (
    <PageMetaProvider>
    <div className="flex h-screen overflow-hidden bg-paper">
      <aside className="hidden h-full w-64 shrink-0 flex-col bg-brand-900 text-white md:flex">
        <div className="flex items-center gap-3 px-6 py-6">
          <GraduationCap className="h-7 w-7 text-accent-500" />
          <div>
            <div className="font-display text-lg leading-tight">School ERP</div>
            <div className="text-xs text-white/60">{me?.current_academic_year?.name ?? "No active year"}</div>
          </div>
        </div>
        <nav className="flex-1 overflow-y-auto px-3 pb-4">
          {grouped.map((g) => {
            const isOpen = !g.collapsible || openSections[g.id];
            return (
              <div key={g.id} className="mb-1">
                {g.collapsible ? (
                  <button
                    type="button"
                    onClick={() => toggleSection(g.id)}
                    className="flex w-full items-center justify-between rounded-lg px-3 py-2 text-left text-[11px] font-semibold uppercase tracking-wider text-white/50 transition hover:bg-white/5 hover:text-white/70"
                  >
                    <span>{g.title}</span>
                    <ChevronDown
                      className={clsx("h-4 w-4 shrink-0 text-white/40 transition-transform duration-200", isOpen ? "rotate-0" : "-rotate-90")}
                    />
                  </button>
                ) : null}
                {isOpen && (
                  <div className={clsx("space-y-0.5", g.collapsible && "pb-2")}>
                    {g.items.map((n) => {
                      const hasChildNav = g.items.some((other) => other !== n && other.to.startsWith(`${n.to}/`));
                      return (
                      <NavLink
                        key={n.to}
                        to={n.to}
                        end={n.to === "/" || hasChildNav}
                        className={({ isActive }) =>
                          clsx(
                            "flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition",
                            g.collapsible && "pl-5",
                            isActive ? "bg-white/15 font-medium" : "text-white/75 hover:bg-white/10",
                          )
                        }
                      >
                        <n.icon className="h-4 w-4 shrink-0" /> {n.label}
                      </NavLink>
                    );
                    })}
                  </div>
                )}
              </div>
            );
          })}
        </nav>
        <div className="border-t border-white/10 p-4">
          <div className="truncate text-sm font-medium">{me?.full_name}</div>
          <div className="mb-3 truncate text-xs capitalize text-white/60">{persona}</div>
          <button onClick={logout} className="flex items-center gap-2 text-xs text-white/70 hover:text-white">
            <LogOut className="h-3.5 w-3.5" /> Sign out
          </button>
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex shrink-0 items-center justify-between border-b border-black/10 bg-white px-4 py-2 md:hidden">
          <span className="font-display text-sm text-brand-900">School ERP</span>
          <button onClick={logout} className="btn-ghost">
            <LogOut className="h-4 w-4" />
          </button>
        </div>
        <AppPageHeader />
        <nav className="flex shrink-0 gap-1 overflow-x-auto border-b border-black/10 bg-white px-2 py-2 md:hidden">
          {items.map((n) => (
            <NavLink
              key={n.to}
              to={n.to}
              end={n.to === "/"}
              className={({ isActive }) =>
                clsx("whitespace-nowrap rounded-md px-3 py-1.5 text-sm", isActive ? "bg-brand-100 text-brand-900" : "text-ink-soft")
              }
            >
              {n.label}
            </NavLink>
          ))}
        </nav>
        <main className="flex-1 overflow-y-auto px-4 py-6 md:px-6 lg:px-8">
          <Outlet />
        </main>
      </div>
    </div>
    </PageMetaProvider>
  );
}