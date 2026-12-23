import { PieChart } from "lucide-react";
import type { AppModule } from "../types";
import ReportsPage from "./ReportsPage";

const mod: AppModule = {
  routes: [{ path: "/reports", element: <ReportsPage /> }],
  nav: [],
};
export default mod;
