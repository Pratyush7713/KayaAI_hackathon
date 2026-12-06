"use client";

import * as React from "react";
import Link from "next/link";
import { Users, Send, CheckCircle2, XCircle, Lock, ChevronDown, ChevronRight, MapPin, CalendarDays, Package, Truck, MessagesSquare, Split, Globe, ExternalLink, Phone } from "lucide-react";
import {
  kaya, inr, inrShort, num, d, specText,
  type Card, type Gate, type Candidate, type Requirement, type Rfq, type Plan, type Order, type VendorRow, type Inquiry, type TrustCard, type Thread,
  type OnlineVendorRow,
  type ExcludedListing,
  type ReferralAskData,
  type ReferralsData,
  type SourcingChoiceData,
  type Attachment,
} from "@/lib/kaya";
import { useLive } from "@/lib/live";
import { Textarea } from "@/components/ui/form";
import { canApprove } from "@/lib/roles";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Callout, Skeleton } from "@/components/ui/misc";
import { ThreadTag, TrustTag, OrderTag, Stars } from "./tags";
import { TrustPanel, TrustFactorsPanel, SimChat } from "./trust";
import { VendorDrawer } from "./vendor-drawer";
import { PhotoStrip } from "./photos";
import { cn } from "@/lib/utils";

export function ChatCard({ card, gate, inquiryId }: { card: Card; gate: Gate | null; inquiryId: string | null }) {
  switch (card.type) {
    case "shortlist":
      return <ShortlistCard {...(card.data as { requirement: Requirement; rfq: Rfq; candidates: Candidate[] })} gate={gate} />;
    case "rfq_sent":
      return <RfqSentCard data={card.data as { rfq_id: string; vendors: string[]; response_due: string }} />;
    case "plan":
      return <PlanCard plan={card.data as Plan} gate={gate} inquiryId={inquiryId} />;
    case "status":
      return <StatusCard inquiryId={(card.data as { inquiry_id: string }).inquiry_id} />;
    case "trust":
      return <Shell><TrustPanel card={card.data as TrustCard} compact /></Shell>;
    case "trust_table":
      return <TrustTable rows={card.data as TrustTableRow[]} />;
    case "orders":
    case "delivery":
      return <OrdersCard orders={card.data as Order[]} />;
    case "thread":
      return <ThreadCard t={card.data as Thread} />;
    case "online_search":
      return <OnlineSearchCard data={card.data as OnlineSearchData} gate={gate} />;
    case "sourcing_choice":
      return <SourcingChoiceCard data={card.data as SourcingChoiceData} gate={gate} />;
    case "referral_ask":
      return <ReferralAskCard data={card.data as ReferralAskData} gate={gate} />;
    case "referrals":
      return <ReferralsCard data={card.data as ReferralsData} />;
    case "link": {
      const l = card.data as { href: string; label: string };
      return (
        <Link href={l.href} className="mt-2 inline-flex items-center gap-1.5 rounded-lg bg-brand-600 px-3 py-1.5 text-[13px] font-medium text-white hover:bg-brand-700">
          {l.label} <ExternalLink className="h-3.5 w-3.5" />
        </Link>
      );
    }
    case "vendor_message":
      return <VendorMessageCard data={card.data as VendorMessageData} gate={gate} />;
    case "online_vendors":
      return <OnlineVendorsCard data={card.data as { rows: OnlineVendorRow[]; searched: string[]; item: string; city: string; excluded?: ExcludedListing[] }} />;
    default:
      return null;
  }
}

function Shell({ children, className }: { children: React.ReactNode; className?: string }) {
  return <div className={cn("mt-2 rounded-xl border border-line bg-surface p-3.5 shadow-[var(--shadow-card)]", className)}>{children}</div>;
}

// ── a message to a vendor (complaint or anything else), drafted for the user to check ─────────────
type VendorMessageData = {
  kind: "complaint" | "message"; vendor_id: string; vendor_name: string; order_id: string | null; draft: string; drafted_by: string;
  facts: Record<string, string>; vendor_reported_damage?: number;
  claim?: { id: string; issue: string; qty: number; remedy: string | null; amount: number };
  attachments?: Attachment[];
};

function VendorMessageCard({ data, gate }: { data: VendorMessageData; gate: Gate | null }) {
  const { decide } = useLive();
  const pending = gate?.status === "pending";
  const sent = (gate?.data as { sent_text?: string } | undefined)?.sent_text;
  const [text, setText] = React.useState(sent ?? data.draft);
  return (
    <Shell>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-[13px] font-semibold">
          {data.kind === "complaint" ? "Complaint" : "Message"} to <Link href={`/app/vendors/${data.vendor_id}`} className="hover:text-brand-700">{data.vendor_name}</Link>
          {data.order_id && <span className="font-normal text-ink-500"> · {data.order_id}</span>}
        </p>
        <Badge>{`drafted by ${data.drafted_by}`}</Badge>
      </div>
      {data.claim && (
        <div className="mt-2 grid grid-cols-2 gap-2 text-[12px] sm:grid-cols-4">
          <div className="rounded-md bg-canvas px-2 py-1.5"><p className="text-ink-500">Claim</p><p className="font-medium">{data.claim.id}</p></div>
          <div className="rounded-md bg-canvas px-2 py-1.5"><p className="text-ink-500">Units affected</p><p className="font-medium">{num(data.claim.qty)} · {data.claim.issue.replace("_", " ")}</p></div>
          <div className="rounded-md bg-canvas px-2 py-1.5"><p className="text-ink-500">Asking for</p><p className="font-medium">{data.claim.remedy ? data.claim.remedy.replace("_", " ") : "refund or replacement"}</p></div>
          <div className="rounded-md bg-canvas px-2 py-1.5"><p className="text-ink-500">Value incl. GST</p><p className="font-medium">{inr(data.claim.amount)}</p></div>
        </div>
      )}
      <Textarea className="mt-2 text-[13px]" rows={8} value={text} onChange={(e) => setText(e.target.value)} disabled={!pending} aria-label="Message to the vendor" />
      {(data.attachments?.length ?? 0) > 0 && (
        <div className="mt-2">
          <p className="text-[12px] font-medium text-ink-600">{data.attachments!.length} photo{data.attachments!.length > 1 ? "s" : ""} attached{data.kind === "complaint" ? " as evidence" : ""}</p>
          <PhotoStrip items={data.attachments} />
        </div>
      )}
      <p className="mt-1 text-[11px] text-ink-400">Every number in the draft is checked against the order before it&apos;s shown. The vendor is a simulated agent; no real business is contacted.</p>
      {gate && <GateBar gate={gate} approveDisabled={text.trim().length < 10} onApprove={() => decide(gate.id, "approve", { text })} />}
    </Shell>
  );
}

