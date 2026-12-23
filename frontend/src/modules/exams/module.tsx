import { ClipboardList, FileBadge } from "lucide-react";
import type { AppModule } from "../types";
import ExamsPage from "./ExamsPage";
import ReportCardsPage from "./ReportCardsPage";

const mod: AppModule = {
  routes: [
    { path: "/exams", element: <ExamsPage /> },
    { path: "/report-cards", element: <ReportCardsPage /> },
  ],
  nav: [
    { label: "Exams", to: "/exams", icon: ClipboardList, order: 45, permission: "exams:read" },
    { label: "Report cards", to: "/report-cards", icon: FileBadge, order: 46, permission: "report_cards:read" },
  ],
};
export default mod;
