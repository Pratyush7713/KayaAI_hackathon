"use client";

import * as React from "react";
import { Download } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis, PieChart, Pie, Cell } from "recharts";
import { usePipeline } from "@/lib/api/hooks";
import { useWorkspace } from "@/lib/workspace";
import { poTotal } from "@/lib/po";
import { Card, CardHeader, CardBody } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/misc";
import { PageHeader } from "@/components/app/page";
import { SourceTag } from "@/components/app/status";
import { formatMoney } from "@/lib/utils";

const C = { brand: "#4352d9", brand2: "#8b97f5", brand3: "#c7d2fe", slate: "#94a3b8", green: "#10b981", amber: "#f59e0b", red: "#ef4444" };
const tt = { contentStyle: { borderRadius: 10, border: "1px solid #e6e9ef", fontSize: 12 } };
const ax = { tick: { fontSize: 12, fill: "#5f6b82" }, axisLine: false, tickLine: false };

function downloadCsv(name: string, rows: (string | number | null | undefined)[][]) {
  const csv = rows.map((r) => r.map((c) => `"${String(c ?? "").replace(/"/g, '""')}"`).join(",")).join("\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
  a.download = name;
  a.click();
}

export default function ReportsPage() {
  const { data: p, source } = usePipeline();
  const { data: ws } = useWorkspace();
  const tag = <SourceTag kind={source === "snapshot" ? "snapshot" : "agent"} />;

  const scores = p?.steps.recommendation.result.ranked_vendors.map((v) => ({ name: v.vendor_name.split(" ")[0], Technical: v.technical_score, Commercial: v.commercial_score, Delivery: v.delivery_score, Qualification: v.qualification_score })) ?? [];
  const costs = p?.steps.bid_leveling.result.leveled_bids.map((b) => ({ name: b.vendor_name.split(" ")[0], cost: b.comparable_total ?? 0, known: b.comparable_total_known })) ?? [];
  const riskCounts = ["LOW", "MEDIUM", "HIGH", "CRITICAL"].map((k) => ({ name: k, value: p?.steps.delivery_risk.result.risks.filter((r) => r.risk_category === k).length ?? 0 })).filter((x) => x.value);
  const spend = ws.projects.map((pr) => ({ name: pr.name.replace("Demo ", "").split(" ").slice(0, 3).join(" "), Budget: pr.budget, Committed: ws.purchaseOrders.filter((x) => x.projectId === pr.id && x.status !== "cancelled").reduce((s, x) => s + poTotal(x).total, 0) }));
  const rfqRates = ws.rfqs.map((r) => ({ name: r.id.replace("RFQ-2026-", "#"), Invited: r.vendors.length, Responded: r.vendors.filter((v) => v.status === "responded").length }));

  return (
    <>
      <PageHeader
        title="Reports"
        description="Procurement analytics across agent outputs and workspace records."
        actions={p && (
          <Button variant="outline" onClick={() => downloadCsv(`bid-leveling-${p.requirement_id}.csv`, [
            ["Vendor", "Quotation", "Unit price", "Base", "Taxes", "Transport", "Installation", "Evaluated total", "Complete", "Delivery days", "Warranty months", "Payment", "Exclusions"],
            ...p.steps.bid_leveling.result.leveled_bids.map((b) => [b.vendor_name, b.quotation_id, b.unit_price, b.base_total, b.taxes, b.transportation, b.installation, b.comparable_total, b.comparable_total_known ? "yes" : "no", b.delivery_days, b.warranty_months, b.payment_terms, b.exclusions.join("; ")]),
          ])}><Download className="h-4 w-4" /> Export bid leveling CSV</Button>
        )}
      />
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title="Recommendation score breakdown" description={p?.requirement_id} action={tag} />
          <CardBody className="h-[300px]">
            {scores.length ? (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={scores}><CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e6e9ef" /><XAxis dataKey="name" {...ax} /><YAxis domain={[0, 100]} {...ax} /><Tooltip {...tt} /><Legend wrapperStyle={{ fontSize: 12 }} />
                  <Bar dataKey="Technical" fill={C.brand} radius={[3, 3, 0, 0]} /><Bar dataKey="Commercial" fill={C.brand2} radius={[3, 3, 0, 0]} /><Bar dataKey="Delivery" fill={C.brand3} radius={[3, 3, 0, 0]} /><Bar dataKey="Qualification" fill={C.slate} radius={[3, 3, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            ) : <EmptyState title="No agent run yet" />}
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Evaluated cost by vendor" description="Amber bars are incomplete totals (some cost unknown)" action={tag} />
          <CardBody className="h-[300px]">
            {costs.length ? (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={costs}><CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e6e9ef" /><XAxis dataKey="name" {...ax} /><YAxis tickFormatter={(v) => `₹${(v / 1e5).toFixed(1)}L`} {...ax} /><Tooltip {...tt} formatter={(v) => formatMoney(Number(v))} />
                  <Bar dataKey="cost" name="Evaluated cost" radius={[4, 4, 0, 0]}>{costs.map((c) => <Cell key={c.name} fill={c.known ? C.brand : C.amber} />)}</Bar>
                </BarChart>
              </ResponsiveContainer>
            ) : <EmptyState title="No agent run yet" />}
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Delivery risk distribution" action={tag} />
          <CardBody className="h-[280px]">
            {riskCounts.length ? (
              <ResponsiveContainer width="100%" height="100%">
                <PieChart><Pie data={riskCounts} dataKey="value" nameKey="name" innerRadius={60} outerRadius={95} paddingAngle={2}>{riskCounts.map((r) => <Cell key={r.name} fill={{ LOW: C.green, MEDIUM: C.amber, HIGH: C.red, CRITICAL: "#991b1b" }[r.name]} />)}</Pie><Tooltip {...tt} /><Legend wrapperStyle={{ fontSize: 12 }} /></PieChart>
              </ResponsiveContainer>
            ) : <EmptyState title="No risk data" />}
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Budget vs. committed spend" description="Issued & pending POs per project" action={<SourceTag kind="demo" />} />
          <CardBody className="h-[280px]">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={spend} layout="vertical" margin={{ left: 30 }}><CartesianGrid strokeDasharray="3 3" horizontal={false} stroke="#e6e9ef" /><XAxis type="number" tickFormatter={(v) => `₹${(v / 1e7).toFixed(0)}Cr`} {...ax} /><YAxis type="category" dataKey="name" width={120} {...ax} /><Tooltip {...tt} formatter={(v) => formatMoney(Number(v))} /><Legend wrapperStyle={{ fontSize: 12 }} />
                <Bar dataKey="Budget" fill={C.brand3} radius={[0, 3, 3, 0]} /><Bar dataKey="Committed" fill={C.brand} radius={[0, 3, 3, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </CardBody>
        </Card>
        <Card className="lg:col-span-2">
          <CardHeader title="RFQ response rates" action={<SourceTag kind="demo" />} />
          <CardBody className="h-[240px]">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={rfqRates}><CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e6e9ef" /><XAxis dataKey="name" {...ax} /><YAxis allowDecimals={false} {...ax} /><Tooltip {...tt} /><Legend wrapperStyle={{ fontSize: 12 }} />
                <Bar dataKey="Invited" fill={C.brand3} radius={[3, 3, 0, 0]} /><Bar dataKey="Responded" fill={C.green} radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </CardBody>
        </Card>
      </div>
    </>
  );
}
