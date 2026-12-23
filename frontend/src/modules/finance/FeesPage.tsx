import { useState } from "react";
import { useAuth } from "@/lib/auth";
import { PageHeader } from "@/components/ui";
import { Tabs } from "@/components/kit";
import InvoicesTab from "./InvoicesTab";
import PendingTab from "./PendingTab";
import { ReceiptsTab, PaymentsTab } from "./ReceiptsTab";
import { SetupTab } from "./SetupTabs";

export default function FeesPage() {
  const { can } = useAuth();
  const all = [
    { id: "invoices", label: "Invoices", ok: can("fees:read") },
    { id: "pending", label: "Pending dues", ok: can("fees:read") },
    { id: "receipts", label: "Receipts", ok: can("receipts:read") },
    { id: "payments", label: "Payments register", ok: can("fees:read") },
    { id: "setup", label: "Fee setup", ok: can("fees:read") },
  ].filter((t) => t.ok);
  const [tab, setTab] = useState(all[0]?.id ?? "invoices");
  return (
    <>
      <PageHeader title="Fees" subtitle="Invoices, collection, dues and fee setup" />
      <Tabs tabs={all} value={tab} onChange={setTab} />
      {tab === "invoices" && <InvoicesTab />}
      {tab === "pending" && <PendingTab />}
      {tab === "receipts" && <ReceiptsTab />}
      {tab === "payments" && <PaymentsTab />}
      {tab === "setup" && <SetupTab />}
    </>
  );
}
