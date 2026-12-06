"use client";

import * as React from "react";
import { useParams } from "next/navigation";
import { useLiveQuery } from "@/lib/live";
import { kaya, d, num, inr } from "@/lib/kaya";
import { PageHeader } from "@/components/app/page-header";
import { Card, CardHeader, CardBody } from "@/components/ui/card";
import { Tabs } from "@/components/ui/tabs";
import { Callout, SkeletonRows } from "@/components/ui/misc";
import { ButtonLink } from "@/components/ui/button";
import { InquiryTag } from "@/components/kaya/tags";
import { VendorStatusTable, PlanCard, OrdersCard } from "@/components/kaya/cards";
import { Bot } from "lucide-react";

export default function InquiryDetail() {
  const { id } = useParams<{ id: string }>();
  const { data: inq, error } = useLiveQuery(() => kaya.inquiry(id), [id]);
  const [tab, setTab] = React.useState<"vendors" | "plan" | "orders" | "rfq" | "timeline">("vendors");
  if (error) return <Callout tone="danger">{error}</Callout>;
  if (!inq) return <SkeletonRows rows={6} />;
  const r = inq.requirement;
  const planGate = inq.gates.find((g) => g.type === "place_order" && g.status === "pending") ?? null;
  return (
    <div>
      <PageHeader
        crumbs={[{ label: "Inquiries", href: "/app/inquiries" }, { label: inq.id }]}
        title={inq.title}
        badge={<InquiryTag s={inq.status} label={inq.status_label} />}
        description={r ? `${r.spec_text} · deliver to ${r.destination.city}, ${r.destination.state} by ${d(r.required_by)} · raised by ${inq.created_by}` : "Collecting details in the assistant."}
        actions={<ButtonLink href="/app/assistant" variant="outline"><Bot className="h-4 w-4" /> Discuss in assistant</ButtonLink>}
      />
      {inq.pending_gate && (
        <Callout tone="warning" className="mb-4" title={`Waiting for approval: ${inq.pending_gate.title}`}>
          {inq.pending_gate.why} Approve it in the assistant{inq.pending_gate.type === "place_order" ? " or on the Plan tab" : ""}.
        </Callout>
      )}
      <Tabs
        className="mb-4"
        value={tab}
        onChange={setTab}
        tabs={[
          { value: "vendors", label: "Vendors & quotations", count: inq.vendors.length },
          { value: "plan", label: "Recommended order" },
          { value: "orders", label: "Orders & delivery", count: inq.orders.length },
          { value: "rfq", label: "RFQ" },
          { value: "timeline", label: "Timeline" },
        ]}
      />
      {tab === "vendors" && (
        <Card><CardBody><VendorStatusTable inquiryId={inq.id} rows={inq.vendors} /></CardBody></Card>
      )}
      {tab === "plan" && (inq.plan ? <PlanCard plan={inq.plan} gate={planGate} inquiryId={inq.id} /> : <Card><CardBody className="text-sm text-ink-500">No recommendation yet. It is prepared once quotations are final (or the response deadline passes).</CardBody></Card>)}
      {tab === "orders" && (inq.orders.length ? <OrdersCard orders={inq.orders} /> : <Card><CardBody className="text-sm text-ink-500">No purchase orders yet.</CardBody></Card>)}
      {tab === "rfq" && (
        <Card>
          <CardHeader title={inq.rfq ? `${inq.rfq.id}${inq.rfq.sent_at ? ` · sent ${d(inq.rfq.sent_at, true)}` : " · draft"}` : "No RFQ yet"} />
          {inq.rfq && (
            <CardBody className="text-[13.5px]">
              <dl className="grid gap-x-8 gap-y-2 sm:grid-cols-2">
                <div><dt className="text-ink-500">Issued by</dt><dd>{inq.rfq.issued_by}</dd></div>
                <div><dt className="text-ink-500">Item</dt><dd>{inq.rfq.item} ({inq.rfq.spec_text})</dd></div>
                <div><dt className="text-ink-500">Quantity</dt><dd>{num(inq.rfq.quantity)} {inq.rfq.unit}</dd></div>
                <div><dt className="text-ink-500">Deliver to / by</dt><dd>{inq.rfq.deliver_to} · {d(inq.rfq.required_by)}</dd></div>
                <div><dt className="text-ink-500">Quotations due</dt><dd>{d(inq.rfq.response_due)}</dd></div>
                <div><dt className="text-ink-500">Internal budget</dt><dd>{inq.rfq.budget_internal ? inr(inq.rfq.budget_internal) : "not stated"} (never shared)</dd></div>
              </dl>
              <p className="mt-4 text-ink-500">Terms</p>
              <ol className="mt-1 list-decimal space-y-1 pl-5">{inq.rfq.terms.map((t) => <li key={t}>{t}</li>)}</ol>
              {inq.rfq.vendor_ids && <p className="mt-4 text-ink-500">Sent to {inq.rfq.vendor_ids.length} vendors: {inq.vendors.map((v) => v.vendor_name).join(", ")}</p>}
            </CardBody>
          )}
        </Card>
      )}
      {tab === "timeline" && (
        <Card>
          <CardBody>
            <ol className="relative space-y-3 border-l border-line pl-5">
              {inq.timeline.map((e, i) => (
                <li key={i} className="text-[13.5px]">
                  <span className="absolute -left-[5px] mt-1.5 h-2.5 w-2.5 rounded-full bg-brand-500" />
                  <p className="text-[12px] text-ink-500">{d(e.at, true)}</p>
                  <p>{e.text}</p>
                </li>
              ))}
            </ol>
            <p className="mt-5 text-[12.5px] text-ink-500">Approvals: {inq.gates.map((g) => `${g.title}: ${g.status}${g.decided_by ? ` by ${g.decided_by}` : ""}`).join(" · ") || "none yet"}</p>
          </CardBody>
        </Card>
      )}
    </div>
  );
}
