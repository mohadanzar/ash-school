import { Users, UserPlus, ArrowUpCircle } from "lucide-react";
import type { AppModule } from "../types";
import StudentList from "./StudentList";
import AdmissionForm from "./AdmissionForm";
import StudentDetail from "./StudentDetail";
import Promotions from "./Promotions";

const mod: AppModule = {
  routes: [
    { path: "/students", element: <StudentList /> },
    { path: "/students/new", element: <AdmissionForm /> },
    { path: "/students/promotions", element: <Promotions /> },
    { path: "/students/:id", element: <StudentDetail /> },
  ],
  nav: [
    { label: "All students", to: "/students", icon: Users, permission: "students:read", order: 10 },
    { label: "New admission", to: "/students/new", icon: UserPlus, permission: "students:create", order: 11 },
    { label: "Promotions", to: "/students/promotions", icon: ArrowUpCircle, permission: "students:update", order: 12 },
  ],
};
export default mod;
