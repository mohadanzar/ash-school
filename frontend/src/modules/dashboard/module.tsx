import { LayoutDashboard } from "lucide-react";
import { useAuth } from "@/lib/auth";
import type { AppModule } from "../types";
import AdminDashboard from "./AdminDashboard";
import TeacherDashboard from "./TeacherDashboard";
import ParentDashboard from "./ParentDashboard";

function Home() {
  const { persona } = useAuth();
  if (persona === "admin") return <AdminDashboard />;
  if (persona === "parent") return <ParentDashboard />;
  return <TeacherDashboard />;
}

const mod: AppModule = {
  routes: [{ path: "/", element: <Home /> }],
  nav: [{ label: "Dashboard", to: "/", icon: LayoutDashboard, order: 0 }],
};
export default mod;
