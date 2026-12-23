import { School, CalendarRange, LayoutGrid, BookOpen, UserCog } from "lucide-react";
import type { AppModule } from "../types";
import SchoolPage from "./SchoolPage";
import YearsPage from "./YearsPage";
import ClassesPage from "./ClassesPage";
import SubjectsPage from "./SubjectsPage";
import UsersPage from "./UsersPage";

const mod: AppModule = {
  routes: [
    { path: "/admin/school", element: <SchoolPage /> },
    { path: "/admin/years", element: <YearsPage /> },
    { path: "/admin/classes", element: <ClassesPage /> },
    { path: "/admin/subjects", element: <SubjectsPage /> },
    { path: "/admin/users", element: <UsersPage /> },
  ],
  nav: [
    { label: "School profile", to: "/admin/school", icon: School, personas: ["admin"], order: 60 },
    { label: "Academic years", to: "/admin/years", icon: CalendarRange, personas: ["admin"], permission: "academic_years:read", order: 61 },
    { label: "Classes & sections", to: "/admin/classes", icon: LayoutGrid, personas: ["admin"], permission: "sections:read", order: 62 },
    { label: "Subjects", to: "/admin/subjects", icon: BookOpen, personas: ["admin"], permission: "subjects:read", order: 63 },
    { label: "Users & roles", to: "/admin/users", icon: UserCog, personas: ["admin"], permission: "users:read", order: 64 },
  ],
};
export default mod;
