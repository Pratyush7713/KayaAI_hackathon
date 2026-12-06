"use client";

import * as React from "react";
import { useParams } from "next/navigation";
import { Send, XCircle, Lock, CheckCircle2, MessageSquare } from "lucide-react";
import { useWorkspace } from "@/lib/workspace";
import { useAuth } from "@/lib/auth";
import { can, type Role } from "@/lib/roles";
import { Card, CardHeader, CardBody } from "@/components/ui/card";
import { Button, ButtonLink } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Table, THead, TH, TR, TD } from "@/components/ui/table";
import { Callout, EmptyState, KV } from "@/components/ui/misc";
import { Dialog } from "@/components/ui/dialog";
import { Textarea, Field } from "@/components/ui/form";
import { PageHeader, DemoNote } from "@/components/app/page";
import { RfqStatusBadge } from "@/components/app/status";
import { useToast } from "@/components/ui/toast";
import { formatDate, formatMoney, humanize } from "@/lib/utils";

export default function RfqDetail() {
  const { id } = useParams<{ id: string }>();
  const { data, upsertRfq, setStage, notify, update, decide } = useWorkspace();
  const { user } = useAuth();
  const toast = useToast();
  const [clarify, setClarify] = React.useState<{ vendorId: string; quoteId: string } | null>(null);
  const [msg, setMsg] = React.useState("");
  const r = data.rfqs.find((x) => x.id === id);
  if (!r) return <Card><EmptyState title="RFQ not found" action={<ButtonLink href="/app/rfqs" variant="outline">All RFQs</ButtonLink>} /></Card>;
  const portal = data.portalQuotations.filter((q) => q.rfqId === id);
  const canApprove = can(user?.role as Role, "rfq:approve_distribution");

  const approveSend = async () => {
    const audit = await decide({ subjectType: "rfq_distribution", subjectId: r.id, decision: "approved" });
    upsertRfq({ ...r, status: "sent", approvedBy: user?.name, sentAt: new Date().toISOString(), vendors: r.vendors.map((v) => ({ ...v, status: "sent" })) });
    setStage(r.requestId, "rfq_sent");
    r.vendors.forEach((v) => notify({ kind: "system", title: "New RFQ received", body: `${r.id} – ${r.product} × ${r.quantity}. Deadline ${formatDate(r.deadline)}.`, href: `/vendor/rfqs/${r.id}`, audience: v.vendorId }));
    toast({ kind: "success", title: "RFQ approved & distributed", body: audit.auditLogged ? "Decision written to the audit log." : "Audit log unavailable (API offline) – recorded locally only." });
  };

  return (
    <>
      <PageHeader
        crumbs={[{ label: "RFQs", href: "/app/rfqs" }, { label: r.id }]}
        title={`${r.id} · ${r.product}`}
        badge={<RfqStatusBadge s={r.status} />}
        description={data.projects.find((p) => p.id === r.projectId)?.name}
        actions={
          <>
            {(r.status === "draft" || r.status === "pending_approval") && canApprove && <Button onClick={approveSend}><Send className="h-4 w-4" /> Approve &amp; distribute</Button>}
            {r.status === "draft" && !canApprove && <Button onClick={() => upsertRfq({ ...r, status: "pending_approval" })}>Submit for approval</Button>}
            {["sent", "viewed", "quotation_received"].includes(r.status) && canApprove && <Button variant="outline" onClick={() => { upsertRfq({ ...r, status: "closed" }); toast({ kind: "info", title: "RFQ closed", body: "No further quotations will be accepted." }); }}><Lock className="h-4 w-4" /> Close RFQ</Button>}
            {!["closed", "cancelled"].includes(r.status) && canApprove && <Button variant="ghost" className="text-red-600" onClick={() => upsertRfq({ ...r, status: "cancelled" })}><XCircle className="h-4 w-4" /> Cancel</Button>}
            {r.requestId === "REQ-DC-SW-100" && <ButtonLink href="/app/bid-comparison" variant="subtle">Bid comparison</ButtonLink>}
          </>
        }
      />
      {r.status === "pending_approval" && !canApprove && <Callout tone="info" className="mb-5">Waiting for a Procurement Manager to approve distribution.</Callout>}
      <div className="grid gap-6 lg:grid-cols-[1fr_1.5fr]">
        <Card className="h-fit">
          <CardHeader title="RFQ information" />
          <CardBody className="divide-y divide-line py-2">
            <KV k="Requirement" v={<span className="font-mono">{r.requestId}</span>} />
            <KV k="Quantity" v={`${r.quantity.toLocaleString()} ${r.unit}`} />
            <KV k="Submission deadline" v={formatDate(r.deadline)} />
            <KV k="Delivery" v={r.deliveryRequirements} />
            <KV k="Payment terms" v={r.paymentTerms} />
            <KV k="Warranty" v={r.warranty} />
            <KV k="Conditions" v={r.conditions || "—"} />
            <KV k="Created" v={`${r.createdBy} · ${formatDate(r.createdAt)}`} />
            <KV k="Approved by" v={r.approvedBy ?? "—"} />
            <div className="py-2">
              <p className="mb-1.5 text-sm text-ink-500">Specifications</p>
              {r.specs.map((s) => <p key={s.parameter} className="text-sm">{s.parameter}: <b>{s.rule === "min" ? "≥ " : ""}{s.value} {s.unit}</b></p>)}
            </div>
          </CardBody>
        </Card>
        <div className="space-y-6">
          <Card>
            <CardHeader title="Vendor responses" description="Delivery status via the supplier portal" />
            <Table>
              <THead><tr><TH>Vendor</TH><TH>Status</TH><TH>Responded</TH></tr></THead>
              <tbody>
                {r.vendors.map((v) => {
                  const pq = portal.find((q) => q.vendorId === v.vendorId && q.status !== "superseded");
                  const status = pq ? "responded" : v.status;
                  return (
                    <TR key={v.vendorId}>
                      <TD className="font-medium">{v.vendorName}</TD>
                      <TD><Badge tone={status === "responded" ? "green" : status === "viewed" ? "brand" : status === "not_sent" ? "slate" : "blue"} dot>{humanize(status)}</Badge></TD>
                      <TD className="text-ink-500">{pq ? formatDate(pq.submittedAt, true) : v.respondedAt ? formatDate(v.respondedAt, true) : "—"}</TD>
                    </TR>
                  );
                })}
              </tbody>
            </Table>
          </Card>
          <Card>
            <CardHeader title="Quotations received" />
            {r.id === "RFQ-2026-0141" && (
              <div className="border-b border-line px-5 py-3 text-[13px] text-ink-500">
                4 quotations for this RFQ are held in the agent data store. <ButtonLink href="/app/quotations" size="sm" variant="ghost">Open in Quotations</ButtonLink>
              </div>
            )}
            {portal.length === 0 ? (
              r.id !== "RFQ-2026-0141" && <EmptyState title="No quotations submitted through the portal yet" />
            ) : (
              <Table>
                <THead><tr><TH>Vendor</TH><TH>Model</TH><TH className="text-right">Unit price</TH><TH className="text-right">Delivery</TH><TH>Rev.</TH><TH>Status</TH><TH /></tr></THead>
                <tbody>
                  {portal.map((q) => (
                    <TR key={q.id}>
                      <TD>{q.vendorName}</TD>
                      <TD className="font-mono text-[12.5px]">{q.productModel}</TD>
                      <TD className="text-right tabular">{formatMoney(q.unitPrice)}</TD>
                      <TD className="text-right tabular">{q.deliveryDays} d</TD>
                      <TD>R{q.revision}</TD>
                      <TD><Badge tone={q.status === "submitted" ? "green" : q.status === "revision_requested" ? "amber" : "slate"}>{humanize(q.status)}</Badge></TD>
                      <TD className="text-right">{q.status === "submitted" && <Button size="sm" variant="ghost" onClick={() => setClarify({ vendorId: q.vendorId, quoteId: q.id })}><MessageSquare className="h-3.5 w-3.5" />Request revision</Button>}</TD>
                    </TR>
                  ))}
                </tbody>
              </Table>
            )}
          </Card>
        </div>
      </div>
      <Dialog open={!!clarify} onClose={() => setClarify(null)} title="Request clarification / revised quotation" footer={<><Button variant="outline" onClick={() => setClarify(null)}>Cancel</Button><Button disabled={!msg.trim()} onClick={() => {
        update((d) => ({ ...d, portalQuotations: d.portalQuotations.map((q) => (q.id === clarify!.quoteId ? { ...q, status: "revision_requested", clarificationRequest: msg } : q)) }));
        notify({ kind: "quotation", title: "Clarification requested", body: `${r.id}: ${msg}`, href: `/vendor/rfqs/${r.id}`, audience: clarify!.vendorId });
        toast({ kind: "success", title: "Request sent to vendor portal" });
        setClarify(null); setMsg("");
      }}><CheckCircle2 className="h-4 w-4" /> Send</Button></>}>
        <Field label="Message to vendor"><Textarea value={msg} onChange={(e) => setMsg(e.target.value)} placeholder="Please confirm installation scope and resubmit with a revised price…" /></Field>
      </Dialog>
      <DemoNote />
    </>
  );
}
