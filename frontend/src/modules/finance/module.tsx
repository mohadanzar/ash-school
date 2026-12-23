import { Wallet, Receipt, Banknote, BarChart3 } from "lucide-react";
import type { AppModule } from "../types";
import FeesPage from "./FeesPage";
import InvoiceDetail from "./InvoiceDetail";
import MyFees from "./MyFees";
import ExpensesPage from "./ExpensesPage";
import FinanceReports from "./FinanceReports";

const mod: AppModule = {
  routes: [
    { path: "/fees", element: <FeesPage /> },
    { path: "/fees/invoices/:id", element: <InvoiceDetail /> },
    { path: "/my-fees", element: <MyFees /> },
    { path: "/expenses", element: <ExpensesPage /> },
    { path: "/finance-reports", element: <FinanceReports /> },
  ],
  nav: [
    { label: "Fees", to: "/fees", icon: Wallet, personas: ["admin", "teacher"], permission: "fees:invoice", order: 70 },
    { label: "My fees", to: "/my-fees", icon: Receipt, personas: ["parent"], order: 71 },
    { label: "Expenses", to: "/expenses", icon: Banknote, personas: ["admin", "teacher"], permission: "expenses:read", order: 72 },
    { label: "Finance reports", to: "/finance-reports", icon: BarChart3, personas: ["admin", "teacher"], permission: "reports:view_financial", order: 73 },
  ],
};
export default mod;
