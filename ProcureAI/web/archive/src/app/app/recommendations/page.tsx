"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { CheckCircle2, XCircle, ThumbsUp, ThumbsDown, MessageSquare, RotateCcw, Ban, Shuffle, Award, UserCheck } from "lucide-react";
import { usePipeline } from "@/lib/api/hooks";
import type { RankedVendor } from "@/lib/api/types";
import { useWorkspace } from "@/lib/workspace";
import { useAuth } from "@/lib/auth";
import { can, type Role } from "@/lib/roles";
import type { PurchaseOrder } from "@/lib/demo/seed";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Callout, Progress } from "@/components/ui/misc";
import { Dialog } from "@/components/ui/dialog";
import { Field, Select, Textarea } from "@/components/ui/form";
import { PageHeader, PipelineGate, AgentRunStrip, RunAgainButton } from "@/components/app/page";
import { EvidenceList } from "@/components/app/evidence";
import { ComplianceBadge, RiskBadge, qualOutcome } from "@/components/app/status";
import { useToast } from "@/components/ui/toast";
import { addDays, cn, formatDate, formatMoney, humanize } from "@/lib/utils";

type Action = "approve" | "alternate" | "clarify" | "reject_all" | "rerun";

function Content() {
  const { data } = usePipeline();
  const ws = useWorkspace();
  const { user } = useAuth();
  const router = useRouter();
  const toast = useToast();
  const steps = data!.steps;
  const run = steps.recommendation;
  const out = run.result;
  const [action, setAction] = React.useState<Action | null>(null);
  const [comment, setComment] = React.useState("");
  const [alt, setAlt] = React.useState("");
  const approval = ws.data.approvals.find((a) => a.type === "vendor_selection" && a.subjectId === data!.requirement_id);
  const decided = approval && approval.status !== "pending";
  const canDecide = can(user?.role as Role, "vendor:approve_selection");
  const request = ws.data.requests.find((r) => r.id === data!.requirement_id);
  const eligible = out.ranked_vendors.filter((v) => v.eligible);
  const runIds = Object.values(steps).map((s) => s.run_id);

  const comp = (vid: string) => steps.technical_compliance.result.reports.find((r) => r.vendor_id === vid);
  const qual = (vid: string) => steps.vendor_prequalification.result.scorecards.find((s) => s.vendor_id === vid);
  const risk = (vid: string) => steps.delivery_risk.result.risks.find((r) => r.vendor_id === vid);
  const bid = (vid: string) => steps.bid_leveling.result.leveled_bids.find((b) => b.vendor_id === vid);

  const createPo = (v: RankedVendor) => {
    const b = bid(v.vendor_id);
    if (!b) return null;
    const po: PurchaseOrder = {
      id: `PO-${new Date().getFullYear()}-${String(Math.floor(Math.random() * 900) + 100).padStart(4, "0")}`,
      projectId: request?.projectId ?? "PRJ-DATACENTER-01",
      requestId: data!.requirement_id,
      rfqId: ws.data.rfqs.find((r) => r.requestId === data!.requirement_id)?.id ?? "—",
      quotationRef: b.quotation_id,
      vendorId: v.vendor_id, vendorName: v.vendor_name,
      product: request?.product ?? "Electrical Switch", model: comp(v.vendor_id)?.product_model ?? undefined,
      quantity: b.quantity ?? request?.quantity ?? 0, unit: request?.unit ?? "units",
      unitPrice: b.unit_price ?? 0,
      taxRatePct: b.base_total && b.taxes ? Math.round((b.taxes / b.base_total) * 100) : 18,
      freight: (b.transportation ?? 0) + (b.installation ?? 0),
      paymentTerms: b.payment_terms ?? "—", warranty: b.warranty_months ? `${b.warranty_months} months` : "—",
      deliveryLocation: request?.deliveryLocation ?? "—",
      expectedDelivery: addDays(new Date().toISOString(), b.delivery_days ?? 30).slice(0, 10),
      status: "pending_approval", createdAt: new Date().toISOString(), createdBy: user?.name ?? "—", agentRunIds: runIds, demo: false,
    };
    ws.upsertPo(po);
    ws.update((d) => ({
      ...d,
      approvals: [{ id: `APP-${Date.now()}`, type: "purchase_order", subjectId: po.id, projectId: po.projectId, title: `Issue ${po.id} – ${po.vendorName}`, requestedBy: user?.name ?? "—", requestedAt: new Date().toISOString(), status: "pending", demo: false }, ...d.approvals],
    }));
    return po;
  };

  const confirm = async () => {
    if (!action) return;
    const decision = { approve: "approved", alternate: "alternate_selected", clarify: "clarification_requested", reject_all: "rejected", rerun: "rerun_requested" }[action] as "approved";
    const chosen = action === "approve" ? out.ranked_vendors.find((v) => v.vendor_id === out.recommended_vendor_id) : action === "alternate" ? out.ranked_vendors.find((v) => v.vendor_id === alt) : undefined;
    const res = await ws.decide({
      approvalId: approval?.id, subjectType: "vendor_selection", subjectId: data!.requirement_id, decision, comment,
      agentRunIds: runIds, payload: { recommended: out.recommended_vendor_id, selected: chosen?.vendor_id ?? null },
    });
    setAction(null);
    setComment("");
    if (chosen) {
      ws.setStage(data!.requirement_id, "purchase_order");
      const po = createPo(chosen);
      toast({ kind: "success", title: `${chosen.vendor_name} selected`, body: `PO draft ${po?.id} created and awaiting PO approval. ${res.auditLogged ? "Decision written to the audit log." : "API offline: decision stored locally only."}` });
      if (po) router.push(`/app/purchase-orders/${po.id}`);
    } else if (action === "rerun") {
      router.push(`/app/rfqs/new?request=${data!.requirement_id}`);
    } else {
      if (action === "reject_all") ws.setStage(data!.requirement_id, "rfq_sent");
      toast({ kind: "info", title: action === "clarify" ? "Clarification requested" : "All quotations rejected", body: res.auditLogged ? "Recorded in the audit log." : "Stored locally (API offline)." });
    }
  };

  return (
    <>
      <AgentRunStrip run={run} label="Recommendation Engine" />

      <Card className="mb-6 overflow-hidden">
        <div className="grid gap-0 md:grid-cols-[1.3fr_1fr]">
          <div className="p-6">
            <p className="text-[12px] font-medium uppercase tracking-wider text-brand-600">Agent recommendation · requires human approval</p>
            <h2 className="mt-2 text-2xl font-semibold tracking-tight text-ink-950">{out.recommended_vendor_name ?? "No eligible vendor"}</h2>
            <p className="mt-1 text-sm text-ink-500">{out.summary}</p>
            {out.recommended_vendor_id && (() => {
              const v = out.ranked_vendors.find((x) => x.vendor_id === out.recommended_vendor_id)!;
              return (
                <div className="mt-5 space-y-2">
                  <p className="text-sm font-medium text-ink-900">Why this vendor</p>
                  <ul className="space-y-1.5 text-sm text-ink-700">{v.reasons_for.map((r) => <li key={r} className="flex gap-2"><CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />{r}</li>)}</ul>
                  {v.reasons_against.length > 0 && <ul className="space-y-1.5 text-sm text-ink-700">{v.reasons_against.map((r) => <li key={r} className="flex gap-2"><XCircle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />{r}</li>)}</ul>}
                </div>
              );
            })()}
            {out.missing_information.length > 0 && (
              <Callout tone="warning" className="mt-5" title="Gaps the engine could not close">
                <ul className="list-disc pl-4">{out.missing_information.map((m) => <li key={m}>{m}</li>)}</ul>
              </Callout>
            )}
          </div>
          <div className="border-t border-line bg-canvas/60 p-6 md:border-l md:border-t-0">
            <p className="flex items-center gap-2 text-sm font-semibold"><UserCheck className="h-4 w-4" /> Decision</p>
            {decided ? (
              <div className="mt-3 space-y-1 text-sm">
                <Badge tone={approval!.status === "approved" ? "green" : approval!.status === "rejected" ? "red" : "amber"}>{humanize(approval!.status)}</Badge>
                <p className="text-ink-500">by {approval!.decidedBy} · {formatDate(approval!.decidedAt, true)}</p>
                {approval!.comment && <p className="text-ink-700">“{approval!.comment}”</p>}
              </div>
            ) : canDecide ? (
              <div className="mt-4 grid gap-2">
                <Button onClick={() => setAction("approve")} disabled={!out.recommended_vendor_id}><ThumbsUp className="h-4 w-4" /> Approve recommendation</Button>
                <Button variant="outline" onClick={() => { setAlt(eligible.find((v) => v.vendor_id !== out.recommended_vendor_id)?.vendor_id ?? ""); setAction("alternate"); }} disabled={eligible.length < 2}><Shuffle className="h-4 w-4" /> Select another eligible vendor</Button>
                <Button variant="outline" onClick={() => setAction("clarify")}><MessageSquare className="h-4 w-4" /> Request clarification</Button>
                <Button variant="outline" onClick={() => setAction("rerun")}><RotateCcw className="h-4 w-4" /> Initiate another RFQ round</Button>
                <Button variant="ghost" className="text-red-600 hover:bg-red-50" onClick={() => setAction("reject_all")}><Ban className="h-4 w-4" /> Reject all quotations</Button>
              </div>
            ) : (
              <p className="mt-3 text-sm text-ink-500">Only a Procurement Manager can approve vendor selection. You can review the evidence below.</p>
            )}
            <p className="mt-5 text-[11.5px] text-ink-400">Weights: {Object.entries((out.details.weights as Record<string, number>) ?? {}).map(([k, w]) => `${k} ${Math.round(w * 100)}%`).join(" · ")}. Ineligible vendors (failed technical gate) can&apos;t be recommended.</p>
          </div>
        </div>
      </Card>

      <div className="space-y-4">
        {out.ranked_vendors.map((v) => {
          const c = comp(v.vendor_id), q = qual(v.vendor_id), r = risk(v.vendor_id);
          return (
            <Card key={v.vendor_id} className={cn(!v.eligible && "opacity-80", v.vendor_id === out.recommended_vendor_id && "ring-2 ring-brand-500/30")}>
              <div className="grid gap-5 p-5 lg:grid-cols-[220px_1fr_1fr]">
                <div>
                  <div className="flex items-center gap-2">
                    <span className={cn("flex h-7 w-7 items-center justify-center rounded-full text-[13px] font-semibold", v.rank === 1 && v.eligible ? "bg-brand-600 text-white" : "bg-ink-900/[0.06] text-ink-700")}>{v.rank}</span>
                    {v.vendor_id === out.recommended_vendor_id && <Badge tone="brand"><Award className="h-3 w-3" />Recommended</Badge>}
                    {!v.eligible && <Badge tone="red">Ineligible</Badge>}
                  </div>
                  <p className="mt-2 font-semibold text-ink-950">{v.vendor_name}</p>
                  <p className="text-3xl font-semibold tabular tracking-tight text-ink-950">{v.overall_score.toFixed(1)}</p>
                  <p className="text-[12px] text-ink-500">overall assessment</p>
                  <p className="mt-2 text-sm">Evaluated cost: <b className="tabular">{formatMoney(v.comparable_total, v.currency ?? "INR")}</b>{bid(v.vendor_id) && !bid(v.vendor_id)!.comparable_total_known && <Badge tone="amber" className="ml-1">incomplete</Badge>}</p>
                </div>
                <div className="space-y-2.5 text-[13px]">
                  {([["Technical compliance", v.technical_score, c && <ComplianceBadge s={c.overall_status} />], ["Commercial", v.commercial_score, null], ["Delivery", v.delivery_score, r && <RiskBadge r={r.risk_category} />], ["Vendor qualification", v.qualification_score, q && <Badge tone={qualOutcome(q).tone}>{qualOutcome(q).label}</Badge>]] as const).map(([k, s, b]) => (
                    <div key={k}>
                      <div className="mb-1 flex items-center justify-between gap-2"><span className="text-ink-500">{k}</span><span className="flex items-center gap-2">{b}<span className="w-10 text-right font-medium tabular">{s.toFixed(0)}</span></span></div>
                      <Progress value={s} tone={s >= 80 ? "green" : s >= 50 ? "amber" : "red"} />
                    </div>
                  ))}
                </div>
                <div className="space-y-3 text-[13px]">
                  <div>
                    <p className="font-medium text-ink-900">Key advantages</p>
                    <ul className="mt-1 space-y-1">{v.reasons_for.length ? v.reasons_for.map((x) => <li key={x} className="flex gap-1.5 text-ink-700"><CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" />{x}</li>) : <li className="text-ink-400">None recorded</li>}</ul>
                  </div>
                  <div>
                    <p className="font-medium text-ink-900">Key disadvantages</p>
                    <ul className="mt-1 space-y-1">{v.reasons_against.length ? v.reasons_against.map((x) => <li key={x} className="flex gap-1.5 text-ink-700"><ThumbsDown className="mt-0.5 h-3.5 w-3.5 shrink-0 text-red-500" />{x}</li>) : <li className="text-ink-400">None recorded</li>}</ul>
                  </div>
                  <div><p className="mb-1 font-medium text-ink-900">Supporting evidence</p><EvidenceList items={[...v.evidence, ...(c?.parameters.flatMap((p) => p.evidence) ?? [])]} max={3} /></div>
                </div>
              </div>
            </Card>
          );
        })}
      </div>

      <Dialog
        open={!!action}
        onClose={() => setAction(null)}
        title={{ approve: "Approve recommendation", alternate: "Select another eligible vendor", clarify: "Request clarification", reject_all: "Reject all quotations", rerun: "Initiate another RFQ round" }[action ?? "approve"]}
        description="Your decision, name, role and the linked agent run IDs are written to the audit log."
        footer={<><Button variant="outline" onClick={() => setAction(null)}>Cancel</Button><Button variant={action === "reject_all" ? "danger" : "primary"} onClick={confirm} disabled={(action !== "approve" && !comment.trim()) || (action === "alternate" && !alt)}>Confirm</Button></>}
      >
        <div className="space-y-4">
          {action === "approve" && <Callout tone="info">Approving creates a purchase-order draft for <b>{out.recommended_vendor_name}</b>. The PO itself needs a separate approval before it can be issued.</Callout>}
          {action === "alternate" && (
            <Field label="Eligible vendor">
              <Select value={alt} onChange={(e) => setAlt(e.target.value)}>
                {eligible.filter((v) => v.vendor_id !== out.recommended_vendor_id).map((v) => <option key={v.vendor_id} value={v.vendor_id}>#{v.rank} {v.vendor_name} ({v.overall_score.toFixed(1)})</option>)}
              </Select>
            </Field>
          )}
          <Field label={action === "approve" ? "Comment (optional)" : "Justification (required)"}><Textarea value={comment} onChange={(e) => setComment(e.target.value)} /></Field>
        </div>
      </Dialog>
    </>
  );
}

export default function RecommendationsPage() {
  return (
    <>
      <PageHeader title="Recommendations" description="All specialist outputs combined into a ranked, explained recommendation. The final selection is always yours." actions={<RunAgainButton />} />
      <PipelineGate><Content /></PipelineGate>
    </>
  );
}
