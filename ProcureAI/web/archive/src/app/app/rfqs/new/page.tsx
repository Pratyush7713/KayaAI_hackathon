"use client";

import * as React from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowLeft, ArrowRight, Send, Save } from "lucide-react";
import { useWorkspace } from "@/lib/workspace";
import { useAuth } from "@/lib/auth";
import { api } from "@/lib/api/client";
import { useApi, usePipeline } from "@/lib/api/hooks";
import { can, type Role } from "@/lib/roles";
import type { Rfq } from "@/lib/demo/seed";
import { Card, CardHeader, CardBody } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Field, Input, Select, Textarea, Checkbox } from "@/components/ui/form";
import { Callout, EmptyState } from "@/components/ui/misc";
import { Table, THead, TH, TR, TD } from "@/components/ui/table";
import { PageHeader } from "@/components/app/page";
import { VendorRoleBadge } from "@/components/app/vendor-bits";
import { Badge as B, type Tone } from "@/components/ui/badge";
import { qualOutcome } from "@/components/app/status";
import { useToast } from "@/components/ui/toast";
import { addDays, cn, formatDate } from "@/lib/utils";

function Inner() {
  const sp = useSearchParams();
  const router = useRouter();
  const toast = useToast();
  const { user } = useAuth();
  const { data, upsertRfq, setStage, notify } = useWorkspace();
  const pipeline = usePipeline();
  const vendorsApi = useApi(() => api.vendors(), []);
  const [step, setStep] = React.useState(1);
  const [reqId, setReqId] = React.useState(sp.get("request") ?? "");
  const [selected, setSelected] = React.useState<string[]>(sp.get("vendor") ? [sp.get("vendor")!] : []);
  const req = data.requests.find((r) => r.id === reqId);
  const [form, setForm] = React.useState({ deadline: addDays(new Date().toISOString(), 14).slice(0, 10), paymentTerms: "Net 30", warranty: "Minimum 24 months", delivery: "", conditions: "Submit technical datasheet with test certificates. State all exclusions explicitly." });

  React.useEffect(() => {
    if (req) setForm((f) => ({ ...f, delivery: `${req.requiredBy ? `By ${formatDate(req.requiredBy)}` : "As per schedule"} to ${req.deliveryLocation}` }));
  }, [req]);

  const vendors = vendorsApi.data?.vendors ?? [];
  const relevant = req ? vendors.filter((v) => v.categories.some((c) => c.includes(req.category) || req.category.includes(c))) : [];
  const others = req ? vendors.filter((v) => !relevant.includes(v)) : [];
  const scorecards = pipeline.data?.steps.vendor_prequalification.result.scorecards ?? [];

  const create = (status: Rfq["status"]) => {
    if (!req) return;
    const id = `RFQ-${new Date().getFullYear()}-${String(Math.floor(Math.random() * 9000) + 1000)}`;
    const approved = status === "sent";
    const rfq: Rfq = {
      id, requestId: req.id, projectId: req.projectId, product: req.product, quantity: req.quantity, unit: req.unit, specs: req.specs,
      deliveryRequirements: form.delivery, deadline: form.deadline, paymentTerms: form.paymentTerms, warranty: form.warranty, conditions: form.conditions,
      status, vendors: selected.map((vid) => ({ vendorId: vid, vendorName: vendors.find((v) => v.vendor_id === vid)?.company_name ?? vid, status: approved ? "sent" : "not_sent" })),
      createdAt: new Date().toISOString(), createdBy: user?.name ?? "—", ...(approved ? { approvedBy: user?.name, sentAt: new Date().toISOString() } : {}), demo: false,
    };
    upsertRfq(rfq);
    if (approved) {
      setStage(req.id, "rfq_sent");
      rfq.vendors.forEach((v) => notify({ kind: "system", title: "New RFQ received", body: `${id} – ${req.product} × ${req.quantity}. Deadline ${formatDate(form.deadline)}.`, href: `/vendor/rfqs/${id}`, audience: v.vendorId }));
    }
    toast({ kind: "success", title: approved ? "RFQ approved and distributed" : status === "pending_approval" ? "Submitted for approval" : "Draft saved", body: approved ? `Delivered to ${selected.length} vendor(s) via the supplier portal.` : undefined });
    router.push(`/app/rfqs/${id}`);
  };

  return (
    <>
      <PageHeader crumbs={[{ label: "RFQs", href: "/app/rfqs" }, { label: "New" }]} title="Create RFQ" description="Select a requirement, shortlist vendors, then review the generated RFQ before distribution." />
      <ol className="mb-6 flex flex-wrap gap-3 text-[13px]">
        {["Requirement", "Shortlist vendors", "RFQ details", "Review & approve"].map((l, i) => (
          <li key={l} className={cn("flex items-center gap-2 font-medium", step >= i + 1 ? "text-ink-900" : "text-ink-400")}>
            <span className={cn("flex h-6 w-6 items-center justify-center rounded-full text-[12px]", step > i + 1 ? "bg-brand-600 text-white" : step === i + 1 ? "bg-ink-900 text-white" : "bg-ink-900/[0.06]")}>{i + 1}</span>{l}
            {i < 3 && <span className="ml-1 h-px w-6 bg-line-strong" />}
          </li>
        ))}
      </ol>

      {step === 1 && (
        <Card>
          <CardHeader title="Select a procurement requirement" />
          <Table>
            <THead><tr><TH /><TH>Request</TH><TH>Product</TH><TH className="text-right">Qty</TH><TH>Specs</TH><TH>Required by</TH></tr></THead>
            <tbody>
              {data.requests.filter((r) => !["purchase_order", "delivery", "completed"].includes(r.stage)).map((r) => (
                <TR key={r.id} className={cn("cursor-pointer", reqId === r.id && "bg-brand-50/50")} onClick={() => setReqId(r.id)}>
                  <TD><input type="radio" checked={reqId === r.id} onChange={() => setReqId(r.id)} className="accent-brand-600" /></TD>
                  <TD className="font-mono text-[12.5px]">{r.id}</TD><TD>{r.product}</TD>
                  <TD className="text-right tabular">{r.quantity} {r.unit}</TD>
                  <TD className="text-[12px] text-ink-500">{r.specs.map((s) => `${s.parameter} ${s.rule === "min" ? "≥ " : ""}${s.value}${s.unit ?? ""}`).join(" · ")}</TD>
                  <TD>{formatDate(r.requiredBy)}</TD>
                </TR>
              ))}
            </tbody>
          </Table>
          <div className="flex justify-end border-t border-line p-4"><Button disabled={!req} onClick={() => setStep(2)}>Next <ArrowRight className="h-4 w-4" /></Button></div>
        </Card>
      )}

      {step === 2 && req && (
        <Card>
          <CardHeader title="Shortlist vendors" description={`Vendors in the local database whose categories match “${req.category}”. Prequalification outcomes come from the latest agent run, where available.`} />
          {vendorsApi.error ? <Callout tone="warning" className="m-5">Vendor database unavailable – start the API.</Callout> : (
            <Table>
              <THead><tr><TH /><TH>Vendor</TH><TH>Type</TH><TH>Categories</TH><TH>Prequalification</TH></tr></THead>
              <tbody>
                {[...relevant, ...others].map((v) => {
                  const sc = scorecards.find((s) => s.vendor_id === v.vendor_id);
                  const out = sc ? qualOutcome(sc) : null;
                  const off = !relevant.includes(v);
                  return (
                    <TR key={v.vendor_id} className={off ? "opacity-60" : ""}>
                      <TD><Checkbox checked={selected.includes(v.vendor_id)} onChange={(c) => setSelected((s) => (c ? [...s, v.vendor_id] : s.filter((x) => x !== v.vendor_id)))} /></TD>
                      <TD><span className="font-medium">{v.company_name}</span>{off && <p className="text-[11.5px] text-amber-700">Category mismatch</p>}</TD>
                      <TD><VendorRoleBadge role={v.role} /></TD>
                      <TD className="text-[12.5px] text-ink-500">{v.categories.join(", ")}</TD>
                      <TD>{out ? <B tone={out.tone as Tone}>{out.label}</B> : <span className="text-[12px] text-ink-400">Not assessed</span>}</TD>
                    </TR>
                  );
                })}
              </tbody>
            </Table>
          )}
          {selected.some((id) => { const sc = scorecards.find((s) => s.vendor_id === id); return sc && ["Fail", "Insufficient Evidence"].includes(qualOutcome(sc).label); }) && (
            <Callout tone="warning" className="mx-5 mb-4">You selected a vendor that failed or has insufficient prequalification evidence. You may still invite them, but the decision will be recorded.</Callout>
          )}
          <div className="flex justify-between border-t border-line p-4"><Button variant="outline" onClick={() => setStep(1)}><ArrowLeft className="h-4 w-4" />Back</Button><Button disabled={!selected.length} onClick={() => setStep(3)}>Next <ArrowRight className="h-4 w-4" /></Button></div>
        </Card>
      )}

      {step === 3 && req && (
        <Card>
          <CardHeader title="RFQ details" description="Pre-filled from the requirement. Edit as needed." />
          <CardBody className="grid gap-4 md:grid-cols-2">
            <Field label="Submission deadline" required><Input type="date" value={form.deadline} onChange={(e) => setForm({ ...form, deadline: e.target.value })} /></Field>
            <Field label="Payment terms"><Select value={form.paymentTerms} onChange={(e) => setForm({ ...form, paymentTerms: e.target.value })}>{["Net 30", "Net 45", "30% advance, 70% against delivery", "100% against delivery", "Letter of credit"].map((x) => <option key={x}>{x}</option>)}</Select></Field>
            <Field label="Warranty requirement"><Input value={form.warranty} onChange={(e) => setForm({ ...form, warranty: e.target.value })} /></Field>
            <Field label="Delivery requirements"><Input value={form.delivery} onChange={(e) => setForm({ ...form, delivery: e.target.value })} /></Field>
            <Field label="Additional conditions" className="md:col-span-2"><Textarea value={form.conditions} onChange={(e) => setForm({ ...form, conditions: e.target.value })} /></Field>
          </CardBody>
          <div className="flex justify-between border-t border-line p-4"><Button variant="outline" onClick={() => setStep(2)}><ArrowLeft className="h-4 w-4" />Back</Button><Button onClick={() => setStep(4)}>Review <ArrowRight className="h-4 w-4" /></Button></div>
        </Card>
      )}

      {step === 4 && req && (
        <div className="grid gap-6 lg:grid-cols-[1.5fr_1fr]">
          <Card>
            <CardHeader title="Request for Quotation — preview" description={`${req.product} · ${data.projects.find((p) => p.id === req.projectId)?.name}`} />
            <CardBody className="space-y-5 text-sm">
              <div className="grid grid-cols-2 gap-4">
                <div><p className="text-ink-500">Quantity</p><p className="font-medium">{req.quantity} {req.unit}</p></div>
                <div><p className="text-ink-500">Deadline</p><p className="font-medium">{formatDate(form.deadline)}</p></div>
                <div><p className="text-ink-500">Delivery</p><p className="font-medium">{form.delivery}</p></div>
                <div><p className="text-ink-500">Payment terms</p><p className="font-medium">{form.paymentTerms}</p></div>
                <div><p className="text-ink-500">Warranty</p><p className="font-medium">{form.warranty}</p></div>
                <div><p className="text-ink-500">Certifications</p><p className="font-medium">{req.certifications.join(", ") || "—"}</p></div>
              </div>
              <div>
                <p className="mb-2 font-medium">Technical specifications</p>
                <div className="overflow-hidden rounded-lg border border-line">
                  <Table><THead><tr><TH>Parameter</TH><TH>Requirement</TH></tr></THead><tbody>{req.specs.map((s) => <TR key={s.parameter}><TD>{s.parameter}</TD><TD>{s.rule === "min" ? "≥ " : s.rule === "max" ? "≤ " : ""}{s.value} {s.unit}</TD></TR>)}</tbody></Table>
                </div>
              </div>
              <div><p className="font-medium">Conditions</p><p className="mt-1 text-ink-700">{form.conditions}</p></div>
            </CardBody>
          </Card>
          <Card className="h-fit">
            <CardHeader title="Distribution" />
            <CardBody className="space-y-4">
              <ul className="space-y-1.5 text-sm">{selected.map((id) => <li key={id} className="flex items-center justify-between"><span>{vendors.find((v) => v.vendor_id === id)?.company_name}</span><Badge>{id}</Badge></li>)}</ul>
              <Callout tone="info">Approved RFQs are delivered to each vendor&apos;s KiviAI supplier portal. Email delivery is not connected in this prototype.</Callout>
              {can(user?.role as Role, "rfq:approve_distribution") ? (
                <Button className="w-full justify-center" onClick={() => create("sent")}><Send className="h-4 w-4" /> Approve &amp; distribute</Button>
              ) : (
                <Button className="w-full justify-center" onClick={() => create("pending_approval")}>Submit for approval</Button>
              )}
              <Button variant="outline" className="w-full justify-center" onClick={() => create("draft")}><Save className="h-4 w-4" /> Save as draft</Button>
              <Button variant="ghost" className="w-full justify-center" onClick={() => setStep(3)}><ArrowLeft className="h-4 w-4" />Back</Button>
            </CardBody>
          </Card>
        </div>
      )}
      {!data.requests.length && <EmptyState title="No requirements yet" />}
    </>
  );
}

export default function NewRfqPage() {
  return <React.Suspense><Inner /></React.Suspense>;
}