// ── approval controls ─────────────────────────────────────────────────────
function GateBar({ gate, onApprove, approveDisabled, extra }: { gate: Gate; onApprove: () => void; approveDisabled?: boolean; extra?: React.ReactNode }) {
  const { decide, actor, busy } = useLive();
  if (gate.status !== "pending")
    return (
      <div className={cn("mt-3 flex items-center gap-2 rounded-lg px-3 py-2 text-[12.5px]", gate.status === "approved" ? "bg-emerald-50 text-emerald-800" : "bg-canvas text-ink-600")}>
        {gate.status === "approved" ? <CheckCircle2 className="h-4 w-4" /> : <XCircle className="h-4 w-4" />}
        {gate.status === "superseded" ? "Replaced by a newer request below" : <>{gate.status === "approved" ? "Approved" : "Declined"} by {gate.decided_by} · {d(gate.decided_at, true)}{gate.via === "chat" && " (in chat)"}</>}
      </div>
    );
  const allowed = canApprove(actor?.role);
  return (
    <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50/60 px-3 py-2.5">
      <p className="flex items-center gap-1.5 text-[12.5px] font-medium text-amber-900">
        <Lock className="h-3.5 w-3.5" /> Needs your approval: {gate.why}
      </p>
      {extra}
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <Button size="sm" onClick={onApprove} loading={busy} disabled={!allowed || approveDisabled} data-testid={`approve-${gate.type}`}>
          {gate.type === "send_rfq" ? <Send className="h-3.5 w-3.5" /> : gate.type === "online_search" ? <Globe className="h-3.5 w-3.5" /> : <CheckCircle2 className="h-3.5 w-3.5" />} {gate.approve}
        </Button>
        <Button size="sm" variant="outline" disabled={!allowed || busy} onClick={() => decide(gate.id, "reject")}>{gate.reject}</Button>
        {!allowed ? (
          <span className="text-[12px] text-ink-500">Only a Procurement Manager can approve this.</span>
        ) : (
          <span className="text-[12px] text-ink-500">Or reply “yes” / “no” in the chat.</span>
        )}
      </div>
    </div>
  );
}

