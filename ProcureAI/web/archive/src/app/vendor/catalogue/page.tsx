"use client";

import * as React from "react";
import { Plus } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { api } from "@/lib/api/client";
import { useApi } from "@/lib/api/hooks";
import { useLocal } from "@/lib/use-local";
import { Card, CardHeader } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Field, Input } from "@/components/ui/form";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState, SkeletonRows } from "@/components/ui/misc";
import { Table, THead, TH, TR, TD } from "@/components/ui/table";
import { PageHeader } from "@/components/app/page";
import { useToast } from "@/components/ui/toast";
import { humanize } from "@/lib/utils";

interface Draft { model: string; name: string; category: string; specs: string; certs: string; at: string }

export default function VendorCatalogue() {
  const { user } = useAuth();
  const toast = useToast();
  const vid = user?.vendor_id;
  const rec = useApi(() => (vid ? api.vendor(vid) : Promise.reject(new Error("unlinked"))), [vid]);
  const [drafts, setDrafts] = useLocal<Draft[]>(`kivi.vendorcatalogue.${user?.id}`, []);
  const [open, setOpen] = React.useState(false);
  const [f, setF] = React.useState({ model: "", name: "", category: "", specs: "", certs: "" });
  const products = rec.data?.products ?? [];
  return (
    <>
      <PageHeader title="Product catalogue" description="Products the buyer can match against requirements." actions={<Button onClick={() => setOpen(true)}><Plus className="h-4 w-4" /> Add product</Button>} />
      <Card>
        <CardHeader title="Products on record" />
        {rec.loading && vid ? <SkeletonRows /> : products.length + drafts.length === 0 ? <EmptyState title="No products listed" /> : (
          <Table>
            <THead><tr><TH>Model</TH><TH>Product</TH><TH>Category</TH><TH>Specifications</TH><TH>Certifications</TH><TH>Status</TH></tr></THead>
            <tbody>
              {products.map((p) => (
                <TR key={p.product_id}><TD className="font-mono text-[12.5px]">{p.model_number}</TD><TD>{p.product_name}</TD><TD>{p.category}</TD><TD className="text-[12.5px] text-ink-500">{Object.entries(p.specifications).map(([k, v]) => `${humanize(k)} ${v}`).join(" · ")}</TD><TD className="text-[12.5px]">{p.certifications.join(", ")}</TD><TD><Badge tone="green">On record</Badge></TD></TR>
              ))}
              {drafts.map((d, i) => (
                <TR key={i}><TD className="font-mono text-[12.5px]">{d.model}</TD><TD>{d.name}</TD><TD>{d.category}</TD><TD className="text-[12.5px] text-ink-500">{d.specs}</TD><TD className="text-[12.5px]">{d.certs}</TD><TD><Badge tone="amber">Pending review</Badge></TD></TR>
              ))}
            </tbody>
          </Table>
        )}
      </Card>
      <Dialog open={open} onClose={() => setOpen(false)} title="Add product" description="New products are reviewed by procurement before they're used in matching." footer={<><Button variant="outline" onClick={() => setOpen(false)}>Cancel</Button><Button disabled={!f.model || !f.name} onClick={() => { setDrafts([...drafts, { ...f, at: new Date().toISOString() }]); setOpen(false); setF({ model: "", name: "", category: "", specs: "", certs: "" }); toast({ kind: "success", title: "Product submitted for review" }); }}>Submit</Button></>}>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Model number" required><Input value={f.model} onChange={(e) => setF({ ...f, model: e.target.value })} /></Field>
          <Field label="Product name" required><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
          <Field label="Category"><Input value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })} /></Field>
          <Field label="Certifications"><Input value={f.certs} onChange={(e) => setF({ ...f, certs: e.target.value })} /></Field>
          <Field label="Key specifications" className="sm:col-span-2" hint="e.g. 415 V, 100 A, 4P, Icu 25 kA"><Input value={f.specs} onChange={(e) => setF({ ...f, specs: e.target.value })} /></Field>
        </div>
      </Dialog>
    </>
  );
}
