"use client";

import * as React from "react";
import Link from "next/link";
import { Globe, Search } from "lucide-react";
import { useLive, useLiveQuery } from "@/lib/live";
import { kaya, type LookupBatch } from "@/lib/kaya";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/app/page-header";
import { Card } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/form";
import { Badge } from "@/components/ui/badge";
import { SkeletonRows, EmptyState } from "@/components/ui/misc";
import { TrustTag, Stars } from "@/components/kaya/tags";

export default function Vendors() {
  const [q, setQ] = React.useState("");
  const [city, setCity] = React.useState("");
  const [pt, setPt] = React.useState("");
  const [kind, setKind] = React.useState("");
  const meta = useLiveQuery(() => kaya.meta());
  const { data, loading } = useLiveQuery(() => kaya.vendors({ q, city, product_type: pt, kind }), [q, city, pt, kind]);
  return (
    <div>
      <PageHeader
        title="Vendor database"
        description={`${meta.data?.vendor_count ?? "…"} vendors across ${Object.keys(meta.data?.cities ?? {}).length} Indian cities. Each one is answered by its own vendor agent during RFQs and negotiation. Database vendors (marked synthetic) are made up; vendors found online are real businesses whose ratings and reviews come from the internet, with simulated agents and prices.`}
        actions={<LookupAll />}
      />
      <div className="mb-3 flex flex-wrap gap-2">
        <div className="relative min-w-[220px] flex-1">
          <Search className="absolute left-3 top-2.5 h-4 w-4 text-ink-400" />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search name or city" className="pl-9" />
        </div>
        <Select value={city} onChange={(e) => setCity(e.target.value)} className="w-44" aria-label="City">
          <option value="">All cities</option>
          {Object.keys(meta.data?.cities ?? {}).sort().map((c) => <option key={c}>{c}</option>)}
        </Select>
        <Select value={pt} onChange={(e) => setPt(e.target.value)} className="w-52" aria-label="Product">
          <option value="">All products</option>
          {Object.entries(meta.data?.product_types ?? {}).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
        </Select>
        <Select value={kind} onChange={(e) => setKind(e.target.value)} className="w-40" aria-label="Type">
          <option value="">All types</option>
          <option value="manufacturer">Manufacturer</option>
          <option value="distributor">Distributor</option>
          <option value="dealer">Dealer</option>
        </Select>
      </div>
      <Card>
        {loading && !data ? <SkeletonRows rows={8} /> : (data ?? []).length === 0 ? <EmptyState title="No vendors match" /> : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[860px] text-[13px]">
              <thead className="border-b border-line bg-canvas text-left text-[12px] text-ink-500">
                <tr>
                  <th className="px-5 py-2 font-medium">Vendor</th>
                  <th className="px-3 py-2 font-medium">Trust</th>
                  <th className="px-3 py-2 font-medium">Reviews</th>
                  <th className="px-3 py-2 text-right font-medium">On time with us</th>
                  <th className="px-3 py-2 text-right font-medium">Listings</th>
                  <th className="px-3 py-2 font-medium">Sells</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {data!.map((v) => (
                  <tr key={v.id} className="hover:bg-canvas">
                    <td className="px-5 py-2.5">
                      <Link href={`/app/vendors/${v.id}`} className="font-medium text-ink-900 hover:text-brand-700">{v.name}</Link>
                      <p className="text-[12px] text-ink-500">{v.id} · {v.type} · {v.city}, {v.state} · since {v.established}</p>
                    </td>
                    <td className="px-3 py-2.5">
                      <TrustTag t={v.trust.level} score={v.trust.score} />
                      {!v.gst_verified && <Badge tone="red" className="ml-1">GST unverified</Badge>}
                    </td>
                    <td className="px-3 py-2.5 text-[12px]"><span title={v.trust.rating_basis ? `Vendor rating from ${v.trust.rating_basis}` : undefined}><Stars r={v.trust.vendor_rating ?? v.trust.avg_rating} /></span> <span className="text-ink-400">({v.trust.review_count} reviews)</span></td>
                    <td className="px-3 py-2.5 text-right tabular">{v.trust.on_time_rate === null ? "—" : `${Math.round(v.trust.on_time_rate * 100)}% · ${v.trust.orders_with_us}`}</td>
                    <td className="px-3 py-2.5 text-right tabular">{v.products}</td>
                    <td className="px-3 py-2.5 text-[12px] text-ink-600">{v.categories.map((c) => meta.data?.product_types[c]?.label ?? c).join(", ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}


/** Look up ratings and reviews for every real business found online that has none yet (runs on the server in the background). */
function LookupAll() {
  const { actor, refresh } = useLive();
  const keys = useLiveQuery(() => kaya.searchKeys());
  const [st, setSt] = React.useState<LookupBatch | null>(null);
  const [err, setErr] = React.useState<string | null>(null);
  React.useEffect(() => {
    kaya.findReviewsStatus().then(setSt).catch(() => {});
  }, []);
  React.useEffect(() => {
    if (!st?.running) return;
    const t = setInterval(async () => {
      const s = await kaya.findReviewsStatus();
      setSt(s);
      if (!s.running) refresh();
    }, 2500);
    return () => clearInterval(t);
  }, [st?.running, refresh]);
  const ready = keys.data?.providers.some((p) => p.configured);
  if (!keys.data) return null;
  const start = async () => {
    if (!actor) return;
    setErr(null);
    try {
      setSt(await kaya.findReviewsAll(actor));
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  return (
    <div className="flex max-w-sm flex-col items-end gap-1 text-right">
      {ready ? (
        <Button variant="outline" size="sm" onClick={start} loading={!!st?.running}>
          <Globe className="h-4 w-4" /> {st?.running ? `Looking up ${st.done}/${st.total}…` : "Find reviews for online vendors"}
        </Button>
      ) : (
        <Link href="/app/settings" className="text-[12px] text-brand-700 hover:underline">Add a Google Places key to fetch real reviews for online vendors</Link>
      )}
      {st && !st.running && st.total != null && <p className="text-[11.5px] text-ink-500">Last lookup: {st.with_reviews} of {st.total} vendors got a rating or reviews.</p>}
      {err && <p className="text-[11.5px] text-red-600">{err}</p>}
    </div>
  );
}
