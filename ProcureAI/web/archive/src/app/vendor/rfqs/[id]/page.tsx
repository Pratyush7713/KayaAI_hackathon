"use client";

import * as React from "react";
import { useParams, useRouter } from "next/navigation";
import { Send, Upload, FileText, Plus, X } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { useWorkspace } from "@/lib/workspace";
import { useVendorScope } from "@/lib/vendor-scope";
import type { PortalQuotation } from "@/lib/demo/seed";
import { Card, CardHeader, CardBody } from "@/components/ui/card";
import { Button, ButtonLink } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Field, Input, Select, Checkbox } from "@/components/ui/form";
import { Callout, EmptyState, KV } from "@/components/ui/misc";
import { PageHeader } from "@/components/app/page";
import { useToast } from "@/components/ui/toast";
import { formatDate, formatMoney, humanize } from "@/lib/utils";

export default function VendorRfqDetail() {
  const { id } = useParams<{ id: string }>();
  const { user } = useAuth();
  const ws = useWorkspace();
  const s = useVendorScope();
  const toast = useToast();
  const router = useRouter();
  const r = s.rfqs.find((x) => x.id === id);
  const history = s.quotations.filter((q) => q.rfqId === id);
  const current = history.find((q) => q.status !== "superseded");
  const [f, setF] = React.useState({ model: current?.productModel ?? "", manufacturer: current?.manufacturer ?? user?.organization ?? "", unitPrice: current ? String(current.unitPrice) : "", qty: String(r?.quantity ?? ""), tax: String(current?.taxRatePct ?? 18), transport: current?.transportation != null ? String(current.transportation) : "", installation: current?.installation != null ? String(current.installation) : "", instIncluded: current?.installationIncluded ?? false, days: current ? String(current.deliveryDays) : "", payment: current?.paymentTerms ?? r?.paymentTerms ?? "", warranty: current ? String(current.warrantyMonths) : "", datasheet: current?.datasheetName ?? "" });
  const [excl, setExcl] = React.useState<string[]>(current?.exclusions ?? []);
  const [cond, setCond] = React.useState<string[]>(current?.conditions ?? []);
  const [x, setX] = React.useState("");
  const [c, setC] = React.useState("");
  const [err, setErr] = React.useState<string | null>(null);

  // Strict isolation: a vendor can only open RFQs addressed to them.
  if (!r) return <Card><EmptyState title="RFQ not available" body="This RFQ doesn't exist or wasn't sent to your company." action={<ButtonLink href="/vendor/rfqs" variant="outline">Your RFQs</ButtonLink>} /></Card>;
  const closed = ["closed", "cancelled"].includes(r.status);
  const alreadyResponded = r.vendors.find((v) => v.vendorId === s.vendorId)?.status === "responded" && !current;

  const n = (v: string) => Number(v);
  const base = n(f.unitPrice) * n(f.qty);
  const tax = (base * n(f.tax)) / 100;
  const total = base + tax + (f.transport ? n(f.transport) : 0) + (f.instIncluded ? 0 : f.installation ? n(f.installation) : 0);

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!f.model || !(n(f.unitPrice) > 0) || !(n(f.qty) > 0) || !(n(f.days) > 0) || !f.payment || !(n(f.warranty) >= 0)) return setErr("Please complete model, unit price, quantity, delivery days, payment terms and warranty.");
    if (!f.instIncluded && f.installation === "" && !excl.some((e) => /install/i.test(e))) return setErr("State installation: tick 'included', enter a price, or list it under exclusions.");
    setErr(null);
    const q: PortalQuotation = {
      id: `QUO-${s.vendorId}-${r.id.split("-").pop()}-R${(history.length || 0) + 1}`, rfqId: r.id, vendorId: s.vendorId!, vendorName: user!.organization,
      productModel: f.model, manufacturer: f.manufacturer, unitPrice: n(f.unitPrice), quantity: n(f.qty), taxRatePct: n(f.tax),
      transportation: f.transport === "" ? null : n(f.transport), installation: f.instIncluded ? 0 : f.installation === "" ? null : n(f.installation), installationIncluded: f.instIncluded,
      deliveryDays: n(f.days), paymentTerms: f.payment, warrantyMonths: n(f.warranty), exclusions: excl, conditions: cond, datasheetName: f.datasheet || undefined,
      revision: history.length + 1, submittedAt: new Date().toISOString(), status: "submitted",
    };
    ws.addPortalQuotation(q);
    ws.upsertRfq({ ...r, status: r.status === "sent" || r.status === "viewed" ? "quotation_received" : r.status, vendors: r.vendors.map((v) => (v.vendorId === s.vendorId ? { ...v, status: "responded", respondedAt: q.submittedAt } : v)) });
    ws.notify({ kind: "quotation", title: history.length ? "Revised quotation received" : "Quotation received", body: `${user!.organization} submitted ${q.id} for ${r.id}.`, href: `/app/rfqs/${r.id}`, audience: "internal" });
    toast({ kind: "success", title: history.length ? "Revised quotation submitted" : "Quotation submitted", body: "The procurement team has been notified." });
    router.push("/vendor/rfqs");
  };

  return (
    <>
      <PageHeader crumbs={[{ label: "RFQs", href: "/vendor/rfqs" }, { label: r.id }]} title={r.product} badge={<Badge tone={closed ? "slate" : "blue"}>{humanize(r.status)}</Badge>} description={`Quantity ${r.quantity} ${r.unit} · deadline ${formatDate(r.deadline)}`} />
      {current?.status === "revision_requested" && <Callout tone="warning" className="mb-5" title="The buyer requested a revised quotation">{current.clarificationRequest}</Callout>}
      <div className="grid gap-6 lg:grid-cols-[1fr_1.5fr]">
        <Card className="h-fit">
          <CardHeader title="Requirements" />
          <CardBody className="divide-y divide-line py-2">
            {r.specs.map((sp) => <KV key={sp.parameter} k={sp.parameter} v={`${sp.rule === "min" ? "≥ " : sp.rule === "max" ? "≤ " : ""}${sp.value} ${sp.unit ?? ""}`} />)}
            <KV k="Delivery" v={r.deliveryRequirements} />
            <KV k="Payment terms (preferred)" v={r.paymentTerms} />
            <KV k="Warranty" v={r.warranty} />
            <KV k="Conditions" v={r.conditions || "—"} />
          </CardBody>
          {history.length > 0 && (
            <div className="border-t border-line p-5">
              <p className="mb-2 text-sm font-medium">Your submissions</p>
              {history.map((q) => <p key={q.id} className="flex items-center justify-between text-[12.5px]"><span className="font-mono">{q.id}</span><span>{formatMoney(q.unitPrice)} · {formatDate(q.submittedAt)}</span><Badge tone={q.status === "submitted" ? "green" : q.status === "superseded" ? "slate" : "amber"}>{humanize(q.status)}</Badge></p>)}
            </div>
          )}
        </Card>
        {closed ? <Card><EmptyState title="This RFQ is closed" body="Quotations can no longer be submitted." /></Card> : alreadyResponded ? (
          <Card><EmptyState title="Quotation already on file" body="Your quotation for this RFQ was received before the portal was used. Contact the buyer to revise it." /></Card>
        ) : (
          <Card>
            <CardHeader title={current ? `Submit revised quotation (R${history.length + 1})` : "Submit quotation"} description="State every cost and exclusion explicitly. Unstated costs are flagged as unknown, never assumed." />
            <form onSubmit={submit}>
              <CardBody className="space-y-4">
                {err && <Callout tone="danger">{err}</Callout>}
                <div className="grid gap-4 sm:grid-cols-2">
                  <Field label="Product model" required><Input value={f.model} onChange={(e) => setF({ ...f, model: e.target.value })} /></Field>
                  <Field label="Manufacturer" required><Input value={f.manufacturer} onChange={(e) => setF({ ...f, manufacturer: e.target.value })} /></Field>
                  <Field label="Unit price (INR)" required><Input type="number" min={0} value={f.unitPrice} onChange={(e) => setF({ ...f, unitPrice: e.target.value })} /></Field>
                  <Field label="Quantity" required><Input type="number" min={0} value={f.qty} onChange={(e) => setF({ ...f, qty: e.target.value })} /></Field>
                  <Field label="Taxes (GST %)"><Select value={f.tax} onChange={(e) => setF({ ...f, tax: e.target.value })}>{["0", "5", "12", "18", "28"].map((t) => <option key={t}>{t}</option>)}</Select></Field>
                  <Field label="Transportation (INR)" hint="0 if included, empty if not quoted"><Input type="number" min={0} value={f.transport} onChange={(e) => setF({ ...f, transport: e.target.value })} /></Field>
                  <Field label="Installation (INR)"><Input type="number" min={0} value={f.installation} disabled={f.instIncluded} onChange={(e) => setF({ ...f, installation: e.target.value })} /></Field>
                  <div className="flex items-end pb-2"><Checkbox checked={f.instIncluded} onChange={(v) => setF({ ...f, instIncluded: v })} label="Installation included in unit price" /></div>
                  <Field label="Delivery timeline (days from PO)" required><Input type="number" min={0} value={f.days} onChange={(e) => setF({ ...f, days: e.target.value })} /></Field>
                  <Field label="Warranty (months)" required><Input type="number" min={0} value={f.warranty} onChange={(e) => setF({ ...f, warranty: e.target.value })} /></Field>
                  <Field label="Payment terms" required className="sm:col-span-2"><Input value={f.payment} onChange={(e) => setF({ ...f, payment: e.target.value })} /></Field>
                </div>
                <ListInput label="Exclusions" items={excl} setItems={setExcl} value={x} setValue={setX} placeholder="e.g. Site testing" />
                <ListInput label="Conditions" items={cond} setItems={setCond} value={c} setValue={setC} placeholder="e.g. Price valid 30 days" />
                <Field label="Technical datasheet" hint="Attached file name is recorded with the quotation. The file is reviewed by the buyer's technical team.">
                  <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-dashed border-line-strong px-3 py-2.5 text-sm text-ink-500 hover:bg-canvas">
                    {f.datasheet ? <><FileText className="h-4 w-4" />{f.datasheet}</> : <><Upload className="h-4 w-4" />Choose PDF datasheet…</>}
                    <input type="file" accept=".pdf,.docx" hidden onChange={(e) => setF({ ...f, datasheet: e.target.files?.[0]?.name ?? "" })} />
                  </label>
                </Field>
                <div className="rounded-xl bg-canvas p-4 text-sm">
                  <div className="flex justify-between"><span className="text-ink-500">Base</span><span className="tabular">{formatMoney(base || 0)}</span></div>
                  <div className="flex justify-between"><span className="text-ink-500">Taxes</span><span className="tabular">{formatMoney(tax || 0)}</span></div>
                  <div className="mt-1 flex justify-between border-t border-line pt-1 font-semibold"><span>Total price</span><span className="tabular">{formatMoney(total || 0)}</span></div>
                </div>
                <Button type="submit" size="lg" className="w-full justify-center"><Send className="h-4 w-4" />{current ? "Submit revision" : "Submit quotation"}</Button>
              </CardBody>
            </form>
          </Card>
        )}
      </div>
    </>
  );
}

function ListInput({ label, items, setItems, value, setValue, placeholder }: { label: string; items: string[]; setItems: (v: string[]) => void; value: string; setValue: (v: string) => void; placeholder: string }) {
  const add = () => { if (value.trim()) { setItems([...items, value.trim()]); setValue(""); } };
  return (
    <div>
      <p className="mb-1.5 text-[13px] font-medium text-ink-700">{label}</p>
      <div className="flex gap-2"><Input value={value} placeholder={placeholder} onChange={(e) => setValue(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); add(); } }} /><Button type="button" variant="outline" onClick={add}><Plus className="h-4 w-4" /></Button></div>
      <div className="mt-2 flex flex-wrap gap-1.5">{items.map((i, k) => <Badge key={k} tone="amber">{i}<button type="button" onClick={() => setItems(items.filter((_, j) => j !== k))}><X className="h-3 w-3" /></button></Badge>)}</div>
    </div>
  );
}
