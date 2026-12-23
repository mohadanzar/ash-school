import { CalendarDays } from "lucide-react";
import type { AppModule } from "../types";
import TimetablePage from "./TimetablePage";

const mod: AppModule = {
  routes: [{ path: "/timetable", element: <TimetablePage /> }],
  nav: [{ label: "Timetable", to: "/timetable", icon: CalendarDays, order: 35, permission: "timetable:read" }],
};
export default mod;
