"use client";

import * as React from "react";
import Link from "next/link";
import { Flag } from "lucide-react";
import { usePipeline } from "@/lib/api/hooks";
import { Card, CardHeader } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Table, THead, TH, TR, TD } from "@/components/ui/table";
import { Callout, Progress } from "@/components/ui/misc";
import { PageHeader, PipelineGate, AgentRunStrip, RunAgainButton } from "@/components/app/page";
import { EvidenceList } from "@/components/app/evidence";
import { QualBadge, qualOutcome } from "@/components/app/status";
import { cn, humanize } from "@/lib/utils";

const CATEGORY_LABEL: Record<string, string> = {
  company_registration: "Company registration",
  relevant_product_category: "Technical capability (product category)",
  required_certifications: "Certifications",
  safety_credentials: "Safety records",
  financial_capacity: "Financial information",
  prior_project_experience: "Previous project experience",
  legal_regulatory: "Legal & regulatory",
  historical_performance: "Historical performance",
};

function Content() {
  const { data } = usePipeline();
  const run = data!.steps.vendor_prequalification;
  const cards = run.result.scorecards;
  const [sel, setSel] = React.useState(cards[0]?.vendor_id);
  const sc = cards.find((c) => c.vendor_id === sel) ?? cards[0];
  const evaluated = new Set(sc?.criteria.map((c) => c.criterion));
  const notEvaluated = ["legal_regulatory", "historical_performance"].filter((c) => !evaluated.has(c));

  return (
    <>
      <AgentRunStrip run={run} label="Vendor Prequalification Agent" />
      <Callout tone="info" className="mb-5">{run.result.summary}</Callout>
      <div className="mb-6 grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        {cards.map((c) => {
          const o = qualOutcome(c);
          return (
            <button key={c.vendor_id} onClick={() => setSel(c.vendor_id)} className={cn("rounded-xl border bg-surface p-4 text-left shadow-[var(--shadow-card)] transition", sel === c.vendor_id ? "border-brand-500 ring-2 ring-brand-500/20" : "border-line hover:border-line-strong")}>
              <div className="flex items-start justify-between gap-2">
                <p className="text-[13px] font-semibold text-ink-950">{c.vendor_name}</p>
                <Badge tone={o.tone}>{o.label}</Badge>
              </div>
              <p className="mt-3 text-2xl font-semibold tabular text-ink-950">{c.score}<span className="text-sm font-normal text-ink-400">/100</span></p>
              <Progress className="mt-2" value={c.score} tone={o.tone === "green" ? "green" : o.tone === "red" ? "red" : "amber"} />
              <p className="mt-2 text-[12px] text-ink-500">{c.missing_evidence.length ? `${c.missing_evidence.length} criteria lack evidence` : "All criteria evidenced"}</p>
            </button>
          );
        })}
      </div>

      {sc && (
        <Card>
          <CardHeader
            title={<Link href={`/app/vendors/${sc.vendor_id}`} className="hover:text-brand-600">{sc.vendor_name}</Link>}
            description={`Eligible to bid: ${sc.eligible_to_bid ? "yes" : "no"} · agent status ${humanize(sc.overall_status.toLowerCase())}`}
            action={<Badge tone={qualOutcome(sc).tone}>{qualOutcome(sc).label}</Badge>}
          />
          {sc.risk_flags.length > 0 && (
            <Callout tone="danger" className="mx-5 mt-4" title="Risk flags">
              <ul className="list-disc pl-4">{sc.risk_flags.map((f) => <li key={f}>{f}</li>)}</ul>
            </Callout>
          )}
          <Table className="mt-2">
            <THead><tr><TH>Criterion</TH><TH>Available evidence</TH><TH>Verification status</TH><TH className="text-right">Score</TH><TH>Explanation</TH></tr></THead>
            <tbody>
              {sc.criteria.map((c) => (
                <TR key={c.criterion}>
                  <TD className="font-medium">{CATEGORY_LABEL[c.criterion] ?? humanize(c.criterion)}{c.required && <span className="ml-1 text-[11.5px] text-ink-400">required</span>}</TD>
                  <TD><EvidenceList items={c.evidence} /></TD>
                  <TD><QualBadge s={c.status} /></TD>
                  <TD className="text-right tabular">{c.score_contribution}</TD>
                  <TD className="max-w-[340px] text-[12.5px] text-ink-700">{c.explanation}</TD>
                </TR>
              ))}
              {notEvaluated.map((c) => (
                <TR key={c} className="opacity-70">
                  <TD className="font-medium">{CATEGORY_LABEL[c]}</TD>
                  <TD><span className="text-[12px] italic text-ink-400">No evidence source configured</span></TD>
                  <TD><Badge tone="slate" dot>Not assessed</Badge></TD>
                  <TD className="text-right">—</TD>
                  <TD className="text-[12.5px] text-ink-500">Not evaluated by the agent in this run. No claim is made either way.</TD>
                </TR>
              ))}
            </tbody>
          </Table>
          {sc.missing_evidence.length > 0 && (
            <div className="flex items-start gap-2 border-t border-line px-5 py-3 text-[12.5px] text-ink-500">
              <Flag className="mt-0.5 h-3.5 w-3.5 text-amber-600" />
              Missing evidence is flagged, not treated as failure: {sc.missing_evidence.map(humanize).join(", ")}. Request these documents before award.
            </div>
          )}
        </Card>
      )}
    </>
  );
}

export default function QualificationPage() {
  return (
    <>
      <PageHeader title="Vendor Qualification" description="Evidence-backed prequalification scorecards: Pass, Flag, Fail or Insufficient Evidence." actions={<RunAgainButton />} />
      <PipelineGate><Content /></PipelineGate>
    </>
  );
}
