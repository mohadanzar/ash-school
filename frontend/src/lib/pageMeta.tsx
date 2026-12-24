import { ReactNode, createContext, useCallback, useContext, useLayoutEffect, useMemo, useState } from "react";
import { useLocation } from "react-router-dom";
import { allNav } from "@/modules/registry";

export interface PageMeta {
  title: string;
  subtitle?: string;
}

interface PageMetaContextValue {
  meta: PageMeta | null;
  actions: ReactNode;
  setPageMeta: (meta: PageMeta | null, actions?: ReactNode) => void;
}

const PageMetaContext = createContext<PageMetaContextValue | null>(null);

function fallbackMeta(pathname: string): PageMeta {
  if (pathname === "/") return { title: "Dashboard" };
  const match = allNav
    .filter((n) => pathname === n.to || pathname.startsWith(`${n.to}/`))
    .sort((a, b) => b.to.length - a.to.length)[0];
  return { title: match?.label ?? "School ERP" };
}

export function PageMetaProvider({ children }: { children: ReactNode }) {
  const [meta, setMeta] = useState<PageMeta | null>(null);
  const [actions, setActions] = useState<ReactNode>(null);
  const setPageMeta = useCallback((next: PageMeta | null, nextActions?: ReactNode) => {
    setMeta(next);
    setActions(nextActions ?? null);
  }, []);
  const value = useMemo(() => ({ meta, actions, setPageMeta }), [meta, actions, setPageMeta]);
  return <PageMetaContext.Provider value={value}>{children}</PageMetaContext.Provider>;
}

export function useRegisterPageMeta(title: string, subtitle?: string, actions?: ReactNode) {
  const ctx = useContext(PageMetaContext);
  const setPageMeta = ctx?.setPageMeta;
  useLayoutEffect(() => {
    if (!setPageMeta) return;
    setPageMeta({ title, subtitle }, actions);
    return () => setPageMeta(null);
  }, [title, subtitle, actions, setPageMeta]);
}

export function useResolvedPageMeta(): { meta: PageMeta; actions: ReactNode } {
  const ctx = useContext(PageMetaContext);
  const location = useLocation();
  const fallback = useMemo(() => fallbackMeta(location.pathname), [location.pathname]);
  return {
    meta: ctx?.meta ?? fallback,
    actions: ctx?.actions ?? null,
  };
}