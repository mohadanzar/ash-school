import { useResolvedPageMeta } from "@/lib/pageMeta";
import NotificationBell from "@/modules/communication/NotificationBell";

export default function AppPageHeader() {
  const { meta, actions } = useResolvedPageMeta();
  return (
    <header className="flex shrink-0 items-end justify-between gap-4 border-b border-black/10 bg-white px-4 py-4 md:px-6 lg:px-8">
      <div className="min-w-0 flex-1">
        <h1 className="font-display text-2xl font-semibold text-brand-900">{meta.title}</h1>
        {meta.subtitle ? <p className="mt-1 text-sm text-ink-soft">{meta.subtitle}</p> : null}
      </div>
      <div className="flex shrink-0 flex-wrap items-center justify-end gap-2 pb-0.5">
        {actions}
        <NotificationBell />
      </div>
    </header>
  );
}