// ── shortlist + RFQ ───────────────────────────────────────────────────────
function ShortlistCard({ requirement: r, rfq, candidates, gate }: { requirement: Requirement; rfq: Rfq | null; candidates: Candidate[]; gate: Gate | null }) {
  const { decide } = useLive();
  const initial = gate?.data.vendor_ids ?? candidates.filter((c) => c.recommended).map((c) => c.vendor_id);
  const [sel, setSel] = React.useState<string[]>(initial);
  const [showAll, setShowAll] = React.useState(!candidates.some((c) => c.recommended));
  const [showRfq, setShowRfq] = React.useState(true);
  const pending = gate?.status === "pending";
  const rec = candidates.filter((c) => c.recommended);
  const others = candidates.filter((c) => !c.recommended);
  const toggle = (id: string) => setSel((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));
  const shown = showAll ? [...rec, ...others] : rec;
  return (
    <Shell>
      <div className="grid gap-2 sm:grid-cols-4">
        <Fact icon={<Package className="h-3.5 w-3.5" />} k="Item" v={<>{num(r.quantity)} × {r.label}<br /><span className="text-ink-500">{r.spec_text}</span></>} />
        <Fact icon={<CalendarDays className="h-3.5 w-3.5" />} k="Needed on site by" v={d(r.required_by)} />
        <Fact icon={<MapPin className="h-3.5 w-3.5" />} k="Deliver to" v={r.destination.project_name
          ? <>{r.destination.project_id ? <Link href={`/app/projects/${r.destination.project_id}`} className="hover:text-brand-700">{r.destination.project_name}</Link> : r.destination.project_name}<br /><span className="text-ink-500">{r.destination.address}</span></>
          : `${r.destination.city}, ${r.destination.state}`} />
        <Fact icon={<Send className="h-3.5 w-3.5" />} k="Quotes due" v={rfq ? d(rfq.response_due) : "—"} />
      </div>
      {r.assumptions.length > 0 && <p className="mt-2 text-[12px] text-amber-800">Assumption: {r.assumptions.join(" ")}</p>}

      <div className="mt-3 overflow-x-auto rounded-lg border border-line">
        <table className="w-full min-w-[720px] text-[12.5px]">
          <thead className="bg-canvas text-left text-ink-500">
            <tr>
              <th className="w-8 px-2 py-1.5" />
              <th className="px-2 py-1.5 font-medium">Vendor</th>
              <th className="px-2 py-1.5 font-medium">Trust</th>
              <th className="px-2 py-1.5 text-right font-medium" title="Dispatch plus transit to site. Stock is only known once the vendor replies to the RFQ.">Lead time</th>
              <th className="px-2 py-1.5 text-right font-medium">List price</th>
              <th className="px-2 py-1.5 text-right font-medium">Est. freight</th>
              <th className="px-2 py-1.5 text-right font-medium">Est. landed / unit</th>
              <th className="px-2 py-1.5 font-medium">Product offered</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {shown.map((c) => (
              <tr key={c.vendor_id} className={cn(!c.selectable && "opacity-60", sel.includes(c.vendor_id) && "bg-brand-50/40")}>
                <td className="px-2 py-1.5 text-center">
                  <input type="checkbox" aria-label={`Select ${c.vendor_name}`} disabled={!pending || !c.selectable} checked={sel.includes(c.vendor_id)} onChange={() => toggle(c.vendor_id)} className="h-3.5 w-3.5 accent-[var(--color-brand-600)]" />
                </td>
                <td className="px-2 py-1.5">
                  <Link href={`/app/vendors/${c.vendor_id}`} className="font-medium text-ink-900 hover:text-brand-700">{c.vendor_name}</Link>
                  {c.online && <span title={`Real business found via ${c.online.found_via}; represented by a simulated agent`}><Badge tone="brand" className="ml-1"><Globe className="mr-0.5 inline h-3 w-3" />online</Badge></span>}
                  {c.online?.referred_by && c.online.referred_by.length > 0 && <span title={`Recommended by ${c.online.referred_by.join(", ")} (simulated conversation)`}><Badge tone="violet" className="ml-1">referred</Badge></span>}
                  {c.online?.unconfirmed_from && <span title={`Saved from an earlier search for ${c.online.unconfirmed_from}; the RFQ will ask whether they stock this`}><Badge tone="amber" className="ml-1">unconfirmed</Badge></span>}
                  <p className="text-[11.5px] text-ink-500">{c.type} · {c.city} · {num(c.distance_km)} km · {c.transit_days} d transit</p>
                  {c.excluded_reason && <p className="text-[11.5px] text-red-600">{c.excluded_reason}</p>}
                </td>
                <td className="px-2 py-1.5">
                  <TrustTag t={c.trust.level} score={c.trust.score} />
                  <div className="mt-0.5 text-[11px]">
                    {c.trust.vendor_rating != null ? <span title={`Vendor rating from ${c.trust.rating_basis}${c.trust.review_rating != null ? `; review text alone ${c.trust.review_rating.toFixed(1)}` : ""}${c.trust.avg_rating != null ? `; stars given ${c.trust.avg_rating.toFixed(1)}` : ""}`}><Stars r={c.trust.vendor_rating} />{c.trust.review_count === 0 && <span className="ml-1 text-ink-400">no reviews</span>}</span>
                      : <Stars r={c.trust.avg_rating} />}
                  </div>
                </td>
                <td className="px-2 py-1.5 text-right tabular" title="Stock is only known once the vendor replies">{c.lead_days != null ? `${c.lead_days} d` : "—"}{c.size && <p className="text-[10.5px] text-ink-400">{c.size} firm</p>}</td>
                <td className="px-2 py-1.5 text-right tabular">{inr(c.list_price, true)}{c.online && <p className="text-[10.5px] text-ink-400">{c.online.price_real ? "from their site" : "simulated"}</p>}</td>
                <td className="px-2 py-1.5 text-right tabular">{inr(c.freight_estimate)}</td>
                <td className="px-2 py-1.5 text-right font-medium tabular">{inr(c.landed_per_unit, true)}</td>
                <td className="px-2 py-1.5 text-ink-600">{c.online ? "to your spec (unverified)" : specText(c.specs) || c.product}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {others.length > 0 && (
        <button onClick={() => setShowAll((s) => !s)} className="mt-1.5 flex items-center gap-1 text-[12px] font-medium text-brand-700 hover:underline">
          {showAll ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
          {showAll ? "Show recommended only" : `Show ${others.length} other matching vendors (incl. excluded, with reasons)`}
        </button>
      )}

      {rfq && <div className="mt-3 rounded-lg border border-line">
        <button onClick={() => setShowRfq((s) => !s)} className="flex w-full items-center justify-between px-3 py-2 text-left">
          <span className="text-[13px] font-semibold">RFQ {rfq.id}: please verify before it goes out</span>
          {showRfq ? <ChevronDown className="h-4 w-4 text-ink-400" /> : <ChevronRight className="h-4 w-4 text-ink-400" />}
        </button>
        {showRfq && (
          <div className="border-t border-line px-3 py-2.5 text-[12.5px] text-ink-700" data-testid="rfq-preview">
            <div className="grid gap-x-6 gap-y-1 sm:grid-cols-2">
              <p><span className="text-ink-500">From:</span> {rfq.issued_by}</p>
              <p><span className="text-ink-500">Item:</span> {rfq.item} ({rfq.spec_text})</p>
              <p><span className="text-ink-500">Quantity:</span> {num(rfq.quantity)} {rfq.unit}</p>
              <p><span className="text-ink-500">Deliver to:</span> {rfq.deliver_to} by {d(rfq.required_by)}</p>
              <p><span className="text-ink-500">Respond by:</span> {d(rfq.response_due)}</p>
              <p><span className="text-ink-500">Budget:</span> {rfq.budget_internal ? `${inr(rfq.budget_internal)} (internal, not shared with vendors)` : "not stated"}</p>
            </div>
            <p className="mt-2 text-ink-500">Terms sent to vendors:</p>
            {rfq.site_receiving && <p className="mt-1"><span className="text-ink-500">Site receiving:</span> {rfq.site_receiving}</p>}
            <ol className="mt-0.5 list-decimal space-y-0.5 pl-5">{rfq.terms.map((t) => <li key={t}>{t}</li>)}</ol>
          </div>
        )}
      </div>}
      {!rfq && <p className="mt-3 rounded-lg bg-canvas px-3 py-2 text-[12.5px] text-ink-600">No RFQ drafted: no vendor can deliver by the date. Give a later deadline in the chat.</p>}

      {gate && (
        <GateBar
          gate={gate}
          approveDisabled={sel.length === 0}
          onApprove={() => decide(gate.id, "approve", { vendor_ids: sel })}
          extra={pending && <p className="mt-1 text-[12px] text-ink-600">{sel.length} vendor{sel.length !== 1 && "s"} selected. Untick any you don&apos;t want; tick others to add them.</p>}
        />
      )}
    </Shell>
  );
}

// ── online discovery ──────────────────────────────────────────────────────
type OnlineSearchData = { item: string; city: string; sources: string[]; sent: string[]; reason: "none" | "more"; variants: string[] };

function OnlineSearchCard({ data, gate }: { data: OnlineSearchData; gate: Gate | null }) {
  const { decide, send, busy } = useLive();
  return (
    <Shell>
      <p className="flex items-center gap-1.5 text-[13px] font-semibold"><Globe className="h-4 w-4 text-brand-600" /> Search online for {data.item} suppliers near {data.city}</p>
      <div className="mt-2 grid gap-2 text-[12.5px] sm:grid-cols-2">
        <div className="rounded-lg bg-canvas px-3 py-2">
          <p className="font-medium text-ink-800">What leaves this machine</p>
          <ul className="mt-0.5 list-disc space-y-0.5 pl-4 text-ink-600">{data.sent.map((x) => <li key={x}>{x}</li>)}</ul>
          <p className="mt-1 text-ink-500">Not the quantity, budget, deadline or our company name.</p>
        </div>
        <div className="rounded-lg bg-canvas px-3 py-2">
          <p className="font-medium text-ink-800">What happens next</p>
          <ul className="mt-0.5 list-disc space-y-0.5 pl-4 text-ink-600">
            <li>Read each business&apos;s own website (only where robots.txt allows) for products, prices, contacts and reviews.</li>
            <li>Rate them from their real reviews; no reviews means unrated.</li>
            <li>Nobody is contacted. Each business gets a <b>simulated agent</b> for quotes and negotiation.</li>
          </ul>
        </div>
      </div>
      {data.variants.length > 0 && <p className="mt-2 text-[12px] text-ink-500">Ratings our database does have: {data.variants.join("; ")}</p>}
      {gate && <GateBar gate={gate} onApprove={() => decide(gate.id, "approve")}
        extra={gate.status === "pending" && data.reason === "none" && (
          <p className="mt-1 text-[12px] text-ink-700">
            Prefer word of mouth?{" "}
            <button className="font-medium text-brand-700 hover:underline" disabled={busy} onClick={() => send("ask our vendors for referrals")}>Ask our vendors instead</button>
            {" "}: I&apos;ll show you which vendors I&apos;d ask before writing to anyone.
          </p>
        )} />}
    </Shell>
  );
}

/** Before any shortlist: also look online? ask our vendors (other trades) to suggest someone? either, both, or neither. */
function SourcingChoiceCard({ data, gate }: { data: SourcingChoiceData; gate: Gate | null }) {
  const { decide } = useLive();
  const pending = gate?.status === "pending";
  const [online, setOnline] = React.useState<boolean>(data.online);
  const [refs, setRefs] = React.useState<boolean>(data.referrers.length > 0);
  const initial = (gate?.data.vendor_ids as string[] | undefined) ?? data.referrers.filter((r) => r.preselected).map((r) => r.vendor_id);
  const [sel, setSel] = React.useState<string[]>(initial);
  const toggle = (id: string) => setSel((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));
  const none = !online && !(refs && sel.length);
  const done = gate && gate.status !== "pending" ? (gate.decision_data as { online?: boolean; referrals?: boolean } | undefined) : undefined;
  return (
    <Shell>
      <p className="text-[13px] font-semibold">
        {data.in_database > 0 ? `${data.in_database} vendor${data.in_database !== 1 ? "s" : ""} in our database sell ${data.item.toLowerCase()}` : `Nobody in our database sells ${data.item.toLowerCase()}`}
        {" "}· where else should I look?
      </p>
      <div className="mt-2 space-y-2">
        {data.online && (
          <label className={cn("flex gap-2.5 rounded-lg border p-3 text-[12.5px]", online ? "border-brand-300 bg-brand-50/50" : "border-line")}>
            <input type="checkbox" disabled={!pending} checked={online} onChange={() => setOnline(!online)} className="mt-0.5 h-3.5 w-3.5 accent-[var(--color-brand-600)]" aria-label="Search online" />
            <span>
              <span className="flex items-center gap-1.5 font-semibold"><Globe className="h-3.5 w-3.5 text-brand-600" /> Search online for suppliers near {data.city}</span>
              <span className="mt-0.5 block text-ink-600">Takes a minute or two. Only the item and city are sent: {data.sent.join("; ")}. Nobody is contacted.</span>
            </span>
          </label>
        )}
        {data.referrers.length > 0 && (
          <div className={cn("rounded-lg border p-3 text-[12.5px]", refs ? "border-violet-300 bg-violet-50/40" : "border-line")}>
            <label className="flex gap-2.5">
              <input type="checkbox" disabled={!pending} checked={refs} onChange={() => setRefs(!refs)} className="mt-0.5 h-3.5 w-3.5 accent-[var(--color-brand-600)]" aria-label="Ask our vendors for suggestions" />
              <span>
                <span className="flex items-center gap-1.5 font-semibold"><Users className="h-3.5 w-3.5 text-violet-600" /> Ask our vendors to suggest someone for this job</span>
                <span className="mt-0.5 block text-ink-600">
                  Vendors we already buy from, in other trades ({data.competitors_skipped} competitors skipped). <b>Vendors take time to reply</b>, usually a few hours;
                  their suggestions arrive later and I&apos;ll tell you when they do.
                </span>
              </span>
            </label>
            {refs && (
              <div className="mt-2 overflow-hidden rounded-md border border-line bg-surface">
                <table className="w-full text-[12px]">
                  <tbody className="divide-y divide-line">
                    {data.referrers.map((r) => (
                      <tr key={r.vendor_id}>
                        <td className="w-8 px-2 py-1 text-center">
                          <input type="checkbox" aria-label={`Ask ${r.name}`} disabled={!pending} checked={sel.includes(r.vendor_id)} onChange={() => toggle(r.vendor_id)} className="h-3.5 w-3.5 accent-[var(--color-brand-600)]" />
                        </td>
                        <td className="px-2 py-1"><Link href={`/app/vendors/${r.vendor_id}`} className="font-medium hover:text-brand-700">{r.name}</Link> <span className="text-ink-500">{r.city}</span></td>
                        <td className="px-2 py-1 text-ink-600">{r.why}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </div>
      <p className="mt-2 text-[12px] text-ink-500">The vendor agents and people you&apos;d talk to are simulated; no real business is contacted.</p>
      {done && <p className="mt-1 text-[12px] text-ink-600">Chosen: {[done.online && "online search", done.referrals && "vendors' suggestions"].filter(Boolean).join(" and ") || "just our database"}.</p>}
      {gate && <GateBar gate={gate} approveDisabled={none || (refs && sel.length === 0)}
        onApprove={() => decide(gate.id, "approve", { online, referrals: refs && sel.length > 0, vendor_ids: refs ? sel : [] })}
        extra={pending && <p className="mt-1 text-[12px] text-ink-600">{none ? "Tick at least one, or choose " : "Or choose "}<b>{gate.reject}</b> to see the database vendors now.</p>} />}
    </Shell>
  );
}

function ReferralAskCard({ data, gate }: { data: ReferralAskData; gate: Gate | null }) {
  const { decide } = useLive();
  const pending = gate?.status === "pending";
  const initial = (gate?.data.vendor_ids as string[] | undefined) ?? data.referrers.filter((r) => r.preselected !== false).map((r) => r.vendor_id);
  const [sel, setSel] = React.useState<string[]>(initial);
  const toggle = (id: string) => setSel((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));
  return (
    <Shell>
      <p className="flex items-center gap-1.5 text-[13px] font-semibold"><Users className="h-4 w-4 text-violet-600" /> Ask our vendors to recommend a {data.item.toLowerCase()} supplier near {data.city}</p>
      <div className="mt-2 overflow-hidden rounded-lg border border-line">
        <table className="w-full text-[12.5px]">
          <tbody className="divide-y divide-line">
            {data.referrers.map((r) => (
              <tr key={r.vendor_id} className={cn(sel.includes(r.vendor_id) && "bg-violet-50/40")}>
                <td className="w-8 px-2 py-1.5 text-center">
                  <input type="checkbox" aria-label={`Ask ${r.name}`} disabled={!pending} checked={sel.includes(r.vendor_id)} onChange={() => toggle(r.vendor_id)} className="h-3.5 w-3.5 accent-[var(--color-brand-600)]" />
                </td>
                <td className="px-2 py-1.5"><Link href={`/app/vendors/${r.vendor_id}`} className="font-medium hover:text-brand-700">{r.name}</Link><p className="text-[11.5px] text-ink-500">{r.city}</p></td>
                <td className="px-2 py-1.5 text-ink-600">{r.why}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ul className="mt-2 list-disc space-y-0.5 pl-5 text-[12px] text-ink-600">
        <li>Only vendors outside this trade are asked: {data.competitors_skipped} vendors selling the same or related products were skipped.</li>
        <li>We ask each referrer about the suppliers they name (delivery, behaviour, quality, GST registration) and for a customer to talk to.</li>
        <li>Answers become <b>references</b> in the supplier&apos;s rating. Helping us counts for the referrer&apos;s relationship.</li>
        <li>Conversations and people are <b>simulated</b>; recommended businesses are real (OpenStreetMap) and are not contacted.</li>
      </ul>
      {gate && <GateBar gate={gate} approveDisabled={sel.length === 0} onApprove={() => decide(gate.id, "approve", { vendor_ids: sel })}
        extra={pending && <p className="mt-1 text-[12px] text-ink-600">{sel.length} vendor{sel.length !== 1 && "s"} ticked. Only the ticked vendors are written to.</p>} />}
    </Shell>
  );
}

function ReferralsCard({ data }: { data: ReferralsData }) {
  const [open, setOpen] = React.useState<string | null>(null);
  return (
    <Shell>
      <p className="text-[12px] font-medium uppercase tracking-wide text-ink-500">Asked our vendors (simulated conversations)</p>
      <div className="mt-1.5 space-y-1.5">
        {data.conversations.map((c) => (
          <div key={c.referrer_id} className="rounded-lg border border-line">
            <button className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-[12.5px]" onClick={() => setOpen(open === c.referrer_id ? null : c.referrer_id)}>
              <span>{open === c.referrer_id ? <ChevronDown className="inline h-3.5 w-3.5" /> : <ChevronRight className="inline h-3.5 w-3.5" />} <b>{c.referrer}</b> <span className="text-ink-500">({c.city})</span></span>
              <span className="text-ink-500">{c.named.length ? `named ${c.named.map((id) => data.names[id]).join(", ")}` : "didn't know anyone"}</span>
            </button>
            {open === c.referrer_id && <div className="border-t border-line px-3 py-2"><SimChat chat={c.chat} /></div>}
          </div>
        ))}
      </div>
      {data.suppliers.length > 0 && (
        <>
          <p className="mt-3 text-[12px] font-medium uppercase tracking-wide text-ink-500">Suppliers they recommended (real businesses)</p>
          <div className="mt-1.5 overflow-x-auto rounded-lg border border-line">
            <table className="w-full min-w-[680px] text-[12.5px]">
              <thead className="bg-canvas text-left text-ink-500">
                <tr><th className="px-2 py-1.5 font-medium">Supplier</th><th className="px-2 py-1.5 font-medium">What people said</th><th className="px-2 py-1.5 font-medium">Rating & trust</th></tr>
              </thead>
              <tbody className="divide-y divide-line">
                {data.suppliers.map((s) => (
                  <React.Fragment key={s.vendor_id}>
                    <tr className="align-top">
                      <td className="px-2 py-1.5">
                        <Link href={`/app/vendors/${s.vendor_id}`} className="font-medium text-ink-900 hover:text-brand-700">{s.name}</Link>
                        {s.new && <Badge tone="violet" className="ml-1">new to us</Badge>}
                        <p className="text-[11.5px] text-ink-500">{s.address ?? ""}</p>
                        <p className="text-[11px] text-ink-400">recommended by {s.referred_by.join(", ")}</p>
                      </td>
                      <td className="px-2 py-1.5 text-[12px] text-ink-600">
                        {s.evidence}
                        {s.customers.length > 0 && (
                          <p><button className="text-brand-700 hover:underline" onClick={() => setOpen(open === s.vendor_id ? null : s.vendor_id)}>
                            {open === s.vendor_id ? "hide" : "read"} {s.customers.length} customer conversation{s.customers.length > 1 && "s"}
                          </button></p>
                        )}
                      </td>
                      <td className="px-2 py-1.5 text-[12px]">
                        <span title={`From ${s.rating_basis}`}><Stars r={s.vendor_rating} /></span>
                        <p className="text-ink-500">trust {s.trust_score} ({s.trust_level})</p>
                      </td>
                    </tr>
                    {open === s.vendor_id && (
                      <tr><td colSpan={3} className="space-y-3 bg-canvas/60 px-3 py-2">
                        {s.customers.map((c) => <div key={c.name}><p className="mb-1 text-[11.5px] text-ink-500">{c.name}, {c.role} at {c.org} (contact from {c.via})</p><SimChat chat={c.chat} /></div>)}
                      </td></tr>
                    )}
                  </React.Fragment>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      <p className="mt-1.5 text-[11.5px] text-ink-500">People and conversations are simulated (generated from each supplier&apos;s hidden simulated behaviour, with the referrer&apos;s bias). Businesses are real; none was contacted.</p>
    </Shell>
  );
}

function OnlineVendorsCard({ data }: { data: { rows: OnlineVendorRow[]; searched: string[]; item: string; city: string; excluded?: ExcludedListing[] } }) {
  const [open, setOpen] = React.useState<string | null>(null);
  const [showExcluded, setShowExcluded] = React.useState(false);
  const excluded = data.excluded ?? [];
  return (
    <Shell>
      <div className="overflow-x-auto rounded-lg border border-line">
        <table className="w-full min-w-[760px] text-[12.5px]">
          <thead className="bg-canvas text-left text-ink-500">
            <tr>
              <th className="px-2 py-1.5 font-medium">Business (real)</th>
              <th className="px-2 py-1.5 font-medium">Sells {data.item.toLowerCase()}?</th>
              <th className="px-2 py-1.5 font-medium">Rating & trust</th>
              <th className="px-2 py-1.5 text-right font-medium">Rate</th>
              <th className="px-2 py-1.5 font-medium">Contact found</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {data.rows.map((r) => (
              <React.Fragment key={r.vendor_id}>
                <tr className="align-top">
                  <td className="px-2 py-1.5">
                    <Link href={`/app/vendors/${r.vendor_id}`} className="font-medium text-ink-900 hover:text-brand-700">{r.name}</Link>
                    <p className="text-[11.5px] text-ink-500">{r.address ?? r.city} · {num(r.distance_km)} km</p>
                    <p className="text-[11px] text-ink-400">via {r.source_url ? <a href={r.source_url} target="_blank" rel="noreferrer" className="hover:underline">{r.found_via}</a> : r.found_via} · {r.pages_read} page{r.pages_read !== 1 && "s"} read</p>
                  </td>
                  <td className="px-2 py-1.5 text-[12px]">
                    {r.unconfirmed_from ? <span title={`Saved earlier for ${r.unconfirmed_from}; the RFQ will ask whether they stock this`}><Badge tone="amber">found for {r.unconfirmed_from.toLowerCase()}, unconfirmed</Badge></span> : r.sells_item ? <Badge tone="green">yes, on their site</Badge> : r.sells_item === false ? <Badge tone="red">not seen</Badge> : <Badge>not stated online</Badge>}
                    {r.item_evidence && <p className="mt-0.5 text-ink-500">“{r.item_evidence}”</p>}
                    {!r.item_evidence && r.products_seen.length > 0 && <p className="mt-0.5 text-ink-500">Sells: {r.products_seen.join("; ")}</p>}
                    {r.supplier_check && r.supplier_check.verdict !== "supplier" && <p className="mt-0.5 text-amber-700">AI check: {r.supplier_check.reason || "unclear"}</p>}
                  </td>
                  <td className="px-2 py-1.5 text-[12px]">
                    {r.vendor_rating != null && <span title={`From ${r.rating_basis}`}><Stars r={r.vendor_rating} /></span>}
                    <p className="text-ink-500">
                      {r.review_count ? `${r.review_count} real review${r.review_count > 1 ? "s" : ""}${r.review_rating != null ? ` (text ${r.review_rating.toFixed(1)})` : ""}`
                        : r.public_rating ? `${num(r.public_rating.count)} public ratings, no text` : "no reviews"} · trust {r.trust_score} ({r.trust_level})
                    </p>
                    <button className="text-brand-700 hover:underline" onClick={() => setOpen(open === r.vendor_id ? null : r.vendor_id)}>
                      {open === r.vendor_id ? "hide" : "why"}: evidence for {Math.round(r.coverage * 100)}%
                    </button>
                  </td>
                  <td className="px-2 py-1.5 text-right tabular">
                    {inr(r.price, true)}<span className="text-ink-400">/{r.unit.replace(/s$/, "")}</span>
                    <p className="text-[10.5px] text-ink-400">{r.price_real ? `site: ${r.price_quote}` : "from their simulated agent"}</p>
                  </td>
                  <td className="px-2 py-1.5 text-[12px] text-ink-600">
                    {r.website && <p><a href={r.website} target="_blank" rel="noreferrer" className="text-brand-700 hover:underline">website <ExternalLink className="inline h-3 w-3" /></a></p>}
                    {r.phone && <p><Phone className="mr-0.5 inline h-3 w-3" />{r.phone}</p>}
                    {!r.website && !r.phone && <p className="text-ink-400">none listed</p>}
                  </td>
                </tr>
                {open === r.vendor_id && (
                  <tr><td colSpan={5} className="bg-canvas/60 px-2 py-2"><TrustFactorsPanel t={{ factors: r.factors, coverage: r.coverage, rating_basis: r.rating_basis }} /></td></tr>
                )}
              </React.Fragment>
            ))}
          </tbody>
        </table>
      </div>
      {excluded.length > 0 && (
        <div className="mt-2 text-[12px]">
          <button className="text-ink-600 hover:underline" onClick={() => setShowExcluded(!showExcluded)}>
            {showExcluded ? <ChevronDown className="inline h-3.5 w-3.5" /> : <ChevronRight className="inline h-3.5 w-3.5" />} {excluded.length} listing{excluded.length > 1 && "s"} left out as not real suppliers of this item
          </button>
          {showExcluded && (
            <ul className="mt-1 space-y-0.5 pl-5 text-ink-500">
              {excluded.map((e) => <li key={e.name}><b className="text-ink-700">{e.name}</b>: {e.reason} <span className="text-ink-400">({e.source})</span></li>)}
            </ul>
          )}
        </div>
      )}
      <p className="mt-1.5 text-[11.5px] text-ink-500">Searched: {data.searched.join("; ")}. Businesses are real; their agents, and every value marked simulated, are not. Nobody was contacted.</p>
    </Shell>
  );
}

function Fact({ icon, k, v }: { icon: React.ReactNode; k: string; v: React.ReactNode }) {
  return (
    <div className="rounded-lg bg-canvas px-2.5 py-2">
      <p className="flex items-center gap-1 text-[11px] font-medium uppercase tracking-wide text-ink-500">{icon}{k}</p>
      <p className="mt-0.5 text-[13px] font-medium text-ink-900">{v}</p>
    </div>
  );
}

function RfqSentCard({ data }: { data: { rfq_id: string; vendors: string[]; response_due: string } }) {
  return (
    <Shell>
      <p className="text-[12px] font-medium uppercase tracking-wide text-ink-500">{data.rfq_id} sent to</p>
      <div className="mt-1.5 flex flex-wrap gap-1.5">{data.vendors.map((v) => <Badge key={v} tone="slate">{v}</Badge>)}</div>
      <p className="mt-2 text-[12.5px] text-ink-500">Quotations due {d(data.response_due)}. Each vendor&apos;s agent replies on its own schedule.</p>
    </Shell>
  );
}

// ── live status of an inquiry ─────────────────────────────────────────────
export function StatusCard({ inquiryId }: { inquiryId: string }) {
  const { version } = useLive();
  const [inq, setInq] = React.useState<Inquiry | null>(null);
  React.useEffect(() => {
    kaya.inquiry(inquiryId).then(setInq).catch(() => {});
  }, [inquiryId, version]);
  if (!inq) return <Shell><Skeleton className="h-32" /></Shell>;
  return (
    <Shell>
      <div className="mb-2 flex items-center justify-between">
        <Link href={`/app/inquiries/${inq.id}`} className="text-[13px] font-semibold hover:text-brand-700">{inq.id} · {inq.title}</Link>
        <span className="text-[11.5px] text-ink-400">live</span>
      </div>
      <VendorStatusTable inquiryId={inq.id} rows={inq.vendors} />
    </Shell>
  );
}

export function VendorStatusTable({ inquiryId, rows }: { inquiryId: string; rows: VendorRow[] }) {
  const [open, setOpen] = React.useState<string | null>(null);
  if (rows.length === 0) return <p className="text-[13px] text-ink-500">No RFQ sent yet.</p>;
  return (
    <>
      <div className="overflow-x-auto rounded-lg border border-line">
        <table className="w-full min-w-[680px] text-[12.5px]" data-testid="vendor-status-table">
          <thead className="bg-canvas text-left text-ink-500">
            <tr>
              <th className="px-2.5 py-1.5 font-medium">Vendor</th>
              <th className="px-2.5 py-1.5 font-medium">Status</th>
              <th className="px-2.5 py-1.5 text-right font-medium">Opening</th>
              <th className="px-2.5 py-1.5 text-right font-medium">Current / final</th>
              <th className="px-2.5 py-1.5 text-right font-medium">Total incl. GST + freight</th>
              <th className="px-2.5 py-1.5 font-medium">Qty by deadline · full qty</th>
              <th className="w-8" />
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {rows.map((r) => (
              <tr key={r.vendor_id} onClick={() => setOpen(r.vendor_id)} className="cursor-pointer hover:bg-brand-50/40">
                <td className="px-2.5 py-2">
                  <p className="font-medium text-ink-900">{r.vendor_name}{r.by_person && <span title="A person replies for this vendor in the vendor portal"><Badge tone="amber" className="ml-1">person</Badge></span>}</p>
                  <p className="text-[11.5px] text-ink-500">{r.city} · <span className={r.trust_level === "High" ? "text-emerald-700" : r.trust_level === "Medium" ? "text-amber-700" : "text-red-700"}>{r.trust_level} trust {r.trust_score}</span></p>
                </td>
                <td className="px-2.5 py-2"><ThreadTag s={r.status} />{r.rounds > 0 && <span className="ml-1 text-[11px] text-ink-400">{r.rounds} round{r.rounds > 1 && "s"}</span>}</td>
                <td className="px-2.5 py-2 text-right tabular text-ink-500">{r.opening_unit_price ? inr(r.opening_unit_price, true) : "—"}</td>
                <td className="px-2.5 py-2 text-right font-medium tabular">{r.unit_price ? inr(r.unit_price, true) : "—"}</td>
                <td className="px-2.5 py-2 text-right tabular">{r.total ? inrShort(r.total) : "—"}{r.freight_included && <span className="ml-1 text-[11px] text-emerald-700">free freight</span>}</td>
                <td className="px-2.5 py-2 tabular text-ink-700">{r.qty_by_required_date !== null ? `${num(r.qty_by_required_date)} · ${d(r.full_qty_date)}` : "—"}</td>
                <td className="px-2 text-ink-400"><MessagesSquare className="h-3.5 w-3.5" /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-1.5 text-[11.5px] text-ink-400">Click a vendor to see the quotation and our agent&apos;s negotiation with their agent.</p>
      <VendorDrawer inquiryId={inquiryId} vendorId={open} onClose={() => setOpen(null)} />
    </>
  );
}

// ── plan / order approval ─────────────────────────────────────────────────
export function PlanCard({ plan, gate, inquiryId }: { plan: Plan; gate: Gate | null; inquiryId: string | null }) {
  const { decide } = useLive();
  const [open, setOpen] = React.useState<string | null>(null);
  const split = plan.allocations.length > 1;
  return (
    <Shell>
      <div className="mb-2 flex flex-wrap items-center gap-2">
        {split ? <Badge tone="violet"><Split className="h-3 w-3" /> Split across {plan.allocations.length} vendors</Badge> : <Badge tone="brand">Single vendor</Badge>}
        <Badge tone={plan.shortfall ? "red" : "green"}>{num(plan.covered)} of {num(plan.covered + plan.shortfall)} covered by {d(plan.required_by)}</Badge>
        {plan.savings_vs_opening > 0 && <Badge tone="green">Negotiation saved {inr(plan.savings_vs_opening)}</Badge>}
        {plan.provisional && <Badge tone="amber">Provisional: some vendors haven&apos;t replied</Badge>}
      </div>
      <div className="overflow-x-auto rounded-lg border border-line">
        <table className="w-full min-w-[700px] text-[12.5px]">
          <thead className="bg-canvas text-left text-ink-500">
            <tr>
              <th className="px-2.5 py-1.5 font-medium">Vendor</th>
              <th className="px-2.5 py-1.5 text-right font-medium">Quantity</th>
              <th className="px-2.5 py-1.5 text-right font-medium">Unit price</th>
              <th className="px-2.5 py-1.5 text-right font-medium">Subtotal</th>
              <th className="px-2.5 py-1.5 text-right font-medium">GST</th>
              <th className="px-2.5 py-1.5 text-right font-medium">Freight</th>
              <th className="px-2.5 py-1.5 text-right font-medium">Total</th>
              <th className="px-2.5 py-1.5 font-medium">Deliver by</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {plan.allocations.map((a) => (
              <tr key={a.vendor_id} onClick={() => inquiryId && setOpen(a.vendor_id)} className={cn(inquiryId && "cursor-pointer hover:bg-brand-50/40")}>
                <td className="px-2.5 py-2">
                  <p className="font-medium">{a.vendor_name}</p>
                  <p className="text-[11.5px] text-ink-500">{a.city} · {a.trust_level} trust {a.trust_score} · {a.payment_terms}</p>
                </td>
                <td className="px-2.5 py-2 text-right font-medium tabular">{num(a.quantity)}</td>
                <td className="px-2.5 py-2 text-right tabular">
                  {inr(a.unit_price, true)}
                  {a.opening_unit_price && a.opening_unit_price > a.unit_price && <p className="text-[11px] text-ink-400 line-through">{inr(a.opening_unit_price, true)}</p>}
                </td>
                <td className="px-2.5 py-2 text-right tabular">{inr(a.subtotal)}</td>
                <td className="px-2.5 py-2 text-right tabular">{inr(a.gst)}</td>
                <td className="px-2.5 py-2 text-right tabular">{a.freight_included ? <span className="text-emerald-700">included</span> : inr(a.freight)}</td>
                <td className="px-2.5 py-2 text-right font-semibold tabular">{inr(a.total)}</td>
                <td className="px-2.5 py-2 tabular">{d(a.deliver_by)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot className="border-t border-line-strong bg-canvas font-semibold">
            <tr>
              <td className="px-2.5 py-2">Total</td>
              <td className="px-2.5 py-2 text-right tabular">{num(plan.totals.quantity)}</td>
              <td />
              <td className="px-2.5 py-2 text-right tabular">{inr(plan.totals.subtotal)}</td>
              <td className="px-2.5 py-2 text-right tabular">{inr(plan.totals.gst)}</td>
              <td className="px-2.5 py-2 text-right tabular">{inr(plan.totals.freight)}</td>
              <td className="px-2.5 py-2 text-right tabular">{inr(plan.totals.total)}</td>
              <td />
            </tr>
          </tfoot>
        </table>
      </div>
      {plan.shortfall > 0 && (
        <Callout tone="warning" className="mt-2" title={`${num(plan.shortfall)} units can't be delivered by ${d(plan.required_by)}`}>
          No combination of vendors reaches the full quantity in time. You can approve the partial order, or give me a later deadline and I&apos;ll ask every vendor again.
        </Callout>
      )}
      {plan.full_qty_options.length > 0 && (split || plan.shortfall > 0) && (
        <div className="mt-2 text-[12.5px] text-ink-600">
          <p className="font-medium text-ink-800">If one vendor should supply everything:</p>
          <ul className="mt-0.5 space-y-0.5">
            {plan.full_qty_options.slice(0, 4).map((o) => (
              <li key={o.vendor_id}>{o.vendor_name} ({o.type}) can deliver all {num(plan.covered + plan.shortfall)} by <b>{d(o.full_qty_date)}</b> at {inr(o.unit_price, true)}/unit</li>
            ))}
          </ul>
        </div>
      )}
      {gate && <GateBar gate={gate} onApprove={() => decide(gate.id, "approve")} />}
      {inquiryId && <VendorDrawer inquiryId={inquiryId} vendorId={open} onClose={() => setOpen(null)} />}
    </Shell>
  );
}

// ── orders & deliveries ───────────────────────────────────────────────────
export const isLate = (o: Order) => !!(o.eta && o.promised && o.stage !== "delivered" && o.eta.slice(0, 10) > o.promised.slice(0, 10));

export function OrdersCard({ orders }: { orders: Order[] }) {
  return (
    <Shell className="space-y-2">
      {orders.map((o) => {
        const last = o.checkins[o.checkins.length - 1];
        return (
          <div key={o.id} className="rounded-lg border border-line px-3 py-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-[13px] font-semibold">{o.id} · {o.vendor_name} <span className="font-normal text-ink-500">({o.vendor_city})</span></p>
              <OrderTag s={o.stage} late={isLate(o)} />
            </div>
            <p className="mt-0.5 text-[12.5px] text-ink-600">
              {num(o.quantity)} {o.unit} × {inr(o.unit_price, true)} = {inr(o.total)} incl. GST & freight
            </p>
            <div className="mt-1 flex flex-wrap gap-x-4 text-[12px] text-ink-500">
              <span>Required {d(o.required_by)}</span>
              <span>Committed {d(o.promised)}</span>
              <span className={cn(isLate(o) && "font-medium text-red-700")}><Truck className="mr-0.5 inline h-3 w-3" />{o.delivered_at ? `Delivered ${d(o.delivered_at)}` : `ETA ${d(o.eta)}`}</span>
            </div>
            {o.stage_basis && (
              <p className="mt-1 text-[11.5px] text-ink-500">
                Stage from {o.vendor_name}&apos;s message of {d(o.stage_basis.vendor_said_at, true)}: “{o.stage_basis.said.length > 110 ? o.stage_basis.said.slice(0, 110) + "…" : o.stage_basis.said}” · acknowledged by us
              </p>
            )}
            {o.stage_unclear && o.stage !== "delivered" && (
              <p className="text-[11.5px] text-amber-700">Their last update didn&apos;t say the stage; the tag stays until they confirm it in the conversation.</p>
            )}
            {o.forecast && o.forecast.confidence !== "delivered" && (
              <div className={cn("mt-1.5 rounded-md px-2.5 py-1.5 text-[12px]", o.forecast.late_for_site ? "bg-red-50 text-red-800" : "bg-canvas text-ink-700")}>
                <p>
                  <span className="font-medium">KayaAI forecast: {d(o.forecast.date)}</span>{" "}
                  <span className="text-ink-500">(likely {d(o.forecast.earliest)} – {d(o.forecast.latest)} · {o.forecast.confidence} confidence)</span>
                  {o.forecast.late_for_site && <span className="font-medium"> · after the required date</span>}
                </p>
                <ul className="mt-0.5 list-disc pl-4 text-[11.5px] text-ink-500">{o.forecast.reasons.map((r, i) => <li key={i}>{r}</li>)}</ul>
              </div>
            )}
            {last && <p className="mt-1 text-[12px] italic text-ink-500">Last check-in {d(last.at, true)}: “{last.text}”</p>}
            {o.checkins.length > 1 && <p className="text-[11px] text-ink-400">{o.checkins.length} check-ins so far</p>}
          </div>
        );
      })}
    </Shell>
  );
}

// ── trust table / thread ──────────────────────────────────────────────────
type TrustTableRow = { vendor_id: string; vendor_name: string; score: number; level: string; avg_rating: number | null; on_time_rate: number | null; orders_with_us: number };

function TrustTable({ rows }: { rows: TrustTableRow[] }) {
  return (
    <Shell>
      <table className="w-full text-[12.5px]">
        <thead className="text-left text-ink-500">
          <tr><th className="py-1 font-medium">Vendor</th><th className="py-1 font-medium">Trust</th><th className="py-1 font-medium">Reviews</th><th className="py-1 text-right font-medium">On time with us</th></tr>
        </thead>
        <tbody className="divide-y divide-line">
          {rows.map((r) => (
            <tr key={r.vendor_id}>
              <td className="py-1.5"><Link href={`/app/vendors/${r.vendor_id}`} className="font-medium hover:text-brand-700">{r.vendor_name}</Link></td>
              <td className="py-1.5"><TrustTag t={r.level} score={r.score} /></td>
              <td className="py-1.5"><Stars r={r.avg_rating} /></td>
              <td className="py-1.5 text-right tabular">{r.on_time_rate === null ? "no orders" : `${Math.round(r.on_time_rate * 100)}% of ${r.orders_with_us}`}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Shell>
  );
}

function ThreadCard({ t }: { t: Thread }) {
  const [open, setOpen] = React.useState(false);
  const q = t.latest_quote;
  return (
    <Shell>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="text-[13px] font-semibold">{t.vendor_name}</p>
          <div className="mt-0.5 flex items-center gap-1.5"><ThreadTag s={t.status} /><span className="text-[12px] text-ink-500">{t.messages.length} messages</span></div>
        </div>
        <Button size="sm" variant="outline" onClick={() => setOpen(true)}><MessagesSquare className="h-3.5 w-3.5" /> Open conversation</Button>
      </div>
      {q && (
        <p className="mt-2 text-[12.5px] text-ink-700">
          Latest: {inr(q.unit_price, true)}/unit · {inr(q.subtotal)} + GST {inr(q.gst)} + freight {q.freight_included ? "included" : inr(q.freight)} = <b>{inr(q.total)}</b> · full quantity by {d(q.full_qty_date)}
        </p>
      )}
      <VendorDrawer inquiryId={t.inquiry_id} vendorId={open ? t.vendor_id : null} onClose={() => setOpen(false)} />
    </Shell>
  );
}
