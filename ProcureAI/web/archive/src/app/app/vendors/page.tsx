"use client";

import * as React from "react";
import Link from "next/link";
import { Search, Building2, Radar } from "lucide-react";
import { api } from "@/lib/api/client";
import { useApi } from "@/lib/api/hooks";
import { useWorkspace } from "@/lib/workspace";
import { Card } from "@/components/ui/card";
import { Button, ButtonLink } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/form";
import { Callout, EmptyState, SkeletonRows } from "@/components/ui/misc";
import { PageHeader } from "@/components/app/page";
import { VendorRoleBadge } from "@/components/app/vendor-bits";
import { Badge } from "@/components/ui/badge";

export default function VendorsPage() {
  const { data, loading, error, reload } = useApi(() => api.vendors(), []);
  const { data: ws } = useWorkspace();
  const [q, setQ] = React.useState("");
  const [role, setRole] = React.useState("");
  const list = (data?.vendors ?? []).filter((v) => (!q || (v.company_name + v.categories.join(" ") + v.location).toLowerCase().includes(q.toLowerCase())) && (!role || v.role === role));

  return (
    <>
      <PageHeader
        title="Vendor Management"
        description="Profiles, catalogues, certifications and history for every supplier in the local database."
        actions={<ButtonLink href="/app/discovery" variant="outline"><Radar className="h-4 w-4" /> Discover new vendors</ButtonLink>}
      />
      {error ? (
        <Callout tone="warning" title="Vendor database unavailable" action={<Button size="sm" variant="outline" onClick={reload}>Retry</Button>}>
          {error.kind === "network" ? "The API is unreachable. Start the backend to load vendor profiles." : error.message}
        </Callout>
      ) : (
        <>
          <div className="mb-4 flex flex-wrap gap-2">
            <div className="relative w-full max-w-xs">
              <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-ink-400" />
              <Input className="pl-9" placeholder="Search vendors…" value={q} onChange={(e) => setQ(e.target.value)} />
            </div>
            <Select className="w-52" value={role} onChange={(e) => setRole(e.target.value)}>
              <option value="">All vendor types</option><option value="manufacturer">Manufacturer</option><option value="distributor">Distributor</option><option value="both">Manufacturer &amp; distributor</option>
            </Select>
          </div>
          {loading ? <Card><SkeletonRows rows={5} /></Card> : list.length === 0 ? <Card><EmptyState title="No vendors found" /></Card> : (
            <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
              {list.map((v) => {
                const verified = v.documents.filter((d) => d.status === "VERIFIED").length;
                const pos = ws.purchaseOrders.filter((p) => p.vendorId === v.vendor_id).length;
                return (
                  <Link key={v.vendor_id} href={`/app/vendors/${v.vendor_id}`}>
                    <Card className="h-full p-5 transition hover:border-line-strong hover:shadow-[var(--shadow-pop)]">
                      <div className="flex items-start gap-3">
                        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-canvas ring-1 ring-line"><Building2 className="h-5 w-5 text-ink-400" /></div>
                        <div className="min-w-0">
                          <h3 className="truncate font-semibold text-ink-950">{v.company_name}</h3>
                          <p className="font-mono text-[11.5px] text-ink-400">{v.vendor_id} · {v.location}</p>
                        </div>
                      </div>
                      <div className="mt-3 flex flex-wrap gap-1.5"><VendorRoleBadge role={v.role} />{v.source.synthetic && <Badge tone="slate">Synthetic record</Badge>}</div>
                      <p className="mt-3 text-[12.5px] text-ink-500">{v.categories.join(" · ")}</p>
                      <div className="mt-4 grid grid-cols-3 border-t border-line pt-3 text-center text-[12px]">
                        <div><p className="text-lg font-semibold tabular text-ink-950">{v.products.length}</p><p className="text-ink-500">Products</p></div>
                        <div><p className="text-lg font-semibold tabular text-ink-950">{verified}/{v.documents.length}</p><p className="text-ink-500">Docs verified</p></div>
                        <div><p className="text-lg font-semibold tabular text-ink-950">{v.quotations.length + pos}</p><p className="text-ink-500">Transactions</p></div>
                      </div>
                    </Card>
                  </Link>
                );
              })}
            </div>
          )}
        </>
      )}
    </>
  );
}
