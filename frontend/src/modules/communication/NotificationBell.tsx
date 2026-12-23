import { Bell } from "lucide-react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";

/** Bell icon with the unread in-app notification count; links to /notifications. */
export default function NotificationBell() {
  const q = useQuery({
    queryKey: ["notifications", "unread-count"],
    refetchInterval: 60_000,
    queryFn: async () => (await api.get<{ unread_count: number }>("/notifications", { params: { page_size: 1 } })).data.unread_count,
  });
  const n = q.data ?? 0;
  return (
    <Link to="/notifications" className="btn-ghost relative !px-2" aria-label={n ? `${n} unread notifications` : "Notifications"}>
      <Bell className="h-5 w-5" />
      {n > 0 && (
        <span className="absolute -right-0.5 -top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-red-600 px-1 text-[10px] font-semibold text-white">
          {n > 99 ? "99+" : n}
        </span>
      )}
    </Link>
  );
}
