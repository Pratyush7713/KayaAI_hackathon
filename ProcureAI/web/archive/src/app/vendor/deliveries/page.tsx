"use client";

import * as React from "react";
import { useAuth } from "@/lib/auth";
import { useWorkspace } from "@/lib/workspace";
import { useVendorScope } from "@/lib/vendor-scope";
import type { Delivery } from "@/lib/demo/seed";
import { Card, CardHeader, CardBody } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/misc";
import { PageHeader } from "@/components/app/page";
import { useToast } from "@/components/ui/toast";
import { formatDate } from "@/lib/utils";

export default function VendorDeliveries() {
  const s = useVendorScope();
  const ws = useWorkspace();
  const { user } = useAuth();
  const toast = useToast();
  const [d, setD] = React.useState<Delivery | null>(null);
  const [f, setF] = React.useState({ event: "", date: new Date().toISOString().slice(0, 10), eta: "", note: "" });

  const save = () => {
    if (!d) return;
    const now = new Date().toISOString();
    const issues = [...d.issues];
    if (f.eta && f.eta !== d.expectedArrival) issues.push({ type: "date_change", text: `Vendor (${user?.organization}) revised expected arrival to ${formatDate(f.eta)}.${f.note ? " " + f.note : ""}`, at: now });
    ws.upsertDelivery({ ...d, expectedArrival: f.eta || d.expectedArrival, issues, updatedAt: now, events: d.events.map((e) => (e.key === f.event ? { ...e, actual: f.date, note: f.note || e.note } : e)) });
    ws.notify({ kind: "delivery", title: "Vendor delivery update", body: `${d.poId}: ${f.event ? d.events.find((e) => e.key === f.event)?.label + " on " + formatDate(f.date) : "ETA revised"}.`, href: "/app/deliveries", audience: "internal" });
    toast({ kind: "success", title: "Delivery update sent to buyer" });
    setD(null);
  };

  return (
    <>
      <PageHeader title="Delivery updates" description="Keep the buyer informed about manufacturing, dispatch and arrival." />
      {s.deliveries.length === 0 ? <Card><EmptyState title="No active deliveries" body="Deliveries appear here once a purchase order is issued to you." /></Card> : (
        <div className="grid gap-4 md:grid-cols-2">
          {s.deliveries.map((x) => (
            <Card key={x.id}>
              <CardHeader title={x.product} description={`${x.poId} · ${x.receivedQty}/${x.orderedQty} received`} action={<Button size="sm" onClick={() => { setD(x); setF({ event: "", date: new Date().toISOString().slice(0, 10), eta: x.expectedArrival, note: "" }); }}>Post update</Button>} />
              <CardBody className="space-y-2 text-sm">
                {x.events.map((e) => <div key={e.key} className="flex justify-between"><span className={e.actual ? "" : "text-ink-500"}>{e.label}</span><span className="tabular text-ink-500">{e.actual ? <Badge tone="green">{formatDate(e.actual)}</Badge> : `planned ${formatDate(e.planned)}`}</span></div>)}
                <p className="pt-2 text-[12.5px] text-ink-500">Required on site {formatDate(x.requiredOnSite)} · current ETA {formatDate(x.expectedArrival)}</p>
              </CardBody>
            </Card>
          ))}
        </div>
      )}
      <Dialog open={!!d} onClose={() => setD(null)} title="Post delivery update" footer={<><Button variant="outline" onClick={() => setD(null)}>Cancel</Button><Button onClick={save}>Send update</Button></>}>
        {d && (
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Milestone"><Select value={f.event} onChange={(e) => setF({ ...f, event: e.target.value })}><option value="">— none —</option>{d.events.filter((e) => !e.actual && e.key !== "inspected").map((e) => <option key={e.key} value={e.key}>{e.label}</option>)}</Select></Field>
            <Field label="Date"><Input type="date" value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} /></Field>
            <Field label="Expected arrival on site" className="sm:col-span-2"><Input type="date" value={f.eta} onChange={(e) => setF({ ...f, eta: e.target.value })} /></Field>
            <Field label="Note" className="sm:col-span-2"><Textarea value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} /></Field>
          </div>
        )}
      </Dialog>
    </>
  );
}
