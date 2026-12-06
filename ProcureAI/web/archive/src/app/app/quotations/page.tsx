"use client";

import * as React from "react";
import { FileText, Play, Eye } from "lucide-react";
import { api } from "@/lib/api/client";
import { useApi, usePipeline } from "@/lib/api/hooks";
import type { RawQuotation } from "@/lib/api/types";
import { useWorkspace } from "@/lib/workspace";
import { useAuth } from "@/lib/auth";
import { can, type Role } from "@/lib/roles";
import { portalToQuotation } from "@/lib/quotes";
import { Card, CardHeader, CardBody } from "@/components/ui/card";
import { Button, ButtonLink } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Select } from "@/components/ui/form";
import { Table, THead, TH, TR, TD } from "@/components/ui/table";
import { Callout, EmptyState, KV, SkeletonRows } from "@/components/ui/misc";
import { Dialog } from "@/components/ui/dialog";
import { PageHeader } from "@/components/app/page";
import { EvidenceChip } from "@/components/app/evidence";
import { SourceTag } from "@/components/app/status";
import { useToast } from "@/components/ui/toast";
import { formatMoney, formatDate } from "@/lib/utils";

export default function QuotationsPage() {
  const { data: ws } = useWorkspace();
  const { user } = useAuth();
  const toast = useToast();
  const pipeline = usePipeline();
  const vendors = useApi(() => api.vendors(), []);
  const [rfqId, setRfqId] = React.useState("RFQ-2026-0141");
  const [open, setOpen] = React.useState<RawQuotation | null>(null);

  const stored = rfqId === "RFQ-2026-0141" ? (vendors.data?.vendors.flatMap((v) => v.quotations) ?? []) : [];
  const portal = ws.portalQuotations.filter((q) => q.rfqId === rfqId && q.status !== "superseded");
  const rfq = ws.rfqs.find((r) => r.id === rfqId);

  const rerun = async () => {
    try {
      const b = await api.demoBundle();
      const pq = portal.filter((q) => q.status === "submitted").map(portalToQuotation);
      const quotations = [...b.quotations.filter((q) => !pq.some((p) => p.vendor_id === q.vendor_id)), ...pq];
      await pipeline.runCustom({ requirement: b.requirement, quotations, submittals: b.submittals, historical_lead_times: b.historical_lead_times });
      toast({ kind: "success", title: "Agents re-ran", body: `${quotations.length} quotations analysed (${pq.length} from the supplier portal).` });
    } catch (e) {
      toast({ kind: "error", title: "Run failed", body: (e as Error).message });
    }
  };

  return (
    <>
      <PageHeader
        title="Quotations"
        description="All quotations received for a request, in their original form, before leveling."
        actions={
          <>
            <Select className="w-64" value={rfqId} onChange={(e) => setRfqId(e.target.value)}>
              {ws.rfqs.map((r) => <option key={r.id} value={r.id}>{r.id} · {r.product}</option>)}
            </Select>
            {rfqId === "RFQ-2026-0141" && can(user?.role as Role, "agents:run") && (
              <Button onClick={rerun} loading={pipeline.running} disabled={pipeline.source === "snapshot"}><Play className="h-4 w-4" /> Analyse with agents</Button>
            )}
          </>
        }
      />
      {portal.length > 0 && rfqId === "RFQ-2026-0141" && (
        <Callout tone="info" className="mb-5" title={`${portal.length} quotation(s) submitted through the supplier portal`}>
          Click <b>Analyse with agents</b> to include them in leveling, risk and recommendation. Portal submissions carry no structured datasheet, so the
          compliance agent will report their technical parameters as missing until a datasheet is reviewed.
        </Callout>
      )}
      <Card>
        <CardHeader title={rfq ? `${rfq.product} · ${rfq.quantity} ${rfq.unit}` : rfqId} description={rfq ? `Deadline ${formatDate(rfq.deadline)} · ${rfq.vendors.length} vendors invited` : undefined} />
        {vendors.loading && rfqId === "RFQ-2026-0141" ? <SkeletonRows rows={4} /> : vendors.error && rfqId === "RFQ-2026-0141" ? (
          <Callout tone="warning" className="m-5">The API is unreachable, so stored quotations can&apos;t be loaded.</Callout>
        ) : stored.length + portal.length === 0 ? (
          <EmptyState icon={<FileText className="h-5 w-5" />} title="No quotations received yet" body="Quotations appear here as vendors respond through the supplier portal." />
        ) : (
          <Table>
            <THead><tr><TH>Quotation</TH><TH>Vendor</TH><TH>Model</TH><TH className="text-right">Unit price</TH><TH className="text-right">Qty</TH><TH className="text-right">Delivery</TH><TH>Warranty</TH><TH>Exclusions</TH><TH>Origin</TH><TH /></tr></THead>
            <tbody>
              {stored.map((q) => (
                <TR key={q.quotation_id}>
                  <TD className="font-mono text-[12.5px]">{q.quotation_id}</TD>
                  <TD className="font-medium">{q.vendor_name}</TD>
                  <TD className="font-mono text-[12.5px]">{q.product_model ?? "—"}</TD>
                  <TD className="text-right tabular">{formatMoney(q.unit_price, q.currency)}</TD>
                  <TD className="text-right tabular">{q.quantity}</TD>
                  <TD className="text-right tabular">{q.delivery_days ?? "—"} d</TD>
                  <TD>{q.warranty_months ? `${q.warranty_months} mo` : "—"}</TD>
                  <TD>{q.exclusions.length ? <Badge tone="amber">{q.exclusions.length} exclusion(s)</Badge> : <span className="text-ink-400">None stated</span>}</TD>
                  <TD><SourceTag kind="vendor" /></TD>
                  <TD className="text-right"><Button size="sm" variant="ghost" onClick={() => setOpen(q)}><Eye className="h-3.5 w-3.5" />Inspect</Button></TD>
                </TR>
              ))}
              {portal.map((q) => (
                <TR key={q.id}>
                  <TD className="font-mono text-[12.5px]">{q.id} <span className="text-ink-400">R{q.revision}</span></TD>
                  <TD className="font-medium">{q.vendorName}</TD>
                  <TD className="font-mono text-[12.5px]">{q.productModel}</TD>
                  <TD className="text-right tabular">{formatMoney(q.unitPrice)}</TD>
                  <TD className="text-right tabular">{q.quantity}</TD>
                  <TD className="text-right tabular">{q.deliveryDays} d</TD>
                  <TD>{q.warrantyMonths} mo</TD>
                  <TD>{q.exclusions.length ? <Badge tone="amber">{q.exclusions.length} exclusion(s)</Badge> : <span className="text-ink-400">None stated</span>}</TD>
                  <TD><Badge tone="blue">Supplier portal</Badge></TD>
                  <TD className="text-right"><Badge tone={q.status === "submitted" ? "green" : "amber"}>{q.status.replace("_", " ")}</Badge></TD>
                </TR>
              ))}
            </tbody>
          </Table>
        )}
      </Card>
      {rfqId === "RFQ-2026-0141" && <div className="mt-4 flex justify-end"><ButtonLink href="/app/bid-comparison">Open bid comparison →</ButtonLink></div>}

      <Dialog open={!!open} onClose={() => setOpen(null)} size="lg" title={open?.quotation_id ?? ""} description={open?.vendor_name}>
        {open && (
          <div className="grid gap-6 md:grid-cols-2">
            <div className="divide-y divide-line">
              <KV k="Product model" v={open.product_model} />
              <KV k="Unit price" v={formatMoney(open.unit_price, open.currency)} />
              <KV k="Base total" v={formatMoney(open.base_total, open.currency)} />
              <KV k={`Taxes${open.tax_rate_pct ? ` (${open.tax_rate_pct}%)` : ""}`} v={formatMoney(open.taxes, open.currency)} />
              <KV k="Transportation" v={open.transportation_included ? "Included" : open.transportation == null ? "Not stated" : formatMoney(open.transportation, open.currency)} />
              <KV k="Installation" v={open.installation_included ? "Included" : open.installation == null ? <span className="text-red-600">Excluded / not priced</span> : formatMoney(open.installation, open.currency)} />
              <KV k="Delivery" v={`${open.delivery_days ?? "—"} days`} />
              <KV k="Warranty" v={`${open.warranty_months ?? "—"} months`} />
              <KV k="Payment terms" v={open.payment_terms} />
              <KV k="Validity" v={open.validity_days ? `${open.validity_days} days` : "Not stated"} />
            </div>
            <div className="space-y-4">
              <CardBody className="rounded-xl border border-line p-4">
                <p className="text-sm font-medium">Exclusions</p>
                <ul className="mt-1 list-disc pl-5 text-sm text-ink-700">{open.exclusions.length ? open.exclusions.map((e) => <li key={e}>{e}</li>) : <li className="list-none pl-0 text-ink-400">None stated</li>}</ul>
                <p className="mt-3 text-sm font-medium">Conditions</p>
                <ul className="mt-1 list-disc pl-5 text-sm text-ink-700">{open.conditions.length ? open.conditions.map((e) => <li key={e}>{e}</li>) : <li className="list-none pl-0 text-ink-400">None stated</li>}</ul>
              </CardBody>
              <div>
                <p className="mb-1.5 text-sm font-medium">Original document</p>
                {open.source_document ? <EvidenceChip e={{ evidence_id: open.quotation_id, source_type: "document", file_name: open.source_document, record_id: open.quotation_id }} /> : <span className="text-sm text-ink-400">No document attached</span>}
              </div>
            </div>
          </div>
        )}
      </Dialog>
    </>
  );
}
