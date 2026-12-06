"use client";

import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Bot, ExternalLink, History, MapPin, PackageCheck, Pencil, Star, Truck, UserRound } from "lucide-react";
import { useLive, useLiveQuery } from "@/lib/live";
import { kaya, d, inr, inrShort, num, type PastOrder, type PastSummary } from "@/lib/kaya";
import { PageHeader } from "@/components/app/page-header";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button, ButtonLink } from "@/components/ui/button";
import { Callout, EmptyState, KV, Progress, SkeletonRows } from "@/components/ui/misc";
import { InquiryTag, OrderTag, TrustTag } from "@/components/kaya/tags";
import { STATUS_TONE } from "@/components/kaya/projects";
import { EDITOR_ROLES, EditProjectDialog } from "@/components/kaya/project-form";

export default function ProjectPage() {
  const { id } = useParams<{ id: string }>();
  const { actor, refresh } = useLive();
  const { data: p, error } = useLiveQuery(() => kaya.project(id), [id]);
  const { data: log } = useLiveQuery(() => kaya.projectHistory(id), [id]);
  const [editing, setEditing] = React.useState(false);
  if (error) return <Callout tone="danger">{error}</Callout>;
  if (!p) return <SkeletonRows rows={8} />;
  const bbox = `${p.lon - 0.012},${p.lat - 0.008},${p.lon + 0.012},${p.lat + 0.008}`;
  const spentPct = p.budget_inr ? Math.round((100 * p.spent_inr) / p.budget_inr) : 0;
  return (
    <div>
      <PageHeader
        crumbs={[{ label: "Projects", href: "/app/projects" }, { label: p.id }]}
        title={p.name}
        badge={<Badge tone={STATUS_TONE[p.status]}>{p.status}</Badge>}
        description={`${p.type} · ${p.city}, ${p.state} · ${p.phase}`}
        actions={<div className="flex gap-2">
          {actor && EDITOR_ROLES.includes(actor.role) && <Button variant="outline" onClick={() => setEditing(true)}><Pencil className="h-4 w-4" /> Edit / change status</Button>}
          {(p.status === "Running" || p.status === "Planned") && <ButtonLink href={`/app/assistant?site=${encodeURIComponent(p.id)}`}><Bot className="h-4 w-4" /> Order for this site</ButtonLink>}
        </div>}
      />
      {(p.status === "Completed" || p.status === "On hold") && (
        <Callout tone={p.status === "On hold" ? "warning" : "info"} className="mb-4">
          This project is {p.status === "On hold" ? "on hold" : "completed"}, so the assistant won&apos;t take new orders for it.
          {p.deliveries_pending ? ` ${p.deliveries_pending} order${p.deliveries_pending > 1 ? "s" : ""} already placed ${p.deliveries_pending > 1 ? "are" : "is"} still due here.` : ""}
        </Callout>
      )}
      <EditProjectDialog p={p} open={editing} onClose={() => setEditing(false)} onSaved={async () => { setEditing(false); await refresh(); }} />
      <div className="grid gap-4 lg:grid-cols-[1.1fr_1fr]">
        <Card>
          <CardHeader title="Site and delivery address" icon={<MapPin className="h-4 w-4" />} description="Every purchase order for this project is delivered here." />
          <CardBody className="space-y-3 text-[13px]">
            <div className="rounded-lg bg-canvas px-3 py-2.5">
              <p className="font-medium text-ink-900">{p.address}</p>
              <p className="text-ink-700">PIN {p.pincode}</p>
              <p className="mt-1 text-[12px] text-ink-500">{p.location_approx ? "Map pin: city centre (approximate) · " : `${p.lat.toFixed(4)}, ${p.lon.toFixed(4)} · `}
                <a href={p.map_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-0.5 text-brand-700 hover:underline">open map <ExternalLink className="h-3 w-3" /></a></p>
            </div>
            <KV k={<span className="inline-flex items-center gap-1"><UserRound className="h-3.5 w-3.5" /> Site manager</span>} v={p.site_manager} />
            <KV k={<span className="inline-flex items-center gap-1"><Truck className="h-3.5 w-3.5" /> Receiving</span>} v={p.receiving} />
            <iframe title="Site map" className="h-56 w-full rounded-lg border border-line" loading="lazy"
              src={`https://www.openstreetmap.org/export/embed.html?bbox=${bbox}&layer=mapnik&marker=${p.lat},${p.lon}`} />
            <p className="text-[11px] text-ink-400">Map tiles load from openstreetmap.org (only the site coordinates are sent). Area and PIN are real; plot details are synthetic demo data.</p>
          </CardBody>
        </Card>
        <div className="space-y-4">
          <Card>
            <CardHeader title="Project" />
            <CardBody className="space-y-3 text-[13px]">
              <p className="text-ink-700">{p.description}</p>
              <div>
                <div className="flex justify-between text-[12px] text-ink-500"><span>Progress · {p.phase}</span><span className="tabular">{p.progress_pct}%</span></div>
                <Progress value={p.progress_pct} className="mt-1" />
              </div>
              <div>
                <div className="flex justify-between text-[12px] text-ink-500"><span>Budget used: {inrShort(p.spent_inr)} of {inrShort(p.budget_inr)}</span><span className="tabular">{spentPct}%</span></div>
                <Progress value={spentPct} className="mt-1" tone={spentPct > 90 ? "red" : spentPct > 75 ? "amber" : "green"} />
              </div>
              <div className="grid grid-cols-2 gap-2">
                <KV k="Start" v={d(p.start)} />
                <KV k="Planned finish" v={d(p.end)} />
              </div>
              <div className="flex flex-wrap gap-1">{p.packages.map((x) => <Badge key={x}>{x}</Badge>)}</div>
              {p.created_by && <p className="text-[11px] text-ink-400">Added in KayaAI by {p.created_by}.</p>}
              {log && log.length > 0 && (
                <details className="rounded-lg bg-canvas px-3 py-2 text-[12px]">
                  <summary className="cursor-pointer font-medium text-ink-700">Change log ({log.length})</summary>
                  <ul className="mt-1.5 space-y-1">
                    {log.slice().reverse().map((c, i) => (
                      <li key={i} className="text-ink-600"><span className="text-ink-400">{new Date(c.at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })} · {c.by}:</span> {c.change}</li>
                    ))}
                  </ul>
                </details>
              )}
            </CardBody>
          </Card>
          <Card>
            <CardHeader title="Procurement for this site" icon={<PackageCheck className="h-4 w-4" />}
              description={[
                p.orders.length + (p.past_summary.orders || 0) === 0 ? "Nothing purchased yet" :
                  `${num(p.orders.length + (p.past_summary.orders || 0))} order${p.orders.length + (p.past_summary.orders || 0) !== 1 ? "s" : ""} · ${inrShort(p.ordered_value + (p.past_summary.value_incl_gst || 0))} purchased`,
                p.past_summary.orders ? `${p.past_summary.orders} before KayaAI, ${p.orders.length} through KayaAI` : null,
                p.requests ? `${p.requests} request${p.requests !== 1 ? "s" : ""}` : null,
              ].filter(Boolean).join(" · ")} />
            <div className="divide-y divide-line">
              {p.inquiries.length === 0 && !p.past_summary.orders && (
                <EmptyState title="Nothing ordered for this site yet" body={`Tell the assistant, e.g. "20 office chairs for ${p.short} by next month".`} />)}
              {p.inquiries.map((i) => (
                <Link key={i.id} href={`/app/inquiries/${i.id}`} className="flex items-center gap-3 px-5 py-2.5 hover:bg-canvas">
                  <div className="min-w-0 flex-1">
                    <p className="text-[13px] font-medium">{i.title}</p>
                    <p className="text-[11.5px] text-ink-500">{i.id} · {i.requirement ? `needed by ${d(i.requirement.required_by)}` : "details pending"} · {i.created_by}</p>
                  </div>
                  <InquiryTag s={i.status} label={i.status_label} />
                </Link>
              ))}
              {p.orders.map((o) => (
                <div key={o.id} className="flex items-center gap-3 px-5 py-2.5">
                  <div className="min-w-0 flex-1">
                    <p className="text-[13px] font-medium">{o.id}: {num(o.quantity)} {o.unit} from {o.vendor_name}</p>
                    <p className="text-[11.5px] text-ink-500">{inr(o.total)} · ETA {d(o.eta)} · required {d(o.required_by)}</p>
                  </div>
                  <OrderTag s={o.stage} />
                </div>
              ))}
              {p.past_orders.slice(0, p.inquiries.length ? 3 : 6).map((o) => (
                <div key={o.cites} className="flex items-center gap-3 px-5 py-2.5">
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-[13px] font-medium">{o.ref}: {num(o.quantity)} × {o.product}</p>
                    <p className="text-[11.5px] text-ink-500">from <Link href={`/app/vendors/${o.vendor_id}`} className="hover:text-brand-700">{o.vendor_name}</Link>
                      {o.value_incl_gst ? ` · ${inr(o.value_incl_gst)}` : ""} · delivered {d(o.delivered)}</p>
                  </div>
                  {o.delay_days > 0 ? <Badge tone="amber">delivered · {o.delay_days} d late</Badge> : <Badge tone="green">delivered</Badge>}
                </div>
              ))}
              {p.past_orders.length > (p.inquiries.length ? 3 : 6) && (
                <a href="#order-history" className="block px-5 py-2.5 text-[12.5px] font-medium text-brand-700 hover:underline">
                  See all {p.past_orders.length} orders in the order history below
                </a>
              )}
            </div>
          </Card>
        </div>
      </div>
      <PastOrders rows={p.past_orders} s={p.past_summary} completed={p.status === "Completed"} />
    </div>
  );
}

