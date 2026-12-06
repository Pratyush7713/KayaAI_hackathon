"use client";

import * as React from "react";
import Link from "next/link";
import { ArrowRight, Bot, CheckCircle2, Cpu, Info, Lock, ShieldAlert, User, XCircle, Clock, Hand } from "lucide-react";
import type {
  CopilotCandidate, CopilotCard, CopilotGate, CopilotMessage, CopilotRanked, CopilotRunRef, CopilotSession, EvidenceReference,
} from "@/lib/api/types";
import type { Answer } from "@/lib/assistant";
import { can, type Permission, type Role } from "@/lib/roles";
import { useAuth } from "@/lib/auth";
import { Badge, type Tone } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/form";
import { EvidenceList } from "@/components/app/evidence";
import { ConfidenceBadge, AgentStatusBadge } from "@/components/app/status";
import { cn, formatDate, formatMoney, formatMs, humanize } from "@/lib/utils";

/** Minimal, safe markdown: **bold** and paragraphs. */
export function Md({ text, className }: { text: string; className?: string }) {
  return (
    <div className={cn("space-y-2 text-sm leading-relaxed text-ink-900", className)}>
      {text.split(/\n{2,}/).map((p, i) => (
        <p key={i}>
          {p.split(/(\*\*[^*]+\*\*)/g).map((s, j) =>
            s.startsWith("**") && s.endsWith("**") ? <strong key={j} className="font-semibold">{s.slice(2, -2)}</strong> : <React.Fragment key={j}>{s}</React.Fragment>,
          )}
        </p>
      ))}
    </div>
  );
}

export function UserBubble({ m }: { m: CopilotMessage }) {
  return (
    <div className="flex justify-end gap-3">
      <div className="max-w-[80%]">
        <div className="rounded-2xl rounded-tr-md bg-ink-900 px-4 py-2.5 text-sm text-white">{m.text}</div>
        {m.author && <p className="mt-1 text-right text-[11px] text-ink-400">{m.author} · {formatDate(m.at, true)}</p>}
      </div>
      <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-ink-900/[0.06]"><User className="h-3.5 w-3.5 text-ink-500" /></div>
    </div>
  );
}

export function BotRow({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex gap-3">
      <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-brand-50"><Bot className="h-3.5 w-3.5 text-brand-600" /></div>
      <div className="min-w-0 flex-1 space-y-3">{children}</div>
    </div>
  );
}

function Notes({ notes }: { notes?: string[] }) {
  if (!notes?.length) return null;
  return <div className="space-y-1">{notes.map((n, i) => <p key={i} className="flex items-start gap-1.5 text-[12px] text-amber-700"><Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />{n}</p>)}</div>;
}

export function Runs({ runs }: { runs?: CopilotRunRef[] }) {
  if (!runs?.length) return null;
  return (
    <div className="flex flex-wrap gap-2">
      {runs.map((r) => (
        <span key={r.run_id} className="inline-flex items-center gap-1.5 rounded-lg border border-line px-2 py-1 text-[11.5px] text-ink-500" title={`${r.model ?? ""} · ${formatMs(r.duration_ms)}`}>
          <Cpu className="h-3 w-3" />{r.name}<AgentStatusBadge s={r.status as never} /><span className="font-mono">{r.run_id}</span>
        </span>
      ))}
    </div>
  );
}

function Shell({ children, className }: { children: React.ReactNode; className?: string }) {
  return <div className={cn("overflow-hidden rounded-xl border border-line bg-surface", className)}>{children}</div>;
}

const qualTone: Record<string, [Tone, string]> = {
  VERIFIED: ["green", "Verified"],
  MISSING_INFORMATION: ["amber", "Missing evidence"],
  NEEDS_HUMAN_REVIEW: ["amber", "Needs review"],
  FAILED_REQUIREMENT: ["red", "Failed"],
};

