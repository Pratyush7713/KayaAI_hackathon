"use client";

import Link from "next/link";
import { Inbox, FileText, Truck, Bell, ArrowRight } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { useVendorScope } from "@/lib/vendor-scope";
import { Card, CardHeader } from "@/components/ui/card";
import { ButtonLink } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Callout, EmptyState } from "@/components/ui/misc";
import { Table, THead, TH, TR, TD } from "@/components/ui/table";
import { PageHeader } from "@/components/app/page";
import { formatDate } from "@/lib/utils";

export default function VendorDashboard() {
  const { user } = useAuth();
  const s = useVendorScope();
  const open = s.rfqs.filter((r) => !["closed", "cancelled"].includes(r.status));
  const awaiting = open.filter((r) => !s.quotations.some((q) => q.rfqId === r.id && q.status === "submitted") && !r.vendors.find((v) => v.vendorId === s.vendorId && v.status === "responded"));
  const revisions = s.quotations.filter((q) => q.status === "revision_requested");
  return (
    <>
      <PageHeader title={`Welcome, ${user?.organization}`} description="Your RFQs, quotations and deliveries with Demo Infra Developers." />
      {!s.linked && <Callout tone="warning" className="mb-6" title="Your company profile is awaiting verification">The procurement team must link your account to a verified vendor record before you can receive RFQs. Complete your company profile and upload certifications in the meantime.</Callout>}
      {revisions.length > 0 && <Callout tone="warning" className="mb-6" title="Clarification requested">{revisions.map((q) => `${q.rfqId}: ${q.clarificationRequest}`).join(" · ")}</Callout>}
      <div className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {[
          [Inbox, "Open RFQs", open.length, "/vendor/rfqs"],
          [FileText, "Awaiting your quotation", awaiting.length, "/vendor/rfqs"],
          [Truck, "Active deliveries", s.deliveries.length, "/vendor/deliveries"],
          [Bell, "Unread notifications", s.notifications.filter((n) => !n.read).length, "/vendor/notifications"],
        ].map(([I, l, v, h]) => {
          const Icon = I as typeof Inbox;
          return (
            <Link key={l as string} href={h as string}>
              <Card className="p-5 transition hover:border-line-strong"><div className="flex items-center justify-between"><p className="text-[13px] text-ink-500">{l as string}</p><Icon className="h-4 w-4 text-ink-400" /></div><p className="mt-3 text-[28px] font-semibold tabular">{v as number}</p></Card>
            </Link>
          );
        })}
      </div>
      <Card>
        <CardHeader title="RFQs needing action" action={<ButtonLink href="/vendor/rfqs" variant="ghost" size="sm">All RFQs <ArrowRight className="h-3.5 w-3.5" /></ButtonLink>} />
        {awaiting.length === 0 ? <EmptyState title="Nothing awaiting your quotation" /> : (
          <Table>
            <THead><tr><TH>RFQ</TH><TH>Product</TH><TH className="text-right">Qty</TH><TH>Deadline</TH><TH /></tr></THead>
            <tbody>{awaiting.map((r) => (
              <TR key={r.id}>
                <TD className="font-mono text-[12.5px]">{r.id}</TD><TD>{r.product}</TD><TD className="text-right tabular">{r.quantity} {r.unit}</TD>
                <TD>{formatDate(r.deadline)}{new Date(r.deadline) < new Date() && <Badge tone="red" className="ml-2">Past deadline</Badge>}</TD>
                <TD className="text-right"><ButtonLink href={`/vendor/rfqs/${r.id}`} size="sm">Submit quotation</ButtonLink></TD>
              </TR>
            ))}</tbody>
          </Table>
        )}
      </Card>
    </>
  );
}
