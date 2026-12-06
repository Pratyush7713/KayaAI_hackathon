"use client";

/** Vendor portal: a test harness where a person plays a vendor. Switch a vendor to "I'll reply myself", get it into an RFQ from the
 *  manager's assistant, then quote, negotiate, confirm the PO and report delivery here. KayaAI handles these replies exactly like
 *  a simulated vendor agent's, so any scenario (late delivery, extra money, refusing to drop the price...) can be tested. */
import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowLeft, Bot, Inbox, Loader2, Search, Send, Store, UserRound } from "lucide-react";
import { kaya, d, inr, num, type Actor, type PortalAction, type PortalThread, type PortalVendor, type PortalView } from "@/lib/kaya";
import { Logo } from "@/components/app/logo";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Input, Select, Textarea } from "@/components/ui/form";
import { Callout } from "@/components/ui/misc";
import { Md } from "@/components/kaya/md";
import { PhotoStrip } from "@/components/kaya/photos";
import { ThreadTag } from "@/components/kaya/tags";
import { cn } from "@/lib/utils";

const ACTIONS: PortalAction[] = ["quotation", "revised_quotation", "final_offer", "accept", "regret", "capacity_reply", "order_ack", "delivery_status", "message"];
const ACTION_LABEL: Record<PortalAction, string> = {
  quotation: "Send quotation", revised_quotation: "Revise price", final_offer: "Final offer", accept: "Accept their price",
  regret: "Decline", capacity_reply: "Answer capacity", order_ack: "Confirm the PO", delivery_status: "Send delivery update", message: "Send message",
};
const WAITING: Record<string, string> = {
  rfq: "They want a quotation", counter_offer: "They made a counter-offer", capacity_query: "They ask what you can deliver by a new date",
  purchase_order: "Purchase order received: confirm it", delivery_status_query: "They ask for a delivery update",
};

export default function PortalPage() {
  return (
    <React.Suspense fallback={<div className="flex min-h-screen items-center justify-center"><Loader2 className="h-5 w-5 animate-spin text-ink-400" /></div>}>
      <Portal />
    </React.Suspense>
  );
}

function Portal() {
  const params = useSearchParams();
  const router = useRouter();
  const vid = params.get("vendor");
  const [vendors, setVendors] = React.useState<PortalVendor[] | null>(null);
  const [view, setView] = React.useState<PortalView | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [q, setQ] = React.useState("");

  const loadVendors = React.useCallback(() => kaya.portalVendors().then(setVendors).catch((e) => setError((e as Error).message)), []);
  const loadView = React.useCallback(() => {
    if (!vid) return Promise.resolve();
    return kaya.portal(vid).then((v) => { setView(v); setError(null); }).catch((e) => setError((e as Error).message));
  }, [vid]);

  React.useEffect(() => {
    loadVendors();
    const t = setInterval(() => document.visibilityState === "visible" && loadVendors(), 8000);
    return () => clearInterval(t);
  }, [loadVendors]);
  React.useEffect(() => {
    setView(null);
    loadView();
    const t = setInterval(() => document.visibilityState === "visible" && loadView(), 3000);
    return () => clearInterval(t);
  }, [loadView]);

  const actor: Actor | null = view ? { name: `${view.vendor.name} (vendor portal)`, role: "vendor", email: "vendor-portal@kaya.demo" } : null;
  const shown = (vendors ?? []).filter((v) => !q || `${v.name} ${v.city} ${v.categories.join(" ")}`.toLowerCase().includes(q.toLowerCase()));
  const pick = (id: string) => router.push(`/portal?vendor=${encodeURIComponent(id)}`);

  return (
    <div className="min-h-screen bg-canvas">
      <header className="sticky top-0 z-10 flex h-14 items-center gap-3 border-b border-line bg-surface px-4">
        <Logo href="/portal" />
        <Badge tone="amber"><Store className="mr-1 inline h-3 w-3" />Vendor portal · test harness</Badge>
        <span className="hidden text-[12px] text-ink-500 md:inline">You reply as the vendor; KayaAI treats your replies like a real vendor&apos;s.</span>
        <Link href="/app/assistant" className="ml-auto inline-flex items-center gap-1 text-[13px] font-medium text-brand-700 hover:underline"><ArrowLeft className="h-3.5 w-3.5" /> Back to KayaAI (manager)</Link>
      </header>
      <div className="mx-auto grid max-w-[1400px] gap-4 p-4 lg:grid-cols-[300px_1fr]">
        <aside className="space-y-2">
          <div className="relative">
            <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-ink-400" />
            <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Log in as a vendor…" className="pl-8" aria-label="Find vendor" />
          </div>
          <p className="px-1 text-[11.5px] text-ink-500">Vendors with messages waiting first, then those you play, then recent shortlists.</p>
          <div className="max-h-[calc(100vh-170px)] divide-y divide-line overflow-y-auto rounded-xl border border-line bg-surface">
            {!vendors && <p className="p-3 text-[13px] text-ink-500">Loading…</p>}
            {shown.slice(0, 120).map((v) => (
              <button key={v.id} onClick={() => pick(v.id)} className={cn("block w-full px-3 py-2 text-left hover:bg-canvas", v.id === vid && "bg-brand-50/60")}>
                <p className="flex items-center gap-1.5 text-[13px] font-medium text-ink-900">
                  <span className="truncate">{v.name}</span>
                  {v.waiting > 0 && <Badge tone="amber">{v.waiting} waiting</Badge>}
                  {v.human && <UserRound className="h-3.5 w-3.5 shrink-0 text-brand-600" aria-label="you reply" />}
                </p>
                <p className="truncate text-[11.5px] text-ink-500">{v.city} · {v.type}{v.online ? " · found online" : ""} · {v.categories.slice(0, 3).join(", ")}</p>
              </button>
            ))}
          </div>
        </aside>
        <main className="min-w-0 space-y-4">
          {error && <Callout tone="danger">{error}</Callout>}
          {!vid && <Intro />}
          {vid && !view && !error && <Loader2 className="h-5 w-5 animate-spin text-ink-400" />}
          {view && actor && <VendorDesk view={view} actor={actor} onChange={(v) => { setView(v); loadVendors(); }} reload={loadView} />}
        </main>
      </div>
    </div>
  );
}

