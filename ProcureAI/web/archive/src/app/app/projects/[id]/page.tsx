"use client";

import * as React from "react";
import Link from "next/link";
import { useParams, useSearchParams, useRouter } from "next/navigation";
import { MapPin, User, CalendarDays, Wallet, FileText, Plus } from "lucide-react";
import { useWorkspace } from "@/lib/workspace";
import { useAuth } from "@/lib/auth";
import { usePipeline } from "@/lib/api/hooks";
import { can, type Role } from "@/lib/roles";
import { Card, CardHeader, CardBody } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { ButtonLink } from "@/components/ui/button";
import { Tabs } from "@/components/ui/tabs";
import { Table, THead, TH, TR, TD } from "@/components/ui/table";
import { EmptyState, KV, Progress } from "@/components/ui/misc";
import { PageHeader, DemoNote } from "@/components/app/page";
import { StageBadge, RfqStatusBadge } from "@/components/app/status";
import { formatCompact, formatDate, formatMoney, relativeTime } from "@/lib/utils";

type Tab = "overview" | "requests" | "vendors" | "documents" | "quotations" | "pos" | "deliveries" | "activity";

function Inner() {
  const { id } = useParams<{ id: string }>();
  const sp = useSearchParams();
  const router = useRouter();
  const tab = (sp.get("tab") as Tab) || "overview";
  const setTab = (t: Tab) => router.replace(`/app/projects/${id}?tab=${t}`);
  const { data } = useWorkspace();
  const { user } = useAuth();
  const pipeline = usePipeline();
  const p = data.projects.find((x) => x.id === id);
  if (!p) return <Card><EmptyState title="Project not found" body={`No project with id ${id}.`} action={<ButtonLink href="/app/projects" variant="outline">Back to projects</ButtonLink>} /></Card>;

  const reqs = data.requests.filter((r) => r.projectId === id);
  const rfqs = data.rfqs.filter((r) => r.projectId === id);
  const pos = data.purchaseOrders.filter((x) => x.projectId === id);
  const dels = data.deliveries.filter((x) => x.projectId === id);
  const vendors = Array.from(new Map(rfqs.flatMap((r) => r.vendors).map((v) => [v.vendorId, v.vendorName])).entries());
  const committed = pos.reduce((s, x) => s + x.unitPrice * x.quantity * (1 + x.taxRatePct / 100) + x.freight, 0);
  const docs = reqs.flatMap((r) => r.sourceDocuments.map((d) => ({ d, r: r.id })));
  const agentBacked = reqs.some((r) => r.agentBacked);
  const leveled = agentBacked ? pipeline.data?.steps.bid_leveling.result.leveled_bids ?? [] : [];
  const activity = [
    ...reqs.map((r) => ({ at: r.updatedAt, t: `${r.id} moved to ${r.stage.replace(/_/g, " ")}` })),
    ...rfqs.filter((r) => r.sentAt).map((r) => ({ at: r.sentAt!, t: `${r.id} sent to ${r.vendors.length} vendor(s)` })),
    ...pos.filter((x) => x.approvedAt).map((x) => ({ at: x.approvedAt!, t: `${x.id} approved by ${x.approvedBy}` })),
    ...dels.flatMap((d) => d.issues.map((i) => ({ at: i.at, t: `${d.poId}: ${i.text}` }))),
    ...data.approvals.filter((a) => a.projectId === id && a.decidedAt).map((a) => ({ at: a.decidedAt!, t: `${a.title} – ${a.status.replace(/_/g, " ")} by ${a.decidedBy}` })),
  ].sort((a, b) => b.at.localeCompare(a.at));

  return (
    <>
      <PageHeader
        crumbs={[{ label: "Projects", href: "/app/projects" }, { label: p.id }]}
        title={p.name}
        badge={<Badge tone={p.status === "Active" ? "green" : "blue"} dot>{p.status}</Badge>}
        description={p.description}
        actions={can(user?.role as Role, "procurement:create") && <ButtonLink href={`/app/procurement/new?project=${p.id}`}><Plus className="h-4 w-4" /> New request</ButtonLink>}
      />
      <Tabs
        className="mb-6"
        value={tab}
        onChange={setTab}
        tabs={[
          { value: "overview", label: "Overview" },
          { value: "requests", label: "Procurement requests", count: reqs.length },
          { value: "vendors", label: "Vendors", count: vendors.length },
          { value: "documents", label: "Documents", count: docs.length },
          { value: "quotations", label: "Quotations", count: leveled.length },
          { value: "pos", label: "Purchase orders", count: pos.length },
          { value: "deliveries", label: "Delivery tracking", count: dels.length },
          { value: "activity", label: "Activity" },
        ]}
      />

      {tab === "overview" && (
        <div className="grid gap-6 lg:grid-cols-[1fr_1.4fr]">
          <Card>
            <CardHeader title="Project details" />
            <CardBody className="divide-y divide-line py-2">
              <KV k={<span className="flex items-center gap-2"><MapPin className="h-3.5 w-3.5" />Location</span>} v={p.location} />
              <KV k={<span className="flex items-center gap-2"><User className="h-3.5 w-3.5" />Project manager</span>} v={p.manager} />
              <KV k={<span className="flex items-center gap-2"><CalendarDays className="h-3.5 w-3.5" />Start</span>} v={formatDate(p.start)} />
              <KV k={<span className="flex items-center gap-2"><CalendarDays className="h-3.5 w-3.5" />Expected completion</span>} v={formatDate(p.end)} />
              <KV k={<span className="flex items-center gap-2"><Wallet className="h-3.5 w-3.5" />Budget</span>} v={formatCompact(p.budget)} />
              <KV k="Committed (issued POs)" v={formatCompact(committed)} />
            </CardBody>
          </Card>
          <Card>
            <CardHeader title="Procurement progress" description="Each request's position in the workflow" />
            <CardBody className="space-y-4">
              {reqs.length === 0 && <EmptyState title="No procurement requests yet" />}
              {reqs.map((r) => {
                const order = ["requirement_created", "vendor_discovery", "prequalification", "rfq_sent", "quotations_received", "analysis", "approval", "purchase_order", "delivery", "completed"];
                const v = ((order.indexOf(r.stage) + 1) / order.length) * 100;
                return (
                  <div key={r.id}>
                    <div className="mb-1.5 flex items-center justify-between gap-2 text-[13px]">
                      <span className="truncate font-medium">{r.product}</span>
                      <StageBadge s={r.stage} />
                    </div>
                    <Progress value={v} />
                  </div>
                );
              })}
            </CardBody>
          </Card>
        </div>
      )}

      {tab === "requests" && (
        <Card>
          <Table>
            <THead><tr><TH>Request</TH><TH>Product</TH><TH className="text-right">Qty</TH><TH className="text-right">Budget</TH><TH>Required by</TH><TH>Stage</TH><TH>Next step</TH></tr></THead>
            <tbody>
              {reqs.map((r) => (
                <TR key={r.id}>
                  <TD className="font-mono text-[12px]">{r.id}</TD>
                  <TD>{r.product}<p className="text-[12px] text-ink-400">{r.specs.map((s) => `${s.parameter} ${s.rule === "min" ? "≥" : ""}${s.value}${s.unit ?? ""}`).join(" · ")}</p></TD>
                  <TD className="text-right tabular">{r.quantity.toLocaleString()} {r.unit}</TD>
                  <TD className="text-right tabular">{formatCompact(r.budget)}</TD>
                  <TD className="whitespace-nowrap">{formatDate(r.requiredBy)}</TD>
                  <TD><StageBadge s={r.stage} /></TD>
                  <TD>
                    {r.agentBacked ? <ButtonLink href="/app/recommendations" size="sm" variant="subtle">Review analysis</ButtonLink>
                      : r.stage === "vendor_discovery" ? <ButtonLink href={`/app/discovery?q=${encodeURIComponent(r.category)}`} size="sm" variant="outline">Discover vendors</ButtonLink>
                      : r.stage === "requirement_created" ? <ButtonLink href={`/app/rfqs/new?request=${r.id}`} size="sm" variant="outline">Create RFQ</ButtonLink>
                      : r.stage === "delivery" ? <ButtonLink href="/app/deliveries" size="sm" variant="outline">Track</ButtonLink>
                      : <ButtonLink href="/app/rfqs" size="sm" variant="outline">View RFQ</ButtonLink>}
                  </TD>
                </TR>
              ))}
            </tbody>
          </Table>
        </Card>
      )}

      {tab === "vendors" && (
        <Card>
          {vendors.length === 0 ? <EmptyState title="No vendors invited yet" /> : (
            <Table>
              <THead><tr><TH>Vendor</TH><TH>RFQs</TH><TH>POs</TH><TH /></tr></THead>
              <tbody>
                {vendors.map(([vid, name]) => (
                  <TR key={vid}>
                    <TD><span className="font-medium">{name}</span><p className="font-mono text-[11.5px] text-ink-400">{vid}</p></TD>
                    <TD>{rfqs.filter((r) => r.vendors.some((v) => v.vendorId === vid)).map((r) => r.id).join(", ")}</TD>
                    <TD>{pos.filter((x) => x.vendorId === vid).map((x) => x.id).join(", ") || "—"}</TD>
                    <TD className="text-right"><ButtonLink href={`/app/vendors/${vid}`} size="sm" variant="ghost">Profile</ButtonLink></TD>
                  </TR>
                ))}
              </tbody>
            </Table>
          )}
        </Card>
      )}

      {tab === "documents" && (
        <Card>
          {docs.length === 0 ? <EmptyState title="No documents attached to this project's requests" action={<ButtonLink href="/app/documents" variant="outline">Open document library</ButtonLink>} /> : (
            <ul className="divide-y divide-line">
              {docs.map(({ d, r }) => (
                <li key={d + r} className="flex items-center justify-between px-5 py-3 text-sm">
                  <span className="flex items-center gap-2"><FileText className="h-4 w-4 text-ink-400" />{d}</span>
                  <span className="font-mono text-[12px] text-ink-500">{r}</span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}

      {tab === "quotations" && (
        <Card>
          {leveled.length === 0 ? (
            <EmptyState title="No quotations analysed for this project" body={agentBacked ? "Run the agents from Bid Comparison." : "Quotations appear here after an RFQ receives responses and the agents analyse them."} />
          ) : (
            <Table>
              <THead><tr><TH>Quotation</TH><TH>Vendor</TH><TH className="text-right">Comparable total</TH><TH className="text-right">Delivery</TH><TH /></tr></THead>
              <tbody>
                {leveled.map((b) => (
                  <TR key={b.quotation_id}>
                    <TD className="font-mono text-[12px]">{b.quotation_id}</TD>
                    <TD>{b.vendor_name}</TD>
                    <TD className="text-right tabular">{formatMoney(b.comparable_total)}{!b.comparable_total_known && <Badge tone="amber" className="ml-2">incomplete</Badge>}</TD>
                    <TD className="text-right tabular">{b.delivery_days ?? "—"} d</TD>
                    <TD className="text-right"><ButtonLink href="/app/bid-comparison" size="sm" variant="ghost">Compare</ButtonLink></TD>
                  </TR>
                ))}
              </tbody>
            </Table>
          )}
        </Card>
      )}

      {tab === "pos" && (
        <Card>
          {pos.length === 0 ? <EmptyState title="No purchase orders yet" /> : (
            <Table>
              <THead><tr><TH>PO</TH><TH>Vendor</TH><TH>Product</TH><TH className="text-right">Value</TH><TH>Status</TH></tr></THead>
              <tbody>
                {pos.map((x) => (
                  <TR key={x.id}>
                    <TD><Link href={`/app/purchase-orders/${x.id}`} className="font-mono text-[12px] hover:text-brand-600">{x.id}</Link></TD>
                    <TD>{x.vendorName}</TD>
                    <TD>{x.product}</TD>
                    <TD className="text-right tabular">{formatMoney(x.unitPrice * x.quantity)}</TD>
                    <TD><Badge tone={x.status === "issued" ? "green" : "amber"}>{x.status.replace(/_/g, " ")}</Badge></TD>
                  </TR>
                ))}
              </tbody>
            </Table>
          )}
        </Card>
      )}

      {tab === "deliveries" && (
        <Card>
          {dels.length === 0 ? <EmptyState title="No deliveries in progress" /> : (
            <Table>
              <THead><tr><TH>PO</TH><TH>Product</TH><TH>Received</TH><TH>Required on site</TH><TH>Expected arrival</TH><TH>Issues</TH></tr></THead>
              <tbody>
                {dels.map((d) => (
                  <TR key={d.id}>
                    <TD className="font-mono text-[12px]">{d.poId}</TD>
                    <TD>{d.product}</TD>
                    <TD className="tabular">{d.receivedQty}/{d.orderedQty}</TD>
                    <TD>{formatDate(d.requiredOnSite)}</TD>
                    <TD className={new Date(d.expectedArrival) > new Date(d.requiredOnSite) ? "font-medium text-red-600" : ""}>{formatDate(d.expectedArrival)}</TD>
                    <TD>{d.issues.length ? <Badge tone="red">{d.issues.length} issue(s)</Badge> : <Badge tone="green">On track</Badge>}</TD>
                  </TR>
                ))}
              </tbody>
            </Table>
          )}
        </Card>
      )}

      {tab === "activity" && (
        <Card>
          <ul className="divide-y divide-line">
            {activity.map((a, i) => (
              <li key={i} className="flex items-start justify-between gap-4 px-5 py-3 text-[13px]">
                <span className="text-ink-900">{a.t}</span>
                <span className="shrink-0 text-ink-400">{relativeTime(a.at)}</span>
              </li>
            ))}
            {rfqs.length > 0 && (
              <li className="px-5 py-3 text-[12.5px] text-ink-500">
                RFQs: {rfqs.map((r) => <span key={r.id} className="mr-2 inline-flex items-center gap-1">{r.id}<RfqStatusBadge s={r.status} /></span>)}
              </li>
            )}
          </ul>
        </Card>
      )}
      <DemoNote />
    </>
  );
}

export default function ProjectWorkspace() {
  return (
    <React.Suspense>
      <Inner />
    </React.Suspense>
  );
}
