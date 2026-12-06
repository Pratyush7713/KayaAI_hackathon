"use client";

import * as React from "react";
import { AlertTriangle, Trophy, HelpCircle, Info } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { usePipeline } from "@/lib/api/hooks";
import type { LeveledBid, CommercialDeviation } from "@/lib/api/types";
import { Card, CardHeader, CardBody } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { ButtonLink } from "@/components/ui/button";
import { Callout } from "@/components/ui/misc";
import { PageHeader, PipelineGate, AgentRunStrip, RunAgainButton } from "@/components/app/page";
import { EvidenceList } from "@/components/app/evidence";
import { cn, formatMoney, humanize } from "@/lib/utils";

const Unknown = () => <span className="inline-flex items-center gap-1 text-amber-700"><HelpCircle className="h-3.5 w-3.5" />Unknown</span>;

function money(v: number | null | undefined, excluded?: boolean) {
  if (excluded) return <span className="font-medium text-red-600">Excluded</span>;
  if (v === null || v === undefined) return <Unknown />;
  return <span className="tabular">{formatMoney(v)}</span>;
}

function Content() {
  const { data } = usePipeline();
  const run = data!.steps.bid_leveling;
  const out = run.result;
  const bids = out.leveled_bids;
  const known = bids.filter((b) => b.comparable_total_known && b.comparable_total != null);
  const lowest = known.length ? known.reduce((a, b) => (a.comparable_total! <= b.comparable_total! ? a : b)) : null;
  const devs = (b: LeveledBid) => out.deviations.filter((d) => d.vendor_id === b.vendor_id);
  const excluded = (b: LeveledBid, comp: string) => b.exclusions.some((e) => e.toLowerCase().includes(comp));

  const rows: { label: string; render: (b: LeveledBid) => React.ReactNode; group?: string }[] = [
    { group: "Scope", label: "Quotation", render: (b) => <span className="font-mono text-[12px]">{b.quotation_id}</span> },
    { label: "Quantity", render: (b) => (b.quantity ?? <Unknown />) },
    { label: "Unit price", render: (b) => money(b.unit_price) },
    { group: "Cost build-up", label: "Base total", render: (b) => money(b.base_total) },
    { label: "Taxes", render: (b) => money(b.taxes) },
    { label: "Shipping / transportation", render: (b) => money(b.transportation) },
    { label: "Installation", render: (b) => money(b.installation, b.installation == null && excluded(b, "install")) },
    { label: "Additional / unknown costs", render: (b) => (b.unknown_cost_components.length ? <span className="text-amber-700">{b.unknown_cost_components.map(humanize).join(", ")}</span> : <span className="text-ink-400">None</span>) },
    {
      label: "Total evaluated cost",
      render: (b) => (
        <span className={cn("text-[15px] font-semibold tabular", lowest?.vendor_id === b.vendor_id && "text-emerald-700")}>
          {formatMoney(b.comparable_total)}
          {!b.comparable_total_known && <Badge tone="amber" className="ml-1.5 align-middle">incomplete</Badge>}
          {lowest?.vendor_id === b.vendor_id && <Badge tone="green" className="ml-1.5 align-middle"><Trophy className="h-3 w-3" />Lowest</Badge>}
        </span>
      ),
    },
    { group: "Commercial terms", label: "Delivery time", render: (b) => (b.delivery_days != null ? `${b.delivery_days} days` : <Unknown />) },
    { label: "Warranty", render: (b) => (b.warranty_months != null ? `${b.warranty_months} months` : <Unknown />) },
    { label: "Payment terms", render: (b) => b.payment_terms ?? <Unknown /> },
    { group: "Risks in the fine print", label: "Exclusions", render: (b) => (b.exclusions.length ? <ul className="space-y-0.5">{b.exclusions.map((e) => <li key={e}><Badge tone="red">{e}</Badge></li>)}</ul> : <span className="text-ink-400">None stated</span>) },
    { label: "Conditions", render: (b) => (b.conditions.length ? <ul className="list-disc pl-4 text-[12.5px]">{b.conditions.map((c) => <li key={c} className={/subject to|stock|charged extra/i.test(c) ? "text-amber-700" : ""}>{c}</li>)}</ul> : <span className="text-ink-400">None</span>) },
    { label: "Commercial deviations", render: (b) => (devs(b).length ? <span className="flex flex-col gap-1">{devs(b).map((d, i) => <Sev key={i} d={d} />)}</span> : <span className="text-ink-400">None</span>) },
    { label: "Source", render: (b) => <EvidenceList items={b.evidence} max={2} /> },
  ];

  const chart = bids.map((b) => ({
    name: b.vendor_name.split(" ")[0],
    Base: b.base_total ?? 0,
    Taxes: b.taxes ?? 0,
    Transport: b.transportation ?? 0,
    Installation: b.installation ?? 0,
    incomplete: !b.comparable_total_known,
  }));

  return (
    <>
      <AgentRunStrip run={run} label="Bid Leveling Agent" />
      {out.missing_information.length > 0 && (
        <Callout tone="warning" className="mb-5" title="Missing information prevents a complete comparison">
          <ul className="list-disc pl-4">{out.missing_information.map((m) => <li key={m}>{m}</li>)}</ul>
        </Callout>
      )}

      <Card className="mb-6 overflow-hidden">
        <CardHeader title="Side-by-side comparison" description="All bids normalised to a common scope. Missing costs are shown as Unknown; they are never assumed to be zero." />
        <div className="overflow-x-auto">
          <table className="w-full min-w-[820px] text-sm">
            <thead>
              <tr className="border-b border-line bg-canvas/70">
                <th className="sticky left-0 z-10 w-56 bg-canvas px-4 py-3 text-left text-[12px] font-medium uppercase tracking-wide text-ink-500">Line</th>
                {bids.map((b) => (
                  <th key={b.vendor_id} className={cn("px-4 py-3 text-left align-bottom", lowest?.vendor_id === b.vendor_id && "bg-emerald-50/60")}>
                    <p className="font-semibold text-ink-950">{b.vendor_name}</p>
                    <p className="font-mono text-[11px] font-normal text-ink-400">{b.vendor_id}</p>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <React.Fragment key={r.label}>
                  {r.group && <tr><td colSpan={bids.length + 1} className="bg-surface px-4 pb-1 pt-4 text-[11px] font-semibold uppercase tracking-wider text-ink-400">{r.group}</td></tr>}
                  <tr className={cn("border-b border-line", r.label === "Total evaluated cost" && "bg-canvas/60")}>
                    <td className="sticky left-0 bg-surface px-4 py-2.5 text-ink-500">{r.label}</td>
                    {bids.map((b) => (
                      <td key={b.vendor_id} className={cn("px-4 py-2.5 align-top", lowest?.vendor_id === b.vendor_id && "bg-emerald-50/30")}>{r.render(b)}</td>
                    ))}
                  </tr>
                </React.Fragment>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <div className="grid gap-6 lg:grid-cols-[1.3fr_1fr]">
        <Card>
          <CardHeader title="Cost build-up" description="Stacked by component. A bar is incomplete when a component is unknown or excluded (listed below)." />
          <CardBody className="h-[300px]">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chart} margin={{ left: 10 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e6e9ef" />
                <XAxis dataKey="name" tick={{ fontSize: 12, fill: "#5f6b82" }} axisLine={false} tickLine={false} />
                <YAxis tickFormatter={(v) => `₹${(v / 1e5).toFixed(1)}L`} tick={{ fontSize: 12, fill: "#5f6b82" }} axisLine={false} tickLine={false} />
                <Tooltip formatter={(v) => formatMoney(Number(v))} contentStyle={{ borderRadius: 10, border: "1px solid #e6e9ef", fontSize: 12 }} />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Bar dataKey="Base" stackId="a" fill="#4352d9" />
                <Bar dataKey="Taxes" stackId="a" fill="#8b97f5" />
                <Bar dataKey="Transport" stackId="a" fill="#c7d2fe" />
                <Bar dataKey="Installation" stackId="a" fill="#94a3b8" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </CardBody>
          <div className="border-t border-line px-5 py-2.5 text-[12px] text-ink-500">
            Incomplete totals: {chart.filter((c) => c.incomplete).map((c) => c.name).join(", ") || "none"}
          </div>
        </Card>
        <Card>
          <CardHeader title="Leveling agent's commercial view" />
          <CardBody className="space-y-3 text-sm">
            {out.award_recommendation ? (
              <p>Lowest fully-known comparable cost: <b>{bids.find((b) => b.vendor_id === out.award_recommendation)?.vendor_name}</b></p>
            ) : <p>No vendor has a fully-known comparable cost.</p>}
            <ul className="list-disc pl-5 text-ink-700">{out.award_rationale.map((r) => <li key={r}>{r}</li>)}</ul>
            <Callout tone="info" title="Not an award decision">
              Price is only one input. The Recommendation Engine also weighs technical compliance, prequalification and delivery risk, and a person approves the final award.
            </Callout>
            <ButtonLink href="/app/recommendations" className="w-full justify-center">See full recommendation</ButtonLink>
          </CardBody>
        </Card>
      </div>
    </>
  );
}

function Sev({ d }: { d: CommercialDeviation }) {
  const Icon = d.severity === "info" ? Info : AlertTriangle;
  return (
    <span className={cn("inline-flex items-start gap-1 text-[12.5px]", d.severity === "critical" ? "text-red-600" : d.severity === "warning" ? "text-amber-700" : "text-ink-500")}>
      <Icon className="mt-0.5 h-3.5 w-3.5 shrink-0" />{d.description}
    </span>
  );
}

export default function BidComparisonPage() {
  return (
    <>
      <PageHeader title="Bid Comparison" description="Bids leveled on a common commercial scope by the Bid Leveling Agent." actions={<RunAgainButton />} />
      <PipelineGate><Content /></PipelineGate>
    </>
  );
}
