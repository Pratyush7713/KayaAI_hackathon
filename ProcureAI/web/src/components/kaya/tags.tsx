import { Badge, type Tone } from "@/components/ui/badge";
import type { ThreadStatus, TrustSummary } from "@/lib/kaya";

const THREAD: Record<ThreadStatus, [string, Tone]> = {
  rfq_sent: ["No quotation yet", "slate"],
  quoted: ["Quotation received", "blue"],
  negotiating: ["In negotiation", "violet"],
  final: ["Negotiation done: final price", "green"],
  declined: ["Declined", "red"],
  no_response: ["No response", "amber"],
  ordered: ["Order placed", "brand"],
  not_selected: ["Not selected", "neutral"],
};

export function ThreadTag({ s }: { s: ThreadStatus }) {
  const [label, tone] = THREAD[s] ?? [s, "neutral"];
  return <Badge tone={tone} dot>{label}</Badge>;
}

const INQ: Record<string, Tone> = {
  collecting: "amber", awaiting_rfq_approval: "amber", rfq_sent: "blue", requery: "violet", awaiting_order_approval: "amber",
  evaluating: "blue", ordered: "brand", completed: "green", no_match: "red", cancelled: "neutral",
};
export function InquiryTag({ s, label }: { s: string; label: string }) {
  return <Badge tone={INQ[s] ?? "neutral"} dot>{label}</Badge>;
}

const ORDER: Record<string, [string, Tone]> = {
  placed: ["PO sent", "slate"], confirmed: ["Confirmed", "blue"], in_production: ["In production", "violet"],
  in_transit: ["In transit", "brand"], delivered: ["Delivered", "green"], delayed: ["Delayed", "red"],
};
export function OrderTag({ s, late }: { s: string; late?: boolean }) {
  const [label, tone] = ORDER[s] ?? [s, "neutral"];
  return (
    <span className="inline-flex gap-1">
      <Badge tone={tone} dot>{label}</Badge>
      {late && <Badge tone="red">Running late</Badge>}
    </span>
  );
}

export function TrustTag({ t, score }: { t: TrustSummary["level"] | string; score?: number }) {
  const tone: Tone = t === "High" ? "green" : t === "Medium" ? "amber" : t === "Blacklisted" ? "red" : "red";
  return <Badge tone={tone}>{t === "Blacklisted" ? "Blacklisted" : `${t} trust`}{score !== undefined && t !== "Blacklisted" ? ` · ${score}` : ""}</Badge>;
}

export function Stars({ r }: { r: number | null }) {
  if (r === null || r === undefined) return <span className="text-ink-400">no reviews</span>;
  return (
    <span className="tabular text-amber-600" title={`${r}/5`}>
      {"★".repeat(Math.round(r))}<span className="text-ink-300">{"★".repeat(5 - Math.round(r))}</span>
      <span className="ml-1 text-ink-500">{r.toFixed(1)}</span>
    </span>
  );
}
