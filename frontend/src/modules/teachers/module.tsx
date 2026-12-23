import { GraduationCap, BookMarked } from "lucide-react";
import type { AppModule } from "../types";
import TeacherList from "./TeacherList";
import TeacherDetail from "./TeacherDetail";
import MyClasses from "./MyClasses";

const mod: AppModule = {
  routes: [
    { path: "/teachers", element: <TeacherList /> },
    { path: "/teachers/my-classes", element: <MyClasses /> },
    { path: "/teachers/:id", element: <TeacherDetail /> },
  ],
  nav: [
    { label: "My classes", to: "/teachers/my-classes", icon: BookMarked, personas: ["teacher"], order: 20 },
    { label: "Teachers", to: "/teachers", icon: GraduationCap, personas: ["admin"], permission: "teachers:read", order: 21 },
  ],
};
export default mod;
