"use client";

import * as React from "react";
import { useParams } from "next/navigation";
import { Printer, CheckCircle2, Send, XCircle } from "lucide-react";
import { useWorkspace } from "@/lib/workspace";
import { useAuth } from "@/lib/auth";
import { can, type Role } from "@/lib/roles";
import { poTone, poTotal, buildDelivery } from "@/lib/po";
import { Card } from "@/components/ui/card";
import { Button, ButtonLink } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Callout, EmptyState } from "@/components/ui/misc";
import { PageHeader } from "@/components/app/page";
import { LogoMark } from "@/components/app/logo";
import { useToast } from "@/components/ui/toast";
import { formatDate, formatMoney, humanize } from "@/lib/utils";

export default function PoDetail() {
  const { id } = useParams<{ id: string }>();
  const ws = useWorkspace();
  const { user } = useAuth();
  const toast = useToast();
  const p = ws.data.purchaseOrders.find((x) => x.id === id);
  if (!p) return <Card><EmptyState title="Purchase order not found" action={<ButtonLink href="/app/purchase-orders" variant="outline">All POs</ButtonLink>} /></Card>;
  const project = ws.data.projects.find((x) => x.id === p.projectId);
  const t = poTotal(p);
  const canApprove = can(user?.role as Role, "po:approve");
  const approval = ws.data.approvals.find((a) => a.type === "purchase_order" && a.subjectId === p.id);

  const approve = async () => {
    const res = await ws.decide({ approvalId: approval?.id, subjectType: "purchase_order", subjectId: p.id, decision: "approved", agentRunIds: p.agentRunIds, payload: { total: t.total } });
    ws.upsertPo({ ...p, status: "approved", approvedBy: user?.name, approvedAt: new Date().toISOString() });
    toast({ kind: "success", title: "PO approved", body: res.auditLogged ? "Recorded in the audit log. You can now issue it." : "API offline – stored locally." });
  };
  const issue = () => {
    ws.upsertPo({ ...p, status: "issued" });
    ws.setStage(p.requestId, "delivery");
    const dl = buildDelivery(p);
    ws.upsertDelivery(dl);
    ws.notify({ kind: "approval", title: "Purchase order issued", body: `${p.id} for ${p.product} × ${p.quantity}. Please confirm the order.`, href: "/vendor/deliveries", audience: p.vendorId });
    toast({ kind: "success", title: "PO issued", body: "Delivery tracking started. The vendor was notified in the supplier portal (no email sent)." });
  };

  return (
    <>
      <div className="no-print">
        <PageHeader
          crumbs={[{ label: "Purchase orders", href: "/app/purchase-orders" }, { label: p.id }]}
          title={p.id}
          badge={<Badge tone={poTone[p.status]} dot>{humanize(p.status)}</Badge>}
          description={`${p.vendorName} · ${p.product}`}
          actions={
            <>
              <Button variant="outline" onClick={() => window.print()}><Printer className="h-4 w-4" /> Export PDF</Button>
              {p.status === "pending_approval" && canApprove && <Button onClick={approve}><CheckCircle2 className="h-4 w-4" /> Approve PO</Button>}
              {p.status === "approved" && canApprove && <Button onClick={issue}><Send className="h-4 w-4" /> Issue PO</Button>}
              {["draft", "pending_approval", "approved"].includes(p.status) && canApprove && <Button variant="ghost" className="text-red-600" onClick={() => ws.upsertPo({ ...p, status: "cancelled" })}><XCircle className="h-4 w-4" /> Cancel</Button>}
            </>
          }
        />
        {p.status === "pending_approval" && (
          <Callout tone="warning" className="mb-5" title="Draft – not an official purchase order">
            {canApprove ? "Review the terms below. A PO needs authorized approval before it can be issued." : "Waiting for a Procurement Manager to approve."}
          </Callout>
        )}
        <p className="mb-3 text-[12px] text-ink-400">Export PDF opens your browser&apos;s print dialog; choose “Save as PDF”.</p>
      </div>

      <Card className="print-area mx-auto max-w-4xl p-8 md:p-12">
        <div className="flex items-start justify-between border-b border-line pb-6">
          <div className="flex items-center gap-3">
            <LogoMark className="h-9 w-9" />
            <div>
              <p className="text-lg font-semibold">Demo Infra Developers</p>
              <p className="text-[12px] text-ink-500">Procurement Department · issued via KiviAI</p>
            </div>
          </div>
          <div className="text-right">
            <p className="text-2xl font-semibold tracking-tight">PURCHASE ORDER</p>
            <p className="font-mono text-sm">{p.id}</p>
            {p.status !== "issued" && <p className="mt-1 text-[12px] font-semibold uppercase text-red-600">{humanize(p.status)} – not valid for supply</p>}
          </div>
        </div>
        <div className="grid gap-6 py-6 text-sm sm:grid-cols-3">
          <div><p className="text-[11px] font-medium uppercase tracking-wide text-ink-400">Vendor</p><p className="mt-1 font-medium">{p.vendorName}</p><p className="font-mono text-[12px] text-ink-500">{p.vendorId}</p></div>
          <div><p className="text-[11px] font-medium uppercase tracking-wide text-ink-400">Project</p><p className="mt-1 font-medium">{project?.name}</p><p className="text-[12px] text-ink-500">{p.projectId}</p></div>
          <div><p className="text-[11px] font-medium uppercase tracking-wide text-ink-400">Deliver to</p><p className="mt-1 font-medium">{p.deliveryLocation}</p><p className="text-[12px] text-ink-500">Expected {formatDate(p.expectedDelivery)}</p></div>
          <div><p className="text-[11px] font-medium uppercase tracking-wide text-ink-400">RFQ reference</p><p className="mt-1 font-mono">{p.rfqId}</p></div>
          <div><p className="text-[11px] font-medium uppercase tracking-wide text-ink-400">Quotation reference</p><p className="mt-1 font-mono">{p.quotationRef}</p></div>
          <div><p className="text-[11px] font-medium uppercase tracking-wide text-ink-400">PO date</p><p className="mt-1">{formatDate(p.createdAt)}</p></div>
        </div>
        <table className="w-full text-sm">
          <thead><tr className="border-y border-line text-left text-[11px] uppercase tracking-wide text-ink-500"><th className="py-2">Item</th><th className="py-2 text-right">Qty</th><th className="py-2 text-right">Unit price</th><th className="py-2 text-right">Amount</th></tr></thead>
          <tbody>
            <tr className="border-b border-line"><td className="py-3"><p className="font-medium">{p.product}</p>{p.model && <p className="font-mono text-[12px] text-ink-500">Model {p.model}</p>}</td><td className="py-3 text-right tabular">{p.quantity} {p.unit}</td><td className="py-3 text-right tabular">{formatMoney(p.unitPrice)}</td><td className="py-3 text-right tabular">{formatMoney(t.sub)}</td></tr>
          </tbody>
        </table>
        <div className="ml-auto mt-4 w-full max-w-xs space-y-1.5 text-sm">
          <div className="flex justify-between"><span className="text-ink-500">Subtotal</span><span className="tabular">{formatMoney(t.sub)}</span></div>
          <div className="flex justify-between"><span className="text-ink-500">Taxes ({p.taxRatePct}%)</span><span className="tabular">{formatMoney(t.tax)}</span></div>
          <div className="flex justify-between"><span className="text-ink-500">Freight / installation</span><span className="tabular">{formatMoney(p.freight)}</span></div>
          <div className="flex justify-between border-t border-line pt-2 text-base font-semibold"><span>Total cost</span><span className="tabular">{formatMoney(t.total)}</span></div>
        </div>
        <div className="mt-8 grid gap-6 border-t border-line pt-6 text-sm sm:grid-cols-2">
          <div><p className="text-[11px] font-medium uppercase tracking-wide text-ink-400">Payment terms</p><p className="mt-1">{p.paymentTerms}</p></div>
          <div><p className="text-[11px] font-medium uppercase tracking-wide text-ink-400">Warranty</p><p className="mt-1">{p.warranty}</p></div>
        </div>
        <div className="mt-10 grid gap-6 text-sm sm:grid-cols-2">
          <div><p className="text-[11px] font-medium uppercase tracking-wide text-ink-400">Prepared by</p><p className="mt-1">{p.createdBy}</p></div>
          <div><p className="text-[11px] font-medium uppercase tracking-wide text-ink-400">Authorized by</p><p className="mt-1">{p.approvedBy ? `${p.approvedBy} · ${formatDate(p.approvedAt)}` : "— pending —"}</p></div>
        </div>
        {p.agentRunIds?.length ? <p className="mt-8 text-[10.5px] text-ink-400">Decision trail: agent runs {p.agentRunIds.join(", ")}</p> : null}
        {p.demo && <p className="mt-2 text-[10.5px] text-ink-400">Demo record – synthetic data.</p>}
      </Card>
    </>
  );
}
