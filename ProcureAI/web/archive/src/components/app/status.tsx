import { Badge, type Tone } from "@/components/ui/badge";
import type { AgentConfidence, ComplianceStatus, QualificationStatus, RiskCategory } from "@/lib/api/types";
import type { RfqStatus, Stage } from "@/lib/demo/seed";
import { STAGES } from "@/lib/demo/seed";
import { cn, humanize } from "@/lib/utils";
import { UserCheck } from "lucide-react";

export function ConfidenceBadge({ c, className }: { c: Pick<AgentConfidence, "score" | "level"> & { human_review_required?: boolean }; className?: string }) {
  const tone: Tone = c.level === "HIGH" ? "green" : c.level === "MEDIUM" ? "amber" : "red";
  return (
    <span className={cn("inline-flex items-center gap-1.5", className)}>
      <Badge tone={tone}>
        <span className="tabular">{Math.round(c.score * 100)}%</span>
        <span className="opacity-70">· {humanize(c.level)}</span>
      </Badge>
      {c.human_review_required && (
        <Badge tone="violet">
          <UserCheck className="h-3 w-3" /> Human review
        </Badge>
      )}
    </span>
  );
}

const compTone: Record<ComplianceStatus, [Tone, string]> = {
  COMPLIANT: ["green", "Compliant"],
  DEVIATION: ["red", "Non-Compliant"],
  MISSING: ["amber", "Missing Information"],
  NOT_APPLICABLE: ["slate", "Not Applicable"],
  NEEDS_HUMAN_REVIEW: ["violet", "Requires Human Review"],
};
export function ComplianceBadge({ s, partial }: { s: ComplianceStatus; partial?: boolean }) {
  if (partial) return <Badge tone="amber" dot>Partially Compliant</Badge>;
  const [t, l] = compTone[s] ?? ["neutral", s];
  return <Badge tone={t} dot>{l}</Badge>;
}

const riskTone: Record<RiskCategory, Tone> = { LOW: "green", MEDIUM: "amber", HIGH: "red", CRITICAL: "red", INSUFFICIENT_DATA: "slate" };
export function RiskBadge({ r }: { r: RiskCategory }) {
  return (
    <Badge tone={riskTone[r]} dot className={r === "CRITICAL" ? "bg-red-600 text-white ring-red-600" : ""}>
      {r === "INSUFFICIENT_DATA" ? "Uncertain – insufficient data" : humanize(r.toLowerCase())}
    </Badge>
  );
}

const qualTone: Record<QualificationStatus, [Tone, string]> = {
  VERIFIED: ["green", "Verified"],
  NOT_VERIFIED: ["slate", "Not verified"],
  MISSING_INFORMATION: ["amber", "Missing evidence"],
  NEEDS_HUMAN_REVIEW: ["violet", "Needs review"],
  FAILED_REQUIREMENT: ["red", "Failed"],
};
export function QualBadge({ s }: { s: QualificationStatus }) {
  const [t, l] = qualTone[s] ?? ["neutral", s];
  return <Badge tone={t} dot>{l}</Badge>;
}

/** Pass / Flag / Fail / Insufficient Evidence outcome derived from a scorecard. */
export function qualOutcome(sc: { overall_status: QualificationStatus; eligible_to_bid: boolean; missing_evidence: string[]; criteria: { status: QualificationStatus }[] }): { label: "Pass" | "Flag" | "Fail" | "Insufficient Evidence"; tone: Tone } {
  if (sc.overall_status === "FAILED_REQUIREMENT" || sc.criteria.some((c) => c.status === "FAILED_REQUIREMENT")) return { label: "Fail", tone: "red" };
  const verified = sc.criteria.filter((c) => c.status === "VERIFIED").length;
  if (verified <= Math.floor(sc.criteria.length / 3)) return { label: "Insufficient Evidence", tone: "slate" };
  if (sc.eligible_to_bid && sc.overall_status === "VERIFIED") return { label: "Pass", tone: "green" };
  return { label: "Flag", tone: "amber" };
}

export function StageBadge({ s }: { s: Stage }) {
  const tone: Tone = s === "delivery" || s === "completed" ? "green" : s === "analysis" || s === "approval" ? "violet" : s === "purchase_order" ? "blue" : "neutral";
  return <Badge tone={tone}>{STAGES.find((x) => x.key === s)?.label ?? humanize(s)}</Badge>;
}

const rfqTone: Record<RfqStatus, Tone> = {
  draft: "slate", pending_approval: "amber", sent: "blue", viewed: "brand", quotation_received: "green", closed: "neutral", cancelled: "red",
};
export function RfqStatusBadge({ s }: { s: RfqStatus }) {
  return <Badge tone={rfqTone[s]} dot>{humanize(s)}</Badge>;
}

export function AgentStatusBadge({ s }: { s: string }) {
  const t: Tone = s === "completed" ? "green" : s === "needs_human_review" ? "violet" : s === "failed" ? "red" : "amber";
  return <Badge tone={t} dot>{humanize(s)}</Badge>;
}

/** Marks the provenance of what's on screen. */
export function SourceTag({ kind }: { kind: "demo" | "agent" | "snapshot" | "vendor" | "verified" | "local_db" | "public" }) {
  const m: Record<string, [Tone, string]> = {
    demo: ["slate", "Demo data"],
    agent: ["brand", "Agent output"],
    snapshot: ["amber", "Recorded snapshot"],
    vendor: ["blue", "Vendor-provided"],
    verified: ["green", "Independently verified"],
    local_db: ["neutral", "Local database"],
    public: ["violet", "Public listing – not a quotation"],
  };
  const [t, l] = m[kind];
  return <Badge tone={t}>{l}</Badge>;
}
