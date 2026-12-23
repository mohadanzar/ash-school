import { Sparkles, UserX, GraduationCap, TrendingUp, MessageSquare } from "lucide-react";
import type { AppModule } from "../types";
import InsightsPage from "./InsightsPage";
import RiskPage from "./RiskPage";
import AnalysisPage from "./AnalysisPage";
import FinanceInsightsPage from "./FinanceInsightsPage";
import AssistantPage from "./AssistantPage";

const staff: ("admin" | "teacher")[] = ["admin", "teacher"];
const mod: AppModule = {
  routes: [
    { path: "/ai/insights", element: <InsightsPage /> },
    { path: "/ai/risk", element: <RiskPage /> },
    { path: "/ai/analysis", element: <AnalysisPage /> },
    { path: "/ai/finance", element: <FinanceInsightsPage /> },
    { path: "/ai/assistant", element: <AssistantPage /> },
  ],
  nav: [],
};
export default mod;