function Intro() {
  return (
    <Card>
      <CardHeader title="Test KayaAI by playing a vendor" icon={<Store className="h-4 w-4" />} />
      <CardBody className="space-y-2 text-[13.5px] text-ink-700">
        <ol className="list-decimal space-y-1 pl-5">
          <li>Pick a vendor on the left (one that sells what you&apos;ll ask for) and switch it to <b>I&apos;ll reply myself</b>.</li>
          <li>As the manager, ask the assistant for that item, e.g. <i>“200 MCB 32A for the Hinjewadi site in 3 weeks”</i>, and tick this vendor in the shortlist before approving.</li>
          <li>The RFQ appears here. Quote high, refuse to negotiate, offer only part of the quantity, confirm the PO late, ask for extra money after the PO… and watch how KayaAI reacts.</li>
        </ol>
        <p className="text-[12.5px] text-ink-500">Vendors you don&apos;t switch keep replying through their simulated agents. Your replies are stored like any vendor message; nothing goes outside this server.</p>
      </CardBody>
    </Card>
  );
}

function VendorDesk({ view, actor, onChange, reload }: { view: PortalView; actor: Actor; onChange: (v: PortalView) => void; reload: () => void }) {
  const [busy, setBusy] = React.useState(false);
  const toggle = async () => {
    setBusy(true);
    try {
      await kaya.portalMode(actor, view.vendor.id, !view.human);
      reload();
    } finally {
      setBusy(false);
    }
  };
  const waiting = view.threads.filter((t) => t.awaiting);
  return (
    <>
      <Card>
        <CardBody className="flex flex-wrap items-center gap-4">
          <div className="min-w-0 flex-1">
            <p className="text-[17px] font-semibold text-ink-950">{view.vendor.name}</p>
            <p className="text-[12.5px] text-ink-500">{view.vendor.type} · {view.vendor.city}, {view.vendor.state} · payment: {view.vendor.payment_terms} · business date {d(view.clock.now, true)}</p>
          </div>
          <div className="flex items-center gap-2 rounded-lg border border-line px-3 py-2">
            <span className={cn("text-[13px]", !view.human && "font-semibold")}><Bot className="mr-1 inline h-3.5 w-3.5" />Simulated agent</span>
            <button role="switch" aria-checked={view.human} disabled={busy} onClick={toggle}
              className={cn("relative h-5 w-9 rounded-full transition", view.human ? "bg-brand-600" : "bg-ink-300")}>
              <span className={cn("absolute top-0.5 h-4 w-4 rounded-full bg-white shadow transition-all", view.human ? "left-[18px]" : "left-0.5")} />
            </button>
            <span className={cn("text-[13px]", view.human && "font-semibold")}><UserRound className="mr-1 inline h-3.5 w-3.5" />I&apos;ll reply myself</span>
          </div>
        </CardBody>
        <p className="border-t border-line px-5 py-2 text-[12px] text-ink-500">
          {view.human ? "New RFQs to this vendor wait for your reply here (nothing answers automatically). RFQs sent before you switched stay with the simulated agent."
            : "The simulated agent answers new RFQs on the simulated clock. Switch to reply yourself before the manager sends the RFQ."}
        </p>
      </Card>

      {view.threads.length === 0 && (
        <Callout title="No RFQs for this vendor yet">
          In KayaAI (as the manager), ask for something this vendor sells, e.g. {view.products.slice(0, 2).map((p) => `“${p.name}”`).join(" or ")}, and tick <b>{view.vendor.name}</b> in the shortlist before approving.
        </Callout>
      )}
      {waiting.length > 0 && <p className="flex items-center gap-1.5 text-[13px] font-medium text-amber-800"><Inbox className="h-4 w-4" /> {waiting.length} conversation{waiting.length > 1 && "s"} waiting for your reply</p>}
      {view.threads.map((t) => <ThreadDesk key={t.inquiry_id} t={t} vid={view.vendor.id} actor={actor} onChange={onChange} />)}

      <Card>
        <CardHeader title="Your catalogue (only you see your stock)" />
        <div className="overflow-x-auto">
          <table className="w-full min-w-[560px] text-[12.5px]">
            <thead className="border-b border-line bg-canvas text-left text-ink-500">
              <tr><th className="px-4 py-2 font-medium">Product</th><th className="px-3 py-2 text-right font-medium">List price</th><th className="px-3 py-2 text-right font-medium">Stock</th><th className="px-3 py-2 text-right font-medium">MOQ · dispatch</th></tr>
            </thead>
            <tbody className="divide-y divide-line">
              {view.products.map((p) => (
                <tr key={p.sku}><td className="px-4 py-1.5">{p.name} <span className="text-ink-400">{p.sku}</span></td><td className="px-3 py-1.5 text-right tabular">{inr(p.list_price, true)}</td>
                  <td className="px-3 py-1.5 text-right tabular">{num(p.stock)}</td><td className="px-3 py-1.5 text-right tabular">{num(p.moq)} · {p.dispatch_days} d</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </>
  );
}

function ThreadDesk({ t, vid, actor, onChange }: { t: PortalThread; vid: string; actor: Actor; onChange: (v: PortalView) => void }) {
  const end = React.useRef<HTMLDivElement>(null);
  return (
    <Card className={cn(t.awaiting && "ring-2 ring-amber-300")}>
      <CardHeader
        title={<span>{t.rfq_id} · {num(t.rfq.quantity)} {t.rfq.unit} {t.rfq.item} <span className="font-normal text-ink-500">({t.rfq.spec_text})</span></span>}
        description={`From ${t.buyer} (${t.buyer_contact}) · deliver to ${t.rfq.deliver_to} by ${d(t.rfq.required_by)} · quotes due ${d(t.rfq.response_due)}`}
        action={<div className="flex items-center gap-1.5">{!t.manual && <Badge>simulated agent</Badge>}<ThreadTag s={t.status} /></div>}
      />
      <CardBody className="space-y-3">
        {t.rfq.site_receiving && <p className="text-[12px] text-ink-500">Site receiving: {t.rfq.site_receiving}</p>}
        <div className="max-h-[420px] space-y-2 overflow-y-auto rounded-lg bg-canvas p-3">
          {t.messages.map((m) => (
            <div key={m.id} className={cn("max-w-[85%] rounded-lg px-3 py-2 text-[12.5px]",
              m.from === "vendor" ? "ml-auto bg-brand-50" : m.from === "system" ? "mx-auto text-center text-ink-500" : "bg-surface ring-1 ring-line")}>
              {m.from !== "system" && <p className="mb-0.5 text-[11px] font-medium text-ink-500">{m.from === "vendor" ? "You" : "KayaAI (buyer)"} · {d(m.at, true)}</p>}
              <Md text={m.text} />
              <PhotoStrip items={m.attachments} />
            </div>
          ))}
          <div ref={end} />
        </div>
        {t.latest_quote && (
          <p className="text-[12px] text-ink-600">Your latest offer: <b>{inr(t.latest_quote.unit_price, true)}</b>/{t.latest_quote.unit.replace(/s$/, "")} + {t.latest_quote.gst_pct}% GST,
            {t.latest_quote.freight_included ? " freight included" : ` freight ${inr(t.latest_quote.freight)}`}, {num(t.latest_quote.qty_by_required_date)} by the required date{t.latest_quote.final && " (final)"}</p>
        )}
        {t.orders.map((o) => (
          <p key={o.id} className="text-[12px] text-ink-600">PO <b>{o.id}</b>: {num(o.quantity)} at {inr(o.unit_price, true)} = {inr(o.total)} · {o.stage.replace("_", " ")}{o.promised && ` · you committed ${d(o.promised)}`}</p>
        ))}
        {t.manual && <ReplyBox t={t} vid={vid} actor={actor} onChange={onChange} />}
      </CardBody>
    </Card>
  );
}

function ReplyBox({ t, vid, actor, onChange }: { t: PortalThread; vid: string; actor: Actor; onChange: (v: PortalView) => void }) {
  const aw = t.awaiting;
  const actions: PortalAction[] = [...t.actions, "message"];
  const [action, setAction] = React.useState<PortalAction>(actions[0]);
  const first = (t.actions.find((a) => ACTIONS.includes(a)) ?? "message") as PortalAction;
  React.useEffect(() => setAction(first), [aw?.type, aw?.at, first]);
  const q = t.latest_quote;
  const order = aw?.order_id ? t.orders.find((o) => o.id === aw.order_id) : t.orders[0];
  const [f, setF] = React.useState<Record<string, string | boolean>>({});
  const [text, setText] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [err, setErr] = React.useState<string | null>(null);
  React.useEffect(() => {
    setF({
      unit_price: String(q?.unit_price ?? t.product.list_price ?? ""), gst_pct: String(q?.gst_pct ?? t.product.gst_pct ?? 18),
      freight_included: q?.freight_included ?? false, freight: String(q?.freight ?? Math.round(t.product.freight_estimate ?? 0)),
      qty_by_required_date: String(q?.qty_by_required_date ?? t.quantity), full_qty_date: (q?.full_qty_date ?? t.rfq.required_by).slice(0, 10),
      ready_stock: "", payment_terms: q?.payment_terms ?? "", warranty_months: String(q?.warranty_months ?? 12),
      promised: (t.rfq.required_by ?? "").slice(0, 10), stage: "confirmed", eta: (order?.eta ?? order?.promised ?? t.rfq.required_by ?? "").slice(0, 10),
      damaged: "0", extra_per_unit: "",
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [aw?.type, aw?.at]);
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setF((x) => ({ ...x, [k]: e.target.type === "checkbox" ? (e.target as HTMLInputElement).checked : e.target.value }));
  const submit = async () => {
    setBusy(true);
    setErr(null);
    try {
      const fields: Record<string, unknown> = {};
      for (const [k, v] of Object.entries(f)) if (v !== "") fields[k] = typeof v === "string" && /^-?\d+(\.\d+)?$/.test(v) && !k.includes("date") && k !== "promised" && k !== "eta" ? Number(v) : v;
      onChange(await kaya.portalReply(actor, vid, t.inquiry_id, action, text, fields));
      setText("");
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const quoteLike = ["quotation", "revised_quotation", "final_offer"].includes(action);
  return (
    <div className="rounded-lg border border-line p-3">
      {aw ? <p className="mb-2 text-[13px] font-medium text-amber-800">{WAITING[aw.type] ?? aw.type}
        {aw.type === "counter_offer" && aw.target_unit_price != null && <>: they ask for <b>{inr(aw.target_unit_price, true)}</b> per unit{aw.ask_freight_included && " with freight included"}</>}
        {aw.type === "capacity_query" && aw.required_by && <>: by {d(aw.required_by)}</>}
        {aw.type === "purchase_order" && aw.quantity != null && <>: {num(aw.quantity)} at {inr(aw.unit_price ?? null, true)}</>}
      </p> : <p className="mb-2 text-[12.5px] text-ink-500">Nothing waiting for a reply. You can still send a message.</p>}
      <div className="flex flex-wrap gap-1.5">
        {actions.map((a) => (
          <button key={a} onClick={() => setAction(a)} className={cn("rounded-md px-2.5 py-1 text-[12.5px] font-medium", action === a ? "bg-ink-900 text-white" : "bg-canvas text-ink-700 hover:bg-ink-900/5")}>{ACTION_LABEL[a]}</button>
        ))}
      </div>
      <div className="mt-3 grid gap-2 sm:grid-cols-3">
        {quoteLike && <>
          <L k="Unit price (₹, ex-GST)"><Input value={f.unit_price as string} onChange={set("unit_price")} inputMode="decimal" /></L>
          <L k="GST %"><Input value={f.gst_pct as string} onChange={set("gst_pct")} inputMode="decimal" /></L>
          <L k="Freight to site (₹)"><div className="flex items-center gap-2"><Input value={f.freight as string} onChange={set("freight")} disabled={!!f.freight_included} inputMode="decimal" />
            <label className="flex shrink-0 items-center gap-1 text-[12px]"><input type="checkbox" checked={!!f.freight_included} onChange={set("freight_included")} /> included</label></div></L>
          <L k={`Qty you can deliver by ${d(t.rfq.required_by)}`}><Input value={f.qty_by_required_date as string} onChange={set("qty_by_required_date")} inputMode="numeric" /></L>
          <L k="Date for the full quantity"><Input type="date" value={f.full_qty_date as string} onChange={set("full_qty_date")} /></L>
          <L k="Ready stock (optional)"><Input value={f.ready_stock as string} onChange={set("ready_stock")} inputMode="numeric" placeholder="e.g. 400" /></L>
          <L k="Payment terms"><Input value={f.payment_terms as string} onChange={set("payment_terms")} placeholder="30% advance, 70% on delivery" /></L>
          <L k="Warranty (months)"><Input value={f.warranty_months as string} onChange={set("warranty_months")} inputMode="numeric" /></L>
        </>}
        {action === "capacity_reply" && <>
          <L k={`Qty you can deliver by ${d(aw?.required_by)}`}><Input value={f.qty_by_required_date as string} onChange={set("qty_by_required_date")} inputMode="numeric" /></L>
          <L k="Date for the full quantity"><Input type="date" value={f.full_qty_date as string} onChange={set("full_qty_date")} /></L>
        </>}
        {action === "order_ack" && <L k="Delivery date you commit to"><Input type="date" value={f.promised as string} onChange={set("promised")} /></L>}
        {action === "delivery_status" && <>
          <L k="Stage"><Select value={f.stage as string} onChange={set("stage")}>
            <option value="confirmed">Confirmed, preparing</option><option value="in_production">In production</option>
            <option value="in_transit">Dispatched / in transit</option><option value="delivered">Delivered</option></Select></L>
          {f.stage !== "delivered" && <L k="Expected at site"><Input type="date" value={f.eta as string} onChange={set("eta")} /></L>}
          {f.stage === "delivered" && <L k="Units damaged"><Input value={f.damaged as string} onChange={set("damaged")} inputMode="numeric" /></L>}
          <L k="Ask for extra money (₹ per unit, optional)"><Input value={f.extra_per_unit as string} onChange={set("extra_per_unit")} inputMode="decimal" placeholder="e.g. 25" /></L>
        </>}
      </div>
      <Textarea className="mt-2" rows={2} value={text} onChange={(e) => setText(e.target.value)}
        placeholder={action === "message" ? "Write to the buyer…" : "Message (optional; a standard line is written if left empty)"} />
      {err && <p className="mt-1 text-[12.5px] text-red-600">{err}</p>}
      <div className="mt-2 flex justify-end"><Button size="sm" onClick={submit} loading={busy}><Send className="h-3.5 w-3.5" /> {ACTION_LABEL[action]}</Button></div>
    </div>
  );
}

function L({ k, children }: { k: string; children: React.ReactNode }) {
  return <label className="block text-[11.5px] text-ink-500">{k}<div className="mt-0.5">{children}</div></label>;
}
