import { CalendarCheck } from "lucide-react";
import type { AppModule } from "../types";
import AttendancePage from "./AttendancePage";

const mod: AppModule = {
  routes: [{ path: "/attendance", element: <AttendancePage /> }],
  nav: [{ label: "Attendance", to: "/attendance", icon: CalendarCheck, order: 30, permission: "attendance:read" }],
};
export default mod;
