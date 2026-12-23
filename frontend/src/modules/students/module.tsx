import { Users } from "lucide-react";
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
  nav: [{ label: "Students", to: "/students", icon: Users, permission: "students:read", order: 10 }],
};
export default mod;
