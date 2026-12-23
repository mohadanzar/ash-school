import { Section, Empty } from "@/components/ui";

export interface UpcomingItem { type: string; title: string; date: string }

export default function Upcoming({ items }: { items: UpcomingItem[] }) {
  return (
    <Section title="Coming up">
      {items.length === 0 ? <Empty>Nothing scheduled.</Empty> : (
        <ul className="divide-y divide-black/5">
          {items.map((i, k) => (
            <li key={k} className="flex items-center justify-between py-2 text-sm">
              <span>{i.title}</span>
              <span className="text-xs text-ink-faint">{new Date(i.date).toLocaleDateString("en-IN", { day: "numeric", month: "short" })} · {i.type}</span>
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}
