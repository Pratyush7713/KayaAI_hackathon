"use client";

import * as React from "react";
import { useParams } from "next/navigation";
import { ClipboardPaste, Lock, MessagesSquare } from "lucide-react";
import { useLiveQuery } from "@/lib/live";
import { kaya, inr, num, specText } from "@/lib/kaya";
import { PageHeader } from "@/components/app/page-header";
import { Card, CardHeader, CardBody } from "@/components/ui/card";
import { Select } from "@/components/ui/form";
import { Badge } from "@/components/ui/badge";
import { Callout, SkeletonRows } from "@/components/ui/misc";
import { TrustTag } from "@/components/kaya/tags";
import { TrustPanel } from "@/components/kaya/trust";
import { OrdersCard } from "@/components/kaya/cards";
import { ConversationsPanel, EvidencePanel, PortalHint } from "@/components/kaya/vendor-extra";

export default function VendorProfile() {
  const { id } = useParams<{ id: string }>();
  const [city, setCity] = React.useState("Pune");
  const meta = useLiveQuery(() => kaya.meta());
  const [nonce, setNonce] = React.useState(0);
  const { data: v, error } = useLiveQuery(() => kaya.vendor(id, city), [id, city, nonce]);
  if (error) return <Callout tone="danger">{error}</Callout>;
  if (!v) return <SkeletonRows rows={8} />;
  const f = v.freight_to;
  return (
    <div>
      <PageHeader
        crumbs={[{ label: "Vendors", href: "/app/vendors" }, { label: v.vendor.id }]}
        title={v.vendor.name}
        badge={<><TrustTag t={v.trust.level} score={v.trust.score} />{v.online ? <Badge tone="brand">real business · simulated agent</Badge> : <Badge>synthetic</Badge>}</>}
        description={`${v.vendor.type} · ${v.vendor.city}, ${v.vendor.state} · ${v.vendor.payment_terms}${v.vendor.contact ? ` · ${[v.vendor.contact.person, v.vendor.contact.email, v.vendor.contact.phone].filter(Boolean).join(", ")}` : ""}`}
      />
      {v.vendor.blacklisted && <Callout tone="danger" className="mb-4" title="Blacklisted">This vendor is excluded from every RFQ. {v.vendor.flags.join("; ")}</Callout>}
      <Card className="mb-4">
        <CardHeader title="Our conversations with this vendor" icon={<MessagesSquare className="h-4 w-4" />}
          description="RFQs, negotiations, orders and referral requests, newest first. Stock and delivery capacity are only known from what they tell us here."
          action={<PortalHint v={v} />} />
        <CardBody><ConversationsPanel items={v.conversations} /></CardBody>
      </Card>
      <div className="grid gap-4 xl:grid-cols-[1.25fr_1fr]">
        <Card>
          <CardHeader title="Products and list prices" description="What the vendor publishes. Stock isn't public: ask them (an RFQ does). Their lowest acceptable price is known only to their own agent." icon={<Lock className="h-4 w-4" />} />
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] text-[12.5px]">
              <thead className="border-b border-line bg-canvas text-left text-ink-500">
                <tr>
                  <th className="px-4 py-2 font-medium">Product</th>
                  <th className="px-3 py-2 text-right font-medium">List price</th>
                  <th className="px-3 py-2 font-medium">Bulk discount</th>
                  <th className="px-3 py-2 text-right font-medium">MOQ · dispatch</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {v.products.map((p) => (
                  <tr key={p.sku}>
                    <td className="px-4 py-2">
                      <p className="font-medium">{p.name}</p>
                      <p className="text-[11.5px] text-ink-500">{p.sku} · HSN {p.hsn} · GST {p.gst_pct}% · {specText(p.specs)} · {p.warranty_months} mo warranty</p>
                    </td>
                    <td className="px-3 py-2 text-right tabular">{inr(p.list_price, true)}</td>
                    <td className="px-3 py-2 text-[11.5px] text-ink-600">{p.bulk_tiers.map((t) => `${num(t.min_qty)}+: ${t.discount_pct}%`).join(" · ")}</td>
                    <td className="px-3 py-2 text-right tabular">{num(p.moq)} · {p.dispatch_days} d</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
        <div className="space-y-4">
          <Card>
            <CardHeader title="Transport to one of our sites" description="Road distance ≈ 1.25 × straight line. Indian road-freight rates, 5% GST on freight." action={
              <Select value={city} onChange={(e) => setCity(e.target.value)} className="h-8 w-40" aria-label="Destination">
                {Object.keys(meta.data?.cities ?? {}).sort().map((c) => <option key={c}>{c}</option>)}
              </Select>
            } />
            {f && (
              <CardBody className="grid grid-cols-2 gap-3 text-[13px]">
                <div className="rounded-lg bg-canvas px-3 py-2"><p className="text-[12px] text-ink-500">Small load (100 kg)</p><p className="font-semibold tabular">{inr(f.example_100kg.cost)}</p><p className="text-[12px] text-ink-500">{f.example_100kg.mode} · {f.example_100kg.transit_days} days</p></div>
                <div className="rounded-lg bg-canvas px-3 py-2"><p className="text-[12px] text-ink-500">Truck load (5 t)</p><p className="font-semibold tabular">{inr(f.example_5t.cost)}</p><p className="text-[12px] text-ink-500">{f.example_5t.mode} · {f.example_5t.transit_days} days</p></div>
                <p className="col-span-2 text-[12px] text-ink-500">{num(f.km)} km by road from {v.vendor.city} to {f.city}.</p>
              </CardBody>
            )}
          </Card>
          {v.orders.length > 0 && (
            <div><p className="mb-1 text-[12px] font-medium uppercase tracking-wide text-ink-500">Orders placed through KayaAI</p><OrdersCard orders={v.orders} /></div>
          )}
        </div>
      </div>
      <Card className="mt-4">
        <CardHeader title="Ratings and reviews from the internet" icon={<ClipboardPaste className="h-4 w-4" />}
          description={v.online ? "Looked up by name and location, or pasted by you from Google Maps, Justdial, IndiaMART… Both count in this vendor's rating." : "Google Maps, Justdial, IndiaMART… Paste them and they count in this vendor's rating."} />
        <CardBody><EvidencePanel v={v} onChange={() => setNonce((n) => n + 1)} /></CardBody>
      </Card>
      <Card className="mt-4">
        <CardHeader title="Authenticity, reviews and past experience" description="Score from reviews, our history with them, years in business, GST registration, certifications and any flags. Updated after every delivery." />
        <CardBody><TrustPanel card={v} /></CardBody>
      </Card>
    </div>
  );
}