/** What was bought for this site before KayaAI, from whom, and how each delivery went. */
function PastOrders({ rows, s, completed }: { rows: PastOrder[]; s: PastSummary; completed: boolean }) {
  if (!s.orders) return null;
  const est = !s.priced_all || rows.some((r) => r.price_basis !== "vendor list price");
  return (
    <div className="mt-4 space-y-4">
      <Card>
        <CardHeader title={completed ? "Project completed: what was purchased" : "Earlier orders for this site (before KayaAI)"} icon={<History className="h-4 w-4" />}
          description={`${s.orders} orders, ${d(s.first!)} – ${d(s.last!)} · from the vendors' order history, the same records their ratings are calculated from`} />
        <CardBody>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
            <Stat k="Orders" v={num(s.orders)} />
            <Stat k={est ? "Value (est.)" : "Value"} v={inrShort(s.value_incl_gst ?? 0)} note="incl. 18% GST" />
            <Stat k="Vendors" v={num(s.vendors?.length ?? 0)} />
            <Stat k="On time" v={`${s.on_time}/${s.orders}`} note={s.late ? `${s.late} late, avg ${s.avg_delay_when_late} d` : "none late"} tone={s.late ? "amber" : "green"} />
            <Stat k="Issues" v={num(s.issues ?? 0)} note="damage, short supply…" tone={s.issues ? "amber" : "green"} />
          </div>
        </CardBody>
      </Card>
      <Card>
        <CardHeader title="Purchased from" icon={<Star className="h-4 w-4" />} description="Each vendor's rating today, which already includes these deliveries." />
        <div className="overflow-x-auto">
          <table className="w-full text-[12.5px]">
            <thead className="bg-canvas text-left text-[11.5px] text-ink-500">
              <tr><th className="px-5 py-2 font-medium">Vendor</th><th className="px-2 py-2 font-medium">Supplied</th><th className="px-2 py-2 text-right font-medium">Orders</th>
                <th className="px-2 py-2 text-right font-medium">Value</th><th className="px-2 py-2 font-medium">Deliveries here</th><th className="px-5 py-2 font-medium">Rating now</th></tr>
            </thead>
            <tbody className="divide-y divide-line">
              {s.vendors!.map((v) => (
                <tr key={v.vendor_id}>
                  <td className="px-5 py-2"><Link href={`/app/vendors/${v.vendor_id}`} className="font-medium text-ink-900 hover:text-brand-700">{v.vendor_name}</Link>
                    <p className="text-[11px] text-ink-500">{v.city}</p></td>
                  <td className="px-2 py-2 text-ink-600">{v.items.join("; ")}</td>
                  <td className="px-2 py-2 text-right tabular">{v.orders}</td>
                  <td className="px-2 py-2 text-right tabular">{inrShort(v.value)}</td>
                  <td className="px-2 py-2">{v.late ? <Badge tone="amber">{v.late} late</Badge> : <Badge tone="green">all on time</Badge>}{v.issues > 0 && <Badge tone="red" className="ml-1">{v.issues} issue{v.issues > 1 ? "s" : ""}</Badge>}</td>
                  <td className="px-5 py-2"><span className="mr-1.5 font-semibold tabular">{v.rating != null ? `${v.rating.toFixed(1)}★` : "—"}</span><TrustTag t={v.trust_level} score={v.trust_score} />
                    {v.on_time_rate != null && <p className="text-[11px] text-ink-500">{Math.round(v.on_time_rate * 100)}% on time overall</p>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      <Card id="order-history" className="scroll-mt-20">
        <CardHeader title="Order history" icon={<Truck className="h-4 w-4" />} description={s.source} />
        <div className="overflow-x-auto">
          <table className="w-full text-[12.5px]">
            <thead className="bg-canvas text-left text-[11.5px] text-ink-500">
              <tr><th className="px-5 py-2 font-medium">Order</th><th className="px-2 py-2 font-medium">Item</th><th className="px-2 py-2 text-right font-medium">Qty</th>
                <th className="px-2 py-2 font-medium">Vendor</th><th className="px-2 py-2 text-right font-medium">Value</th><th className="px-2 py-2 font-medium">Promised → delivered</th><th className="px-5 py-2 font-medium">Outcome</th></tr>
            </thead>
            <tbody className="divide-y divide-line">
              {rows.map((r) => (
                <tr key={r.cites}>
                  <td className="px-5 py-2"><p className="font-medium">{r.ref}</p><p className="text-[11px] text-ink-500">placed {d(r.placed)}</p></td>
                  <td className="px-2 py-2">{r.product}</td>
                  <td className="px-2 py-2 text-right tabular">{num(r.quantity)}</td>
                  <td className="px-2 py-2"><Link href={`/app/vendors/${r.vendor_id}`} className="hover:text-brand-700">{r.vendor_name}</Link><p className="text-[11px] text-ink-500">{r.vendor_city} · {num(r.km)} km</p></td>
                  <td className="px-2 py-2 text-right tabular" title={r.price_basis}>{r.value_incl_gst ? inr(r.value_incl_gst) : "—"}{r.price_basis !== "vendor list price" && <p className="text-[10.5px] text-ink-400">est.</p>}</td>
                  <td className="px-2 py-2 tabular">{d(r.promised)} → {d(r.delivered)}</td>
                  <td className="px-5 py-2">
                    {r.delay_days > 0 ? <Badge tone="amber">{r.delay_days} d late</Badge> : r.early_days > 0 ? <Badge tone="green">{r.early_days} d early</Badge> : <Badge tone="green">on time</Badge>}
                    {r.issue && <p className="mt-0.5 text-[11px] text-red-700">{r.issue}</p>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="px-5 py-2 text-[11px] text-ink-400">
          Linked to this site because each order was placed while the project ran and the vendor is the nearest fit. Values use the vendor&apos;s list price
          plus 18% GST{est ? " (or the typical price for the item where theirs isn't listed, marked est.)" : ""}; the history has no invoice prices. Synthetic demo data.
        </p>
      </Card>
    </div>
  );
}

function Stat({ k, v, note, tone }: { k: string; v: string; note?: string; tone?: "green" | "amber" }) {
  return (
    <div className="rounded-lg bg-canvas px-3 py-2">
      <p className="text-[11px] text-ink-500">{k}</p>
      <p className={tone === "amber" ? "text-[17px] font-semibold text-amber-700" : tone === "green" ? "text-[17px] font-semibold text-emerald-700" : "text-[17px] font-semibold text-ink-900"}>{v}</p>
      {note && <p className="text-[10.5px] text-ink-400">{note}</p>}
    </div>
  );
}
