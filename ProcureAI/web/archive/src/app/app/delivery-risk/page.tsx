"use client";

import * as React from "react";
import { AlertTriangle, Route } from "lucide-react";
import { usePipeline } from "@/lib/api/hooks";
import type { RiskItem, RiskCategory } from "@/lib/api/types";
import { Card, CardHeader, CardBody } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Table, THead, TH, TR, TD } from "@/components/ui/table";
import { Callout } from "@/components/ui/misc";
import { PageHeader, PipelineGate, AgentRunStrip, RunAgainButton } from "@/components/app/page";
import { EvidenceList } from "@/components/app/evidence";
import { RiskBadge } from "@/components/app/status";
import { cn } from "@/lib/utils";

const ORDER: RiskCategory[] = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "INSUFFICIENT_DATA"];

function uncertain(r: RiskItem) {
  return !r.lead_time || r.lead_time.method === "rule_based" || r.risk_category === "INSUFFICIENT_DATA";
}

function Content() {
  const { data } = usePipeline();
  const run = data!.steps.delivery_risk;
  const out = run.result;
  const bids = data!.steps.bid_leveling.result.leveled_bids;
  const risks = [...out.risks].sort((a, b) => ORDER.indexOf(a.risk_category) - ORDER.indexOf(b.risk_category));
  const required = risks.find((r) => r.required_delivery_days)?.required_delivery_days ?? null;
  const maxDay = Math.max(required ?? 0, ...risks.map((r) => Math.max(r.lead_time?.expected_days_high ?? 0, r.promised_delivery_days ?? 0))) + 10;
  const counts = ORDER.map((c) => ({ c, n: risks.filter((r) => r.risk_category === c).length }));
  const product = (vid: string) => {
    const b = bids.find((x) => x.vendor_id === vid);
    return b ? (data!.steps.technical_compliance.result.reports.find((r) => r.vendor_id === vid)?.product_model ?? "—") : "—";
  };

  return (
    <>
      <AgentRunStrip run={run} label="Schedule & Delivery Risk Agent" />
      <div className="mb-6 grid gap-3 sm:grid-cols-5">
        {counts.map(({ c, n }) => (
          <Card key={c} className="p-4">
            <RiskBadge r={c} />
            <p className="mt-2 text-2xl font-semibold tabular text-ink-950">{n}</p>
          </Card>
        ))}
      </div>

      <Card className="mb-6">
        <CardHeader title="Arrival ranges vs. required date" description="Days from PO. Bars show the agent's expected range, not a single guess. The dot marks the vendor's promise." />
        <CardBody className="space-y-4">
          {risks.map((r) => {
            const lo = r.lead_time?.expected_days_low, hi = r.lead_time?.expected_days_high;
            const tone = r.risk_category === "LOW" ? "bg-emerald-400" : r.risk_category === "MEDIUM" ? "bg-amber-400" : r.risk_category === "INSUFFICIENT_DATA" ? "bg-slate-300" : "bg-red-400";
            return (
              <div key={r.vendor_id} className="grid grid-cols-[160px_1fr_90px] items-center gap-3 text-[13px]">
                <span className="truncate font-medium">{r.vendor_name}</span>
                <div className="relative h-6 rounded-md bg-canvas">
                  {required && <div className="absolute inset-y-[-4px] w-px bg-ink-900" style={{ left: `${(required / maxDay) * 100}%` }} />}
                  {lo != null && hi != null ? (
                    <div className={cn("absolute inset-y-1 rounded", tone, uncertain(r) && "opacity-60")} style={{ left: `${(lo / maxDay) * 100}%`, width: `${Math.max(1, ((hi - lo) / maxDay) * 100)}%` }} />
                  ) : <span className="absolute inset-0 flex items-center pl-2 text-[11.5px] italic text-ink-400">No range – insufficient data</span>}
                  {r.promised_delivery_days != null && <div className="absolute top-1/2 h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-surface bg-ink-900" style={{ left: `${(r.promised_delivery_days / maxDay) * 100}%` }} />}
                </div>
                <span className="tabular text-ink-500">{r.lead_time?.expected_arrival_window ?? "—"}</span>
              </div>
            );
          })}
          <div className="grid grid-cols-[160px_1fr_90px] gap-3 text-[11.5px] text-ink-400">
            <span />
            <div className="flex justify-between"><span>0 d</span>{required && <span>Required: {required} d (black line)</span>}<span>{maxDay} d</span></div>
            <span />
          </div>
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Risk register" description={out.summary} />
        <Table>
          <THead><tr><TH>Vendor</TH><TH>Product</TH><TH className="text-right">Committed lead time</TH><TH>Required</TH><TH>Expected delivery</TH><TH>Risk</TH><TH>Explanation & factors</TH><TH>Recommended actions</TH><TH>Evidence</TH></tr></THead>
          <tbody>
            {risks.map((r) => (
              <TR key={r.vendor_id}>
                <TD className="font-medium">{r.vendor_name}{r.critical_path_item && <p className="mt-0.5 flex items-center gap-1 text-[11.5px] font-normal text-violet-700"><Route className="h-3 w-3" />Critical path</p>}</TD>
                <TD className="font-mono text-[12px]">{product(r.vendor_id)}</TD>
                <TD className="text-right tabular">{r.promised_delivery_days != null ? `${r.promised_delivery_days} d` : <span className="text-amber-700">Missing commitment</span>}</TD>
                <TD className="tabular">{r.required_on_site_date ?? (r.required_delivery_days != null ? `≤ ${r.required_delivery_days} d` : "—")}</TD>
                <TD>
                  <span className="tabular">{r.lead_time?.expected_arrival_window ?? "—"}</span>
                  {uncertain(r) && <Badge tone="slate" className="ml-1.5">Uncertain – no delivery history</Badge>}
                  {r.lead_time && <p className="mt-0.5 text-[11.5px] text-ink-400">method: {r.lead_time.method}</p>}
                </TD>
                <TD><RiskBadge r={r.risk_category} /></TD>
                <TD className="max-w-[300px] text-[12.5px]">
                  <p className="text-ink-900">{r.explanation}</p>
                  <p className="mt-1 text-ink-500">{r.schedule_impact}</p>
                  {r.lead_time?.drivers.length ? <ul className="mt-1 list-disc pl-4 text-ink-500">{r.lead_time.drivers.map((d) => <li key={d}>{d}</li>)}</ul> : null}
                </TD>
                <TD className="max-w-[240px] text-[12.5px]"><ul className="list-disc pl-4 text-ink-700">{r.recommended_actions.map((a) => <li key={a}>{a}</li>)}</ul></TD>
                <TD><EvidenceList items={[...r.evidence, ...(r.lead_time?.evidence ?? [])]} max={2} /></TD>
              </TR>
            ))}
          </tbody>
        </Table>
      </Card>
      <Callout tone="info" className="mt-6" title="About these predictions">
        <span className="flex items-start gap-1.5"><AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />Ranges merge the vendor&apos;s promise with recorded delivery history where it exists. Without history, the range is flagged as uncertain. KiviAI does not report a prediction accuracy figure because it has not been measured on held-out deliveries.</span>
      </Callout>
    </>
  );
}

export default function DeliveryRiskPage() {
  return (
    <>
      <PageHeader title="Delivery Risk" description="Which items will really hold up the project, ranked, with honest lead-time ranges and suggested actions." actions={<RunAgainButton />} />
      <PipelineGate><Content /></PipelineGate>
    </>
  );
}
