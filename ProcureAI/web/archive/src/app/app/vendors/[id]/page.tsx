"use client";

import * as React from "react";
import { useParams } from "next/navigation";
import { Globe, Mail, Phone, MapPin, ExternalLink, FileText } from "lucide-react";
import { api } from "@/lib/api/client";
import { useApi, usePipeline } from "@/lib/api/hooks";
import type { EvidenceReference } from "@/lib/api/types";
import { useWorkspace } from "@/lib/workspace";
import { Card, CardHeader, CardBody } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button, ButtonLink } from "@/components/ui/button";
import { Tabs } from "@/components/ui/tabs";
import { Table, THead, TH, TR, TD } from "@/components/ui/table";
import { Callout, EmptyState, KV, SkeletonRows } from "@/components/ui/misc";
import { PageHeader } from "@/components/app/page";
import { EvidenceChip } from "@/components/app/evidence";
import { VendorRoleBadge, Unavailable } from "@/components/app/vendor-bits";
import { QualBadge, RiskBadge, SourceTag, RfqStatusBadge, qualOutcome } from "@/components/app/status";
import { formatDate, formatMoney, humanize } from "@/lib/utils";
import type { QualificationStatus } from "@/lib/api/types";

type Tab = "overview" | "catalogue" | "documents" | "history";

const docEvidence = (d: { doc_id: string; source_file: string; page?: number; excerpt?: string | null; title: string }): EvidenceReference => ({
  evidence_id: d.doc_id, source_type: "document", file_name: d.source_file, page: d.page ?? null, record_id: d.doc_id, excerpt: d.excerpt ?? null,
});

