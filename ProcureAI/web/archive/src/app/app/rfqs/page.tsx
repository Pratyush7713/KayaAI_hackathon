"use client";

import * as React from "react";
import Link from "next/link";
import { Plus } from "lucide-react";
import { useWorkspace } from "@/lib/workspace";
import type { RfqStatus } from "@/lib/demo/seed";
import { Card } from "@/components/ui/card";
import { ButtonLink } from "@/components/ui/button";
import { Tabs } from "@/components/ui/tabs";
import { Table, THead, TH, TR, TD } from "@/components/ui/table";
import { EmptyState, Progress } from "@/components/ui/misc";
import { PageHeader, DemoNote } from "@/components/app/page";
import { RfqStatusBadge } from "@/components/app/status";
import { formatDate } from "@/lib/utils";

const FILTERS: { value: "all" | RfqStatus; label: string }[] = [
  { value: "all", label: "All" }, { value: "draft", label: "Draft" }, { value: "pending_approval", label: "Pending approval" },
  { value: "sent", label: "Sent" }, { value: "quotation_received", label: "Quotation received" }, { value: "closed", label: "Closed" }, { value: "cancelled", label: "Cancelled" },
];

export default function RfqsPage() {
  const { data } = useWorkspace();
  const [f, setF] = React.useState<"all" | RfqStatus>("all");
  const list = data.rfqs.filter((r) => f === "all" || r.status === f || (f === "sent" && r.status === "viewed"));
  const project = (id: string) => data.projects.find((p) => p.id === id)?.name ?? id;
  return (
    <>
      <PageHeader title="RFQ Management" description="Generate, approve, distribute and track Requests for Quotation." actions={<ButtonLink href="/app/rfqs/new"><Plus className="h-4 w-4" /> New RFQ</ButtonLink>} />
      <Card>
        <Tabs className="px-3" value={f} onChange={setF} tabs={FILTERS.map((x) => ({ ...x, count: x.value === "all" ? data.rfqs.length : data.rfqs.filter((r) => r.status === x.value || (x.value === "sent" && r.status === "viewed")).length }))} />
        {list.length === 0 ? <EmptyState title="No RFQs in this status" /> : (
          <Table>
            <THead><tr><TH>RFQ</TH><TH>Project</TH><TH>Product</TH><TH className="text-right">Qty</TH><TH>Deadline</TH><TH>Responses</TH><TH>Status</TH></tr></THead>
            <tbody>
              {list.map((r) => {
                const resp = r.vendors.filter((v) => v.status === "responded").length + data.portalQuotations.filter((q) => q.rfqId === r.id && q.status === "submitted" && !r.vendors.find((v) => v.vendorId === q.vendorId && v.status === "responded")).length;
                return (
                  <TR key={r.id}>
                    <TD><Link href={`/app/rfqs/${r.id}`} className="font-mono text-[12.5px] font-medium hover:text-brand-600">{r.id}</Link></TD>
                    <TD className="max-w-[180px] truncate text-ink-500">{project(r.projectId)}</TD>
                    <TD>{r.product}</TD>
                    <TD className="text-right tabular">{r.quantity.toLocaleString()} {r.unit}</TD>
                    <TD className="whitespace-nowrap">{formatDate(r.deadline)}</TD>
                    <TD className="w-40"><div className="flex items-center gap-2"><Progress value={(resp / Math.max(1, r.vendors.length)) * 100} tone="green" /><span className="text-[12px] tabular text-ink-500">{resp}/{r.vendors.length}</span></div></TD>
                    <TD><RfqStatusBadge s={r.status} /></TD>
                  </TR>
                );
              })}
            </tbody>
          </Table>
        )}
      </Card>
      <DemoNote />
    </>
  );
}
