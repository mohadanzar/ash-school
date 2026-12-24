import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ReactNode, useEffect, useLayoutEffect } from "react";
import { useAuth } from "./auth";
import { applyThemeForUser, mergeUiThemes, persistUiThemes } from "./theme";
import { loadSchoolThemes } from "./schoolThemes";

export function ThemeProvider({ children }: { children: ReactNode }) {
  const { me, loading } = useAuth();
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["school-branding", me?.id ?? "guest"],
    queryFn: () => loadSchoolThemes(!!me),
    enabled: !!me && !loading,
    staleTime: 0,
    refetchOnWindowFocus: true,
    refetchOnMount: "always",
  });
  const themes = q.data ?? mergeUiThemes();

  useEffect(() => {
    const refresh = () => {
      qc.invalidateQueries({ queryKey: ["school-branding"] });
    };
    window.addEventListener("erp:theme-refresh", refresh);
    return () => window.removeEventListener("erp:theme-refresh", refresh);
  }, [qc]);

  useLayoutEffect(() => {
    if (!me) return;
    if (q.data) persistUiThemes(q.data);
    const themeRole = me.theme_role as keyof typeof themes | undefined;
    applyThemeForUser(me, q.data ?? undefined, themeRole ?? null);
  }, [me, q.data, themes.teacher.sidebar, themes.teacher.primary, themes.admin.sidebar]);

  return <>{children}</>;
}