export default function VendorProfilePage() {
  const { id } = useParams<{ id: string }>();
  const { data: v, loading, error, reload } = useApi(() => api.vendor(id), [id]);
  const { data: ws } = useWorkspace();
  const pipeline = usePipeline();
  const [tab, setTab] = React.useState<Tab>("overview");

  if (loading) return <Card><SkeletonRows rows={6} /></Card>;
  if (error || !v)
    return <Callout tone={error?.kind === "network" ? "warning" : "danger"} title="Vendor profile unavailable" action={<Button size="sm" variant="outline" onClick={reload}>Retry</Button>}>{error?.message}</Callout>;

  const scorecard = pipeline.data?.steps.vendor_prequalification.result.scorecards.find((s) => s.vendor_id === id);
  const risk = pipeline.data?.steps.delivery_risk.result.risks.find((r) => r.vendor_id === id);
  const rfqs = ws.rfqs.filter((r) => r.vendors.some((x) => x.vendorId === id));
  const pos = ws.purchaseOrders.filter((p) => p.vendorId === id);
  const dels = ws.deliveries.filter((d) => d.vendorId === id);
  const verifiedDocs = v.documents.filter((d) => d.status === "VERIFIED");
  const claimedOnly = v.certifications.filter((c) => !v.documents.some((d) => d.doc_type === "certification" && d.title.includes(c.split(" ")[0]) && d.title.includes(c.split(" ").slice(-1)[0])));
  const docsByType = (t: string) => v.documents.filter((d) => d.doc_type === t);

  return (
    <>
      <PageHeader
        crumbs={[{ label: "Vendors", href: "/app/vendors" }, { label: v.vendor_id }]}
        title={v.company_name}
        badge={<><VendorRoleBadge role={v.role} />{v.source.synthetic && <Badge tone="slate">Synthetic record</Badge>}</>}
        description={v.categories.join(" · ")}
        actions={<ButtonLink href={`/app/rfqs/new?vendor=${v.vendor_id}`}>Invite to RFQ</ButtonLink>}
      />
      <Tabs className="mb-6" value={tab} onChange={setTab} tabs={[
        { value: "overview", label: "Overview" },
        { value: "catalogue", label: "Product catalogue", count: v.products.length },
        { value: "documents", label: "Certifications & documents", count: v.documents.length },
        { value: "history", label: "Transactions & performance", count: rfqs.length + pos.length },
      ]} />

      {tab === "overview" && (
        <div className="grid gap-6 lg:grid-cols-[1fr_1.2fr]">
          <Card>
            <CardHeader title="Company information" action={<SourceTag kind="vendor" />} />
            <CardBody className="divide-y divide-line py-2">
              <KV k="Vendor ID" v={<span className="font-mono">{v.vendor_id}</span>} />
              <KV k={<span className="flex items-center gap-1.5"><Globe className="h-3.5 w-3.5" />Website</span>} v={v.website ? <a href={v.website} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-brand-600 hover:underline">{v.website.replace(/^https?:\/\//, "")}<ExternalLink className="h-3 w-3" /></a> : <Unavailable />} />
              <KV k={<span className="flex items-center gap-1.5"><MapPin className="h-3.5 w-3.5" />Address</span>} v={[v.location, v.country].filter(Boolean).join(", ") || <Unavailable />} />
              <KV k={<span className="flex items-center gap-1.5"><Mail className="h-3.5 w-3.5" />Email</span>} v={v.contact_email ?? <Unavailable />} />
              <KV k={<span className="flex items-center gap-1.5"><Phone className="h-3.5 w-3.5" />Phone</span>} v={v.contact_phone ?? <Unavailable />} />
              <KV k="Registration" v={docsByType("registration").length ? <span className="inline-flex items-center gap-1.5">{docsByType("registration")[0].title.split("–")[0]}<QualBadge s={docsByType("registration")[0].status as QualificationStatus} /></span> : <Unavailable>Not provided</Unavailable>} />
              <KV k="Manufacturer / distributor" v={<VendorRoleBadge role={v.role} />} />
              <KV k="Claimed certifications" v={v.certifications.join(", ") || <Unavailable>None</Unavailable>} />
            </CardBody>
            <div className="border-t border-line px-5 py-3 text-[12px] text-ink-500">Source: <span className="font-mono">{v.source.file}</span> · record {v.source.record_id}</div>
          </Card>
          <div className="space-y-6">
            <Card>
              <CardHeader title="Verification status" description="What is independently evidenced vs. what the vendor has claimed" />
              <CardBody className="space-y-3 text-sm">
                <div className="flex items-center justify-between"><span className="text-ink-500">Documents with verified evidence</span><span className="font-semibold tabular">{verifiedDocs.length} / {v.documents.length}</span></div>
                {claimedOnly.length > 0 && (
                  <Callout tone="warning" title="Claimed but not evidenced">{claimedOnly.join(", ")}: listed by the vendor, but no supporting certificate is on file.</Callout>
                )}
                {(["financial", "safety", "legal"] as const).map((t) => (
                  <div key={t} className="flex items-center justify-between">
                    <span className="text-ink-500">{humanize(t)} documents</span>
                    {docsByType(t).length ? <span className="flex items-center gap-1.5">{docsByType(t).map((d) => <EvidenceChip key={d.doc_id} e={docEvidence(d)} />)}</span> : <Unavailable>Not provided</Unavailable>}
                  </div>
                ))}
              </CardBody>
            </Card>
            <Card>
              <CardHeader title="Agent assessments" description={pipeline.source === "snapshot" ? "From recorded snapshot" : "From the latest agent run"} action={<SourceTag kind={pipeline.source === "snapshot" ? "snapshot" : "agent"} />} />
              <CardBody className="space-y-3 text-sm">
                {scorecard ? (
                  <div className="flex items-center justify-between">
                    <span className="text-ink-500">Prequalification</span>
                    <span className="flex items-center gap-2"><Badge tone={qualOutcome(scorecard).tone}>{qualOutcome(scorecard).label}</Badge><span className="tabular text-ink-500">{scorecard.score}/100</span></span>
                  </div>
                ) : <p className="text-ink-500">Not prequalified in the latest run.</p>}
                {risk ? (
                  <div className="flex items-center justify-between"><span className="text-ink-500">Delivery risk</span><RiskBadge r={risk.risk_category} /></div>
                ) : <p className="text-ink-500">No delivery-risk assessment (no quotation in latest run).</p>}
                {risk?.lead_time && (
                  <div className="flex items-center justify-between"><span className="text-ink-500">Lead-time range</span><span className="font-medium">{risk.lead_time.expected_arrival_window}</span></div>
                )}
              </CardBody>
            </Card>
          </div>
        </div>
      )}

      {tab === "catalogue" && (
        <Card>
          {v.products.length === 0 ? <EmptyState title="No products in catalogue" /> : (
            <Table>
              <THead><tr><TH>Model</TH><TH>Product</TH><TH>Manufacturer</TH><TH>Specifications</TH><TH>Certifications</TH><TH>Datasheet</TH></tr></THead>
              <tbody>
                {v.products.map((p) => (
                  <TR key={p.product_id}>
                    <TD className="font-mono text-[12.5px]">{p.model_number}</TD>
                    <TD>{p.product_name}</TD>
                    <TD>{p.manufacturer}</TD>
                    <TD className="text-[12.5px] text-ink-500">{Object.entries(p.specifications).map(([k, val]) => `${humanize(k)}: ${val}`).join(" · ")}</TD>
                    <TD className="text-[12.5px]">{p.certifications.join(", ")}</TD>
                    <TD>{p.datasheet_ref ? <EvidenceChip e={{ evidence_id: p.product_id, source_type: "document", file_name: p.datasheet_ref }} /> : <Unavailable />}</TD>
                  </TR>
                ))}
              </tbody>
            </Table>
          )}
        </Card>
      )}

      {tab === "documents" && (
        <Card>
          {v.documents.length === 0 ? <EmptyState icon={<FileText className="h-5 w-5" />} title="No documents on file" body="Request registration, certification, safety and financial documents from the vendor." /> : (
            <Table>
              <THead><tr><TH>Type</TH><TH>Document</TH><TH>Issuer</TH><TH>Valid until</TH><TH>Status</TH><TH>Source</TH></tr></THead>
              <tbody>
                {v.documents.map((d) => (
                  <TR key={d.doc_id}>
                    <TD><Badge>{humanize(d.doc_type)}</Badge></TD>
                    <TD>{d.title}</TD>
                    <TD>{d.issuer ?? <Unavailable>Not stated</Unavailable>}</TD>
                    <TD>{d.valid_until ? formatDate(d.valid_until) : <Unavailable>Not stated</Unavailable>}</TD>
                    <TD><QualBadge s={d.status as QualificationStatus} /></TD>
                    <TD><EvidenceChip e={docEvidence(d)} /></TD>
                  </TR>
                ))}
              </tbody>
            </Table>
          )}
        </Card>
      )}

      {tab === "history" && (
        <div className="space-y-6">
          <Card>
            <CardHeader title="Quotations on file" action={<SourceTag kind="vendor" />} />
            {v.quotations.length === 0 ? <EmptyState title="No quotations on file" /> : (
              <Table>
                <THead><tr><TH>Quotation</TH><TH>Model</TH><TH className="text-right">Unit price</TH><TH className="text-right">Delivery</TH><TH>Payment</TH><TH>Source</TH></tr></THead>
                <tbody>{v.quotations.map((q) => (
                  <TR key={q.quotation_id}>
                    <TD className="font-mono text-[12.5px]">{q.quotation_id}</TD><TD>{q.product_model}</TD>
                    <TD className="text-right tabular">{formatMoney(q.unit_price, q.currency)}</TD><TD className="text-right tabular">{q.delivery_days} d</TD>
                    <TD className="text-[12.5px]">{q.payment_terms}</TD>
                    <TD>{q.source_document && <EvidenceChip e={{ evidence_id: q.quotation_id, source_type: "document", file_name: q.source_document, record_id: q.quotation_id }} />}</TD>
                  </TR>
                ))}</tbody>
              </Table>
            )}
          </Card>
          <Card>
            <CardHeader title="RFQs & purchase orders" action={<SourceTag kind="demo" />} />
            {rfqs.length + pos.length === 0 ? <EmptyState title="No previous transactions" /> : (
              <Table>
                <THead><tr><TH>Reference</TH><TH>Product</TH><TH>Status</TH><TH>Date</TH></tr></THead>
                <tbody>
                  {rfqs.map((r) => <TR key={r.id}><TD className="font-mono text-[12.5px]">{r.id}</TD><TD>{r.product}</TD><TD><RfqStatusBadge s={r.status} /></TD><TD>{formatDate(r.sentAt ?? r.createdAt)}</TD></TR>)}
                  {pos.map((p) => <TR key={p.id}><TD className="font-mono text-[12.5px]">{p.id}</TD><TD>{p.product}</TD><TD><Badge tone="green">PO {p.status}</Badge></TD><TD>{formatDate(p.createdAt)}</TD></TR>)}
                </tbody>
              </Table>
            )}
          </Card>
          <Card>
            <CardHeader title="Historical delivery performance" />
            <CardBody>
              {dels.length === 0 && !risk?.lead_time?.drivers.some((d) => d.startsWith("Historical")) ? (
                <p className="text-sm text-ink-500">No delivery history recorded for this vendor. Delivery predictions for this vendor are therefore uncertain.</p>
              ) : (
                <ul className="space-y-2 text-sm">
                  {risk?.lead_time?.evidence.filter((e) => e.source_type === "database").map((e) => (
                    <li key={e.evidence_id} className="flex items-center justify-between gap-3"><span className="text-ink-700">{e.excerpt}</span><SourceTag kind="local_db" /></li>
                  ))}
                  {dels.map((d) => (
                    <li key={d.id} className="flex items-center justify-between gap-3">
                      <span className="text-ink-700">{d.poId}: planned {formatDate(d.originalExpectedArrival)}, now {formatDate(d.expectedArrival)} · {d.receivedQty}/{d.orderedQty} received</span>
                      {new Date(d.expectedArrival) > new Date(d.originalExpectedArrival) ? <Badge tone="red">Delayed</Badge> : <Badge tone="green">On plan</Badge>}
                    </li>
                  ))}
                </ul>
              )}
            </CardBody>
          </Card>
        </div>
      )}
    </>
  );
}
