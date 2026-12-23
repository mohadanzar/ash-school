import { BookOpenCheck } from "lucide-react";
import type { AppModule } from "../types";
import AssignmentsPage from "./AssignmentsPage";

const mod: AppModule = {
  routes: [{ path: "/assignments", element: <AssignmentsPage /> }],
  nav: [{ label: "Homework", to: "/assignments", icon: BookOpenCheck, order: 40, permission: "assignments:read" }],
};
export default mod;