export function CardView({ card }: { card: CopilotCard }) {
  switch (card.type) {
    case "requirement": {
      const d = card.data as { product: string; category: string | null; quantity: number; unit: string; deadline_days: number; location: string; budget: number | null; certifications: string[]; specs: { parameter: string; value: string; unit: string | null; rule: string }[] };
      return (
        <>
          <Shell>
            <div className="grid gap-x-6 gap-y-2 p-4 text-[13px] sm:grid-cols-2">
              <Row k="Product" v={d.product} /><Row k="Category" v={d.category ?? <span className="text-amber-700">Not recognised</span>} />
              <Row k="Quantity" v={`${d.quantity} ${d.unit}`} /><Row k="Needed on site" v={`Within ${d.deadline_days} days`} />
              <Row k="Deliver to" v={d.location} /><Row k="Budget" v={d.budget ? formatMoney(d.budget) : "Not stated"} />
              <Row k="Certifications" v={d.certifications.length ? d.certifications.join(", ") : "None stated"} />
            </div>
            {d.specs.length > 0 && (
              <table className="w-full border-t border-line text-[12.5px]">
                <thead className="bg-canvas"><tr><th className="px-4 py-2 text-left font-medium text-ink-500">Parameter</th><th className="px-4 py-2 text-left font-medium text-ink-500">Required</th><th className="px-4 py-2 text-left font-medium text-ink-500">Rule</th></tr></thead>
                <tbody>{d.specs.map((s) => <tr key={s.parameter} className="border-t border-line"><td className="px-4 py-2 font-medium">{s.parameter}</td><td className="px-4 py-2 tabular">{s.value}{s.unit ? ` ${s.unit}` : ""}</td><td className="px-4 py-2 text-ink-500">{s.rule === "min" ? "Minimum" : "Exact"}</td></tr>)}</tbody>
              </table>
            )}
          </Shell>
          <p className="text-[11.5px] text-ink-400">Every value above comes from your messages. Nothing was filled in by guesswork.</p>
          <Notes notes={card.notes} />
        </>
      );
    }
    case "vendors": {
      const list = card.data as CopilotCandidate[];
      return (
        <>
          <Shell>
            <table className="w-full text-[12.5px]">
              <thead className="bg-canvas"><tr>{["Vendor", "Prequalification", "Product match", "Missing evidence"].map((h) => <th key={h} className="px-3 py-2 text-left font-medium text-ink-500">{h}</th>)}</tr></thead>
              <tbody>
                {list.map((c) => {
                  const [tone, label] = qualTone[c.status] ?? ["neutral", humanize(c.status)];
                  return (
                    <tr key={c.vendor_id} className="border-t border-line align-top">
                      <td className="px-3 py-2"><Link href={`/app/vendors/${c.vendor_id}`} className="font-medium hover:text-brand-600">{c.vendor_name}</Link><p className="text-[11px] text-ink-400">{c.eligible ? "Eligible to bid" : c.selectable ? "Can be invited with review" : "Can't be invited"}</p></td>
                      <td className="px-3 py-2"><Badge tone={tone} dot>{label}</Badge><p className="mt-0.5 text-[11px] text-ink-400 tabular">score {c.score.toFixed(0)}</p></td>
                      <td className="px-3 py-2">{c.product ? <span className="font-mono text-[11.5px]">{c.product}</span> : "—"}<p className="text-[11px] text-ink-500">{humanize(c.match_level)}</p>{c.shortfalls.map((s) => <p key={s} className="text-[11px] text-red-600">{s}</p>)}</td>
                      <td className="px-3 py-2 text-[11.5px] text-ink-500">{c.risk_flags.map((r) => <p key={r} className="text-red-600">{r}</p>)}{c.missing_evidence.length ? c.missing_evidence.map(humanize).join(", ") : "None"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </Shell>
          <Runs runs={card.runs} />
          {card.evidence && card.evidence.length > 0 && <EvidenceList items={card.evidence} max={2} />}
        </>
      );
    }
    case "rfq": {
      const r = card.data as { id: string; vendors: { vendorId: string; vendorName: string }[]; deadline: string; deliveryRequirements: string };
      return (
        <Shell className="p-4 text-[13px]">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="font-semibold">{r.id}</p>
            <Link href={`/app/rfqs/${r.id}`} className="inline-flex items-center gap-1 text-[12.5px] font-medium text-brand-600">Open RFQ<ArrowRight className="h-3 w-3" /></Link>
          </div>
          <p className="mt-1 text-ink-500">{r.deliveryRequirements} · responses due {formatDate(r.deadline)}</p>
          <div className="mt-2 flex flex-wrap gap-1.5">{r.vendors.map((v) => <Badge key={v.vendorId} tone="blue">{v.vendorName}</Badge>)}</div>
        </Shell>
      );
    }
    case "analysis": {
      const a = card.data as { ranked: CopilotRanked[]; recommended_vendor_id: string | null };
      return (
        <>
          <Shell>
            <table className="w-full text-[12.5px]">
              <thead className="bg-canvas"><tr>{["#", "Vendor", "Eligible", "Score", "Comparable total", "Delivery", "Quote source"].map((h) => <th key={h} className="px-3 py-2 text-left font-medium text-ink-500">{h}</th>)}</tr></thead>
              <tbody>
                {a.ranked.map((r) => (
                  <React.Fragment key={r.vendor_id}>
                    <tr className={cn("border-t border-line", r.vendor_id === a.recommended_vendor_id && "bg-brand-50/40")}>
                      <td className="px-3 py-2 tabular text-ink-500">{r.rank}</td>
                      <td className="px-3 py-2 font-medium">{r.vendor_name}{r.vendor_id === a.recommended_vendor_id && <Badge tone="brand" className="ml-2">Recommended</Badge>}</td>
                      <td className="px-3 py-2">{r.eligible ? <CheckCircle2 className="h-4 w-4 text-green-600" /> : <XCircle className="h-4 w-4 text-red-500" />}</td>
                      <td className="px-3 py-2 tabular">{r.score.toFixed(0)}</td>
                      <td className="px-3 py-2 tabular">{r.comparable_total != null ? formatMoney(r.comparable_total) : "—"}{!r.total_known && <p className="text-[11px] text-amber-700">Incomplete: {r.unknown_costs.map(humanize).join(", ") || "unknown costs"}</p>}</td>
                      <td className="px-3 py-2 tabular">{r.delivery_days != null ? `${r.delivery_days} d` : "—"}</td>
                      <td className="px-3 py-2 text-[11.5px] text-ink-500">{r.source ?? "—"}</td>
                    </tr>
                    {r.reasons_against.length > 0 && (
                      <tr className="text-[11.5px]"><td /><td colSpan={6} className="px-3 pb-2 text-red-600">{r.reasons_against.slice(0, 3).join(" · ")}</td></tr>
                    )}
                  </React.Fragment>
                ))}
              </tbody>
            </table>
          </Shell>
          <Notes notes={card.notes} />
          <Runs runs={card.runs} />
          {card.evidence && card.evidence.length > 0 && <div><p className="mb-1 text-[12px] font-medium text-ink-500">Sources</p><EvidenceList items={card.evidence as EvidenceReference[]} max={4} /></div>}
          <div className="flex flex-wrap gap-2">
            {[["Bid comparison", "/app/bid-comparison"], ["Spec compliance", "/app/compliance"], ["Delivery risk", "/app/delivery-risk"], ["Vendor qualification", "/app/qualification"]].map(([l, h]) => (
              <Link key={h} href={h} className="inline-flex items-center gap-1 rounded-lg bg-brand-50 px-2.5 py-1 text-[12.5px] font-medium text-brand-700 hover:bg-brand-100">{l}<ArrowRight className="h-3 w-3" /></Link>
            ))}
          </div>
        </>
      );
    }
    case "po": {
      const p = card.data as { id: string; vendorName: string; model?: string; quantity: number; unit: string; unitPrice: number; taxRatePct: number; freight: number; total: number; paymentTerms: string; warranty: string; expectedDelivery: string; deliveryLocation: string };
      return (
        <>
          <Shell className="p-4 text-[13px]">
            <div className="flex items-center justify-between"><p className="font-semibold">{p.id} <Badge tone="amber" className="ml-1">Draft, pending approval</Badge></p><Link href={`/app/purchase-orders/${p.id}`} className="inline-flex items-center gap-1 text-[12.5px] font-medium text-brand-600">Open PO<ArrowRight className="h-3 w-3" /></Link></div>
            <div className="mt-3 grid gap-x-6 gap-y-1.5 sm:grid-cols-2">
              <Row k="Vendor" v={p.vendorName} /><Row k="Model" v={p.model ?? "—"} />
              <Row k="Quantity × unit price" v={`${p.quantity} ${p.unit} × ${formatMoney(p.unitPrice)}`} /><Row k="GST" v={`${p.taxRatePct}%`} />
              <Row k="Freight" v={formatMoney(p.freight)} /><Row k="Total" v={<span className="font-semibold">{formatMoney(p.total)}</span>} />
              <Row k="Payment" v={p.paymentTerms} /><Row k="Warranty" v={p.warranty} />
              <Row k="Deliver to" v={p.deliveryLocation} /><Row k="Expected" v={formatDate(p.expectedDelivery)} />
            </div>
          </Shell>
          <Notes notes={card.notes} />
        </>
      );
    }
    case "done": {
      const d = card.data as { po_id: string; request_id: string; rfq_id: string };
      return (
        <div className="flex flex-wrap gap-2">
          {[["Purchase order", `/app/purchase-orders/${d.po_id}`], ["Delivery tracking", "/app/deliveries"], ["RFQ", `/app/rfqs/${d.rfq_id}`]].map(([l, h]) => (
            <Link key={h} href={h} className="inline-flex items-center gap-1 rounded-lg bg-brand-50 px-2.5 py-1 text-[12.5px] font-medium text-brand-700 hover:bg-brand-100">{l}<ArrowRight className="h-3 w-3" /></Link>
          ))}
        </div>
      );
    }
    case "runs":
      return <Runs runs={card.data as CopilotRunRef[]} />;
    case "answer":
      return <AnswerBody a={card.data as Answer} />;
    default:
      return null;
  }
}

function Row({ k, v }: { k: string; v: React.ReactNode }) {
  return <div className="flex justify-between gap-3 border-b border-line/60 py-1 last:border-0"><span className="text-ink-500">{k}</span><span className="text-right font-medium text-ink-900">{v}</span></div>;
}

/** An approval the copilot is waiting for. Nothing past this point happens without it. */
export function GateCard({ g, session, onDecide, busy }: {
  g: CopilotGate;
  session: CopilotSession;
  onDecide: (decision: "approve" | "reject", data?: Record<string, unknown>) => void;
  busy: boolean;
}) {
  const { user } = useAuth();
  const allowed = can(user?.role as Role, g.permission as Permission);
  const pending = g.status === "pending";
  const [vendors, setVendors] = React.useState<string[]>(g.data.vendor_ids ?? []);
  const [award, setAward] = React.useState<string>(g.data.vendor_id ?? "");

  if (g.status === "superseded") {
    return <p className="text-[12px] text-ink-400 line-through">{g.title}: replaced by a newer question</p>;
  }
  const data = g.type === "send_rfq" ? { vendor_ids: vendors } : g.type === "approve_award" ? { vendor_id: award } : undefined;

  return (
    <div className={cn("rounded-xl border-2 p-4", pending ? (g.irreversible ? "border-amber-300 bg-amber-50/40" : "border-brand-200 bg-brand-50/30") : "border-line bg-surface")}>
      <div className="flex flex-wrap items-center gap-2">
        <Hand className={cn("h-4 w-4", pending ? "text-brand-600" : "text-ink-400")} />
        <p className="text-[13px] font-semibold uppercase tracking-wide text-ink-700">Your approval needed · {g.title}</p>
        {g.irreversible && <Badge tone="amber"><Lock className="mr-1 h-3 w-3" />Can&apos;t be undone</Badge>}
      </div>
      <Md text={g.question} className="mt-2" />
      <p className="mt-1 text-[12px] text-ink-500">{g.why}</p>

      {g.type === "send_rfq" && (
        <div className="mt-3 space-y-1.5 rounded-lg border border-line bg-surface p-3">
          {session.candidates.map((c) => (
            <div key={c.vendor_id} className={cn("flex items-center justify-between gap-3", !c.selectable && "opacity-50")}>
              {c.selectable ? (
                <Checkbox checked={vendors.includes(c.vendor_id)} onChange={(v) => pending && setVendors((s) => (v ? [...s, c.vendor_id] : s.filter((x) => x !== c.vendor_id)))} label={c.vendor_name} />
              ) : (
                <span className="inline-flex items-center gap-2 text-sm text-ink-500"><XCircle className="h-4 w-4 text-red-500" />{c.vendor_name}</span>
              )}
              <span className="text-[11.5px] text-ink-500">{c.eligible ? "Eligible" : c.selectable ? "Missing evidence: your call" : "Failed prequalification"}</span>
            </div>
          ))}
        </div>
      )}
      {g.type === "approve_award" && g.data.alternatives && g.data.alternatives.length > 1 && (
        <div className="mt-3 space-y-1.5 rounded-lg border border-line bg-surface p-3">
          <p className="text-[12px] text-ink-500">Award to (eligible vendors only):</p>
          {g.data.alternatives.map((a) => (
            <label key={a.vendor_id} className="flex cursor-pointer items-center gap-2 text-sm">
              <input type="radio" name={`award-${g.id}`} checked={award === a.vendor_id} disabled={!pending} onChange={() => setAward(a.vendor_id)} className="accent-brand-600" />
              {a.vendor_name}{a.vendor_id === g.data.vendor_id && <Badge tone="brand">Recommended</Badge>}
            </label>
          ))}
        </div>
      )}

      {pending ? (
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <Button onClick={() => onDecide("approve", data)} loading={busy} disabled={!allowed || (g.type === "send_rfq" && vendors.length === 0)}>
            <CheckCircle2 className="h-4 w-4" />{g.approve_label}
          </Button>
          <Button variant="outline" onClick={() => onDecide("reject")} disabled={!allowed || busy}>{g.reject_label}</Button>
          {!allowed && <span className="inline-flex items-center gap-1 text-[12px] text-amber-700"><ShieldAlert className="h-3.5 w-3.5" />Waiting for a Procurement Manager. Your role can&apos;t approve this.</span>}
        </div>
      ) : (
        <p className={cn("mt-3 inline-flex items-center gap-1.5 text-[12.5px] font-medium", g.status === "approved" ? "text-green-700" : "text-ink-500")}>
          {g.status === "approved" ? <CheckCircle2 className="h-4 w-4" /> : <XCircle className="h-4 w-4" />}
          {g.status === "approved" ? "Approved" : "Declined"} by {g.decided_by} · {g.decided_at && formatDate(g.decided_at, true)}{g.via === "chat" ? " · replied in chat" : ""} · recorded in audit log
        </p>
      )}
    </div>
  );
}

/** "Close bidding" panel shown while the RFQ is out. */
export function BiddingPanel({ session, portalCount, onClose, busy }: {
  session: CopilotSession;
  portalCount: number;
  onClose: (useRecorded: boolean) => void;
  busy: boolean;
}) {
  const { user } = useAuth();
  const [useRecorded, setUseRecorded] = React.useState(portalCount === 0 && session.recorded_samples.length > 0);
  const allowed = can(user?.role as Role, "rfq:manage");
  return (
    <div className="rounded-xl border border-line bg-surface p-4">
      <p className="flex items-center gap-2 text-[13px] font-semibold"><Clock className="h-4 w-4 text-ink-400" />Waiting for quotations on {session.rfq?.id}</p>
      <p className="mt-1 text-[13px] text-ink-500">
        <span className="font-medium text-ink-900">{portalCount}</span> received through the supplier portal so far. Vendors answer by signing in to the portal.
      </p>
      {session.recorded_samples.length > 0 && (
        <div className="mt-3 rounded-lg bg-canvas p-3">
          <Checkbox checked={useRecorded} onChange={setUseRecorded} label={`Include recorded sample responses for ${session.recorded_samples.length} invited vendor(s) (demo)`} />
          <p className="mt-1 pl-6 text-[11.5px] text-ink-500">From the synthetic dataset, each with its quotation document and datasheet. Portal quotes take priority. Every result is labelled with its source.</p>
        </div>
      )}
      <div className="mt-3 flex items-center gap-2">
        <Button onClick={() => onClose(useRecorded)} loading={busy} disabled={!allowed || (portalCount === 0 && !useRecorded)}>Close bidding and analyse</Button>
        {!allowed && <span className="text-[12px] text-amber-700">Only a Procurement Manager can close bidding.</span>}
      </div>
    </div>
  );
}

/** Q&A answer built from the agents' cited outputs. */
export function AnswerBody({ a }: { a: Answer }) {
  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone="brand">{humanize(a.intent)}</Badge>
        {a.confidence && <ConfidenceBadge c={a.confidence} />}
      </div>
      <p className="text-sm leading-relaxed text-ink-900">{a.text}</p>
      {a.table && a.table.rows.length > 0 && (
        <div className="overflow-x-auto rounded-xl border border-line">
          <table className="w-full text-[12.5px]">
            <thead className="bg-canvas"><tr>{a.table.columns.map((c) => <th key={c} className="px-3 py-2 text-left font-medium text-ink-500">{c}</th>)}</tr></thead>
            <tbody>{a.table.rows.map((r, i) => <tr key={i} className="border-t border-line">{r.map((c, j) => <td key={j} className={cn("px-3 py-2", j === 0 && "font-medium")}>{c ?? "—"}</td>)}</tr>)}</tbody>
          </table>
        </div>
      )}
      {a.bullets && a.bullets.length > 0 && <ul className="list-disc space-y-0.5 pl-5 text-[13px] text-ink-700">{a.bullets.map((b, i) => <li key={i}>{b}</li>)}</ul>}
      {a.limitations?.map((l, i) => <p key={i} className="flex items-start gap-1.5 text-[12px] text-amber-700"><Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />{l}</p>)}
      {a.evidence.length > 0 && <div><p className="mb-1 text-[12px] font-medium text-ink-500">Sources</p><EvidenceList items={a.evidence} max={4} /></div>}
      {a.agents.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {a.agents.map((g) => (
            <span key={g.name + g.run_id} className="inline-flex items-center gap-1.5 rounded-lg border border-line px-2 py-1 text-[11.5px] text-ink-500">
              <Cpu className="h-3 w-3" />{g.name}<AgentStatusBadge s={g.status as never} />{g.run_id && <span className="font-mono">{g.run_id}</span>}
            </span>
          ))}
        </div>
      )}
      {a.actions.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {a.actions.map((x) => <Link key={x.href} href={x.href} className="inline-flex items-center gap-1 rounded-lg bg-brand-50 px-2.5 py-1 text-[12.5px] font-medium text-brand-700 hover:bg-brand-100">{x.label}<ArrowRight className="h-3 w-3" /></Link>)}
        </div>
      )}
    </>
  );
}

const STEPS: { key: string; label: string; gate?: string }[] = [
  { key: "requirement", label: "Understand requirement" },
  { key: "confirm_requirement", label: "You confirm requirement", gate: "confirm_requirement" },
  { key: "vendors", label: "Find & prequalify vendors" },
  { key: "send_rfq", label: "You approve RFQ sending", gate: "send_rfq" },
  { key: "quotes", label: "Collect quotations" },
  { key: "analysis", label: "Level bids, check specs, assess risk" },
  { key: "approve_award", label: "You approve the award", gate: "approve_award" },
  { key: "issue_po", label: "You approve issuing the PO", gate: "issue_po" },
];

export function Progress({ s }: { s: CopilotSession | null }) {
  const order = ["intake", "confirm_requirement", "select_vendors", "awaiting_quotes", "award", "issue_po", "done"];
  const idx = s ? order.indexOf(s.stage) : -1;
  const approved = (t: string) => !!s && Object.values(s.gates).some((g) => g.type === t && g.status === "approved");
  const pendingGate = s ? Object.values(s.gates).find((g) => g.status === "pending")?.type : undefined;
  const done = (k: string) => {
    if (!s) return false;
    switch (k) {
      case "requirement": return idx >= 1 || approved("confirm_requirement");
      case "vendors": return s.candidates.length > 0;
      case "quotes": case "analysis": return !!s.analysis;
      default: return approved(k);
    }
  };
  return (
    <ol className="space-y-2.5">
      {STEPS.map((st) => {
        const ok = done(st.key);
        const waiting = st.gate && pendingGate === st.gate;
        return (
          <li key={st.key} className="flex items-center gap-2.5 text-[13px]">
            <span className={cn("flex h-5 w-5 shrink-0 items-center justify-center rounded-full border text-[10px]",
              ok ? "border-green-600 bg-green-600 text-white" : waiting ? "border-brand-600 bg-brand-50 text-brand-700" : "border-line-strong text-ink-400")}>
              {ok ? "✓" : st.gate ? <Hand className="h-2.5 w-2.5" /> : ""}
            </span>
            <span className={cn(ok ? "text-ink-900" : waiting ? "font-medium text-brand-700" : "text-ink-500", st.gate && "")}>{st.label}</span>
            {waiting && <Badge tone="brand">Waiting for you</Badge>}
          </li>
        );
      })}
    </ol>
  );
}
