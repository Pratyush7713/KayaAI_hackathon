"use client";

import * as React from "react";
import { CheckCircle2, Circle, Clock, AlertTriangle, PackageX, PackageMinus, CalendarX, Pencil, Upload } from "lucide-react";
import { useWorkspace } from "@/lib/workspace";
import { useAuth } from "@/lib/auth";
import { can, type Role } from "@/lib/roles";
import { deliveryFlags } from "@/lib/po";
import { Card, CardHeader, CardBody } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { EmptyState, Progress } from "@/components/ui/misc";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { PageHeader, DemoNote } from "@/components/app/page";
import { useToast } from "@/components/ui/toast";
import { cn, formatDate, relativeTime } from "@/lib/utils";

const issueIcon = { delay: Clock, partial: PackageMinus, missing: PackageX, damaged: AlertTriangle, date_change: CalendarX };

export default function DeliveriesPage() {
  const ws = useWorkspace();
  const { user } = useAuth();
  const toast = useToast();
  const [sel, setSel] = React.useState(ws.data.deliveries[0]?.id);
  const [edit, setEdit] = React.useState(false);
  const d = ws.data.deliveries.find((x) => x.id === sel) ?? ws.data.deliveries[0];
  const canUpdate = can(user?.role as Role, "delivery:update");
  const [form, setForm] = React.useState({ event: "", actual: "", expectedArrival: "", received: "", damaged: "", issueType: "", note: "" });

  React.useEffect(() => {
    if (d) setForm({ event: "", actual: new Date().toISOString().slice(0, 10), expectedArrival: d.expectedArrival, received: String(d.receivedQty), damaged: String(d.damagedQty), issueType: "", note: "" });
  }, [d, edit]);

  const save = () => {
    if (!d) return;
    const now = new Date().toISOString();
    const issues = [...d.issues];
    if (form.expectedArrival !== d.expectedArrival) issues.push({ type: "date_change", text: `Expected arrival changed from ${formatDate(d.expectedArrival)} to ${formatDate(form.expectedArrival)}.`, at: now });
    const rec = Number(form.received), dmg = Number(form.damaged);
    if (rec !== d.receivedQty && rec < d.orderedQty && rec > 0) issues.push({ type: "partial", text: `Partial delivery: ${rec} of ${d.orderedQty} received.`, at: now });
    if (dmg > d.damagedQty) issues.push({ type: "damaged", text: `${dmg - d.damagedQty} unit(s) reported damaged.${form.note ? " " + form.note : ""}`, at: now });
    if (form.issueType && form.note) issues.push({ type: form.issueType as "delay", text: form.note, at: now });
    ws.upsertDelivery({
      ...d, expectedArrival: form.expectedArrival, receivedQty: rec, damagedQty: dmg, issues, updatedAt: now,
      events: d.events.map((e) => (e.key === form.event ? { ...e, actual: form.actual } : e)),
    });
    toast({ kind: "success", title: "Delivery updated", body: `Recorded by ${user?.name}.` });
    setEdit(false);
  };

  if (!d) return <><PageHeader title="Delivery Tracking" /><Card><EmptyState title="No deliveries yet" body="Deliveries start when a purchase order is issued." /></Card></>;

  return (
    <>
      <PageHeader title="Delivery Tracking" description="From order confirmation to on-site acceptance. Delays, partial and damaged deliveries are highlighted." />
      <div className="grid gap-6 lg:grid-cols-[340px_1fr]">
        <div className="space-y-3">
          {ws.data.deliveries.map((x) => {
            const f = deliveryFlags(x);
            return (
              <button key={x.id} onClick={() => setSel(x.id)} className={cn("w-full rounded-xl border bg-surface p-4 text-left shadow-[var(--shadow-card)] transition", sel === x.id ? "border-brand-500 ring-2 ring-brand-500/20" : "border-line hover:border-line-strong")}>
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="truncate text-[13px] font-semibold">{x.product}</p>
                    <p className="text-[12px] text-ink-500">{x.poId} · {x.vendorName}</p>
                  </div>
                  {f.late ? <Badge tone="red">Delayed</Badge> : <Badge tone="green">On track</Badge>}
                </div>
                <div className="mt-3 flex items-center gap-2"><Progress value={(x.receivedQty / x.orderedQty) * 100} tone={f.partial ? "amber" : "green"} /><span className="text-[12px] tabular text-ink-500">{x.receivedQty}/{x.orderedQty}</span></div>
                <div className="mt-2 flex flex-wrap gap-1">
                  {f.partial && <Badge tone="amber">Partial</Badge>}
                  {f.damaged && <Badge tone="red">Damaged</Badge>}
                  {f.slipped && <Badge tone="violet">Date changed</Badge>}
                </div>
              </button>
            );
          })}
        </div>

        <div className="space-y-6">
          <Card>
            <CardHeader
              title={`${d.poId} · ${d.product}`}
              description={`${d.vendorName} · required on site ${formatDate(d.requiredOnSite)} · last update ${relativeTime(d.updatedAt)}`}
              action={canUpdate && <Button size="sm" variant="outline" onClick={() => setEdit(true)}><Pencil className="h-3.5 w-3.5" /> Update</Button>}
            />
            <CardBody>
              <div className="mb-6 grid gap-4 text-sm sm:grid-cols-4">
                <div><p className="text-ink-500">Expected arrival</p><p className={cn("font-semibold", deliveryFlags(d).late && "text-red-600")}>{formatDate(d.expectedArrival)}</p>{deliveryFlags(d).slipped && <p className="text-[12px] text-ink-400 line-through">{formatDate(d.originalExpectedArrival)}</p>}</div>
                <div><p className="text-ink-500">Required on site</p><p className="font-semibold">{formatDate(d.requiredOnSite)}</p></div>
                <div><p className="text-ink-500">Quantity received</p><p className="font-semibold tabular">{d.receivedQty} / {d.orderedQty}</p></div>
                <div><p className="text-ink-500">Damaged</p><p className={cn("font-semibold tabular", d.damagedQty > 0 && "text-red-600")}>{d.damagedQty}</p></div>
              </div>
              <ol className="relative ml-3 border-l border-line">
                {d.events.map((e) => {
                  const late = e.actual && e.planned && e.actual > e.planned;
                  return (
                    <li key={e.key} className="mb-5 ml-5 last:mb-0">
                      <span className="absolute -left-[9px] flex h-[18px] w-[18px] items-center justify-center rounded-full bg-surface">
                        {e.actual ? <CheckCircle2 className={cn("h-[18px] w-[18px]", late ? "text-amber-500" : "text-emerald-600")} /> : <Circle className="h-[18px] w-[18px] text-ink-300" />}
                      </span>
                      <div className="flex flex-wrap items-baseline justify-between gap-2">
                        <p className={cn("text-sm font-medium", !e.actual && "text-ink-500")}>{e.label}</p>
                        <p className="text-[12.5px] tabular text-ink-500">
                          Planned {formatDate(e.planned)}{e.actual && <> · Actual <span className={late ? "font-medium text-amber-700" : "text-ink-900"}>{formatDate(e.actual)}</span></>}
                        </p>
                      </div>
                      {e.note && <p className="mt-0.5 text-[12.5px] text-ink-500">{e.note}</p>}
                    </li>
                  );
                })}
              </ol>
            </CardBody>
          </Card>
          <Card>
            <CardHeader title="Discrepancies & changes" />
            {d.issues.length === 0 ? <EmptyState title="No discrepancies reported" /> : (
              <ul className="divide-y divide-line">
                {[...d.issues].reverse().map((i, k) => {
                  const Icon = issueIcon[i.type];
                  return (
                    <li key={k} className="flex items-start gap-3 px-5 py-3 text-sm">
                      <Icon className={cn("mt-0.5 h-4 w-4 shrink-0", i.type === "damaged" || i.type === "missing" ? "text-red-600" : "text-amber-600")} />
                      <div className="flex-1"><p>{i.text}</p><p className="text-[12px] text-ink-400">{formatDate(i.at, true)}</p></div>
                    </li>
                  );
                })}
              </ul>
            )}
          </Card>
        </div>
      </div>

      <Dialog open={edit} onClose={() => setEdit(false)} title="Update delivery" description={`${d.poId} · ${d.product}`} footer={<><Button variant="outline" onClick={() => setEdit(false)}>Cancel</Button><Button onClick={save}>Save update</Button></>}>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Milestone reached"><Select value={form.event} onChange={(e) => setForm({ ...form, event: e.target.value })}><option value="">—</option>{d.events.filter((e) => !e.actual).map((e) => <option key={e.key} value={e.key}>{e.label}</option>)}</Select></Field>
          <Field label="Actual date"><Input type="date" value={form.actual} onChange={(e) => setForm({ ...form, actual: e.target.value })} /></Field>
          <Field label="Expected arrival"><Input type="date" value={form.expectedArrival} onChange={(e) => setForm({ ...form, expectedArrival: e.target.value })} /></Field>
          <Field label="Quantity received"><Input type="number" min={0} max={d.orderedQty} value={form.received} onChange={(e) => setForm({ ...form, received: e.target.value })} /></Field>
          <Field label="Damaged units"><Input type="number" min={0} value={form.damaged} onChange={(e) => setForm({ ...form, damaged: e.target.value })} /></Field>
          <Field label="Report issue"><Select value={form.issueType} onChange={(e) => setForm({ ...form, issueType: e.target.value })}><option value="">None</option><option value="delay">Delay</option><option value="missing">Missing items</option><option value="damaged">Damaged</option></Select></Field>
          <Field label="Note" className="sm:col-span-2"><Textarea value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} /></Field>
          <div className="sm:col-span-2 rounded-lg border border-dashed border-line-strong p-3 text-[12.5px] text-ink-500">
            <Upload className="mr-1 inline h-3.5 w-3.5" /> Delivery challans and inspection reports can be uploaded in <a href="/app/documents" className="text-brand-600 hover:underline">Documents</a>. Automatic extraction of delivery data from them is not implemented yet.
          </div>
        </div>
      </Dialog>
      <DemoNote />
    </>
  );
}
