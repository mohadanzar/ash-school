import type { AppModule } from "./types";

// Drop a new folder in src/modules with a module.tsx and it is picked up here automatically.
const found = import.meta.glob<{ default: AppModule }>("./*/module.tsx", { eager: true });

export const appModules: AppModule[] = Object.values(found).map((m) => m.default);
export const allRoutes = appModules.flatMap((m) => m.routes);
export const allNav = appModules.flatMap((m) => m.nav ?? []).sort((a, b) => (a.order ?? 50) - (b.order ?? 50));
