"use client";

import * as React from "react";
import Link from "next/link";
import { X, Bot, Store, ExternalLink, Truck, Send, UserRound } from "lucide-react";
import { kaya, inr, num, d, specText, type Thread, type Quote, type VendorDetail } from "@/lib/kaya";
import { useLive } from "@/lib/live";
import { Tabs } from "@/components/ui/tabs";
import { Skeleton } from "@/components/ui/misc";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/form";
import { ThreadTag, TrustTag, OrderTag } from "./tags";
import { TrustPanel } from "./trust";
import { AttachButton, PendingPhotos, PhotoStrip, usePhotos } from "./photos";
import { cn } from "@/lib/utils";

export function Drawer({ open, onClose, children, width = "max-w-2xl" }: { open: boolean; onClose: () => void; children: React.ReactNode; width?: string }) {
  React.useEffect(() => {
    if (!open) return;
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50" role="dialog" aria-modal>
      <div className="absolute inset-0 bg-ink-950/30 backdrop-blur-[1px]" onClick={onClose} />
      <div className={cn("absolute inset-y-0 right-0 flex w-full flex-col border-l border-line bg-surface shadow-[var(--shadow-pop)]", width)}>{children}</div>
    </div>
  );
}

/** Our agent's conversation with one vendor's agent on one inquiry, plus the quotation and the vendor's authenticity. */
export function VendorDrawer({ inquiryId, vendorId, onClose }: { inquiryId: string; vendorId: string | null; onClose: () => void }) {
  const { version } = useLive();
  const [t, setT] = React.useState<Thread | null>(null);
  const [v, setV] = React.useState<VendorDetail | null>(null);
  const [tab, setTab] = React.useState<"quote" | "chat" | "trust">("quote");
  const [err, setErr] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (!vendorId) return;
    kaya.vendorThread(inquiryId, vendorId).then(setT).catch((e) => setErr(e.message));
  }, [inquiryId, vendorId, version]);
  React.useEffect(() => {
    if (!vendorId) return;
    setT(null);
    setV(null);
    setTab("quote");
    kaya.vendor(vendorId).then(setV).catch(() => {});
  }, [vendorId]);

  return (
    <Drawer open={!!vendorId} onClose={onClose}>
      <div className="flex items-start justify-between gap-3 border-b border-line px-5 py-4">
        <div className="min-w-0">
          <p className="text-[12px] text-ink-500">{t ? `${t.inquiry_id} · ${t.title}` : inquiryId}</p>
          <h2 className="mt-0.5 truncate text-lg font-semibold text-ink-950">{t?.vendor_name ?? v?.vendor.name ?? "…"}</h2>
          <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
            {t && <ThreadTag s={t.status} />}
            {t && <TrustTag t={t.trust_level} score={t.trust_score} />}
            {v && <Badge>{v.vendor.type} · {v.vendor.city}</Badge>}
          </div>
        </div>
        <div className="flex items-center gap-1">
          {vendorId && (
            <Link href={`/app/vendors/${vendorId}`} className="rounded-md p-1.5 text-ink-500 hover:bg-ink-900/5" title="Open vendor profile"><ExternalLink className="h-4 w-4" /></Link>
          )}
          <button onClick={onClose} className="rounded-md p-1.5 text-ink-500 hover:bg-ink-900/5" aria-label="Close"><X className="h-4 w-4" /></button>
        </div>
      </div>
      <Tabs
        className="px-5"
        value={tab}
        onChange={setTab}
        tabs={[
          { value: "quote", label: "Quotation" },
          { value: "chat", label: "Negotiation", count: t?.messages.length },
          { value: "trust", label: "Authenticity & history" },
        ]}
      />
      <div className="flex-1 overflow-y-auto px-5 py-4">
        {err && <p className="text-sm text-red-600">{err}</p>}
        {!t && !err && <div className="space-y-3"><Skeleton className="h-24" /><Skeleton className="h-48" /></div>}
        {t && tab === "quote" && <QuoteView t={t} />}
        {t && tab === "chat" && <Conversation t={t} onSent={setT} />}
        {tab === "trust" && (v ? <TrustPanel card={v} /> : <Skeleton className="h-48" />)}
      </div>
    </Drawer>
  );
}

function QuoteView({ t }: { t: Thread }) {
  const q = t.latest_quote;
  if (!q)
    return (
      <div className="rounded-xl border border-dashed border-line-strong p-6 text-center text-sm text-ink-500">
        {t.status === "declined" ? "This vendor declined to quote." : t.status === "no_response" ? "No quotation arrived before the response deadline." : "No quotation received yet. Vendors usually take 1 to 5 days to reply."}
      </div>
    );
  const opening = t.quotes[0];
  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-line">
        <div className="flex items-center justify-between border-b border-line px-4 py-2.5">
          <p className="text-sm font-semibold">{q.final ? "Final quotation" : `Quotation, revision ${q.revision}`}</p>
          <span className="text-[12px] text-ink-500">quoted {d(q.quoted_at, true)} · valid {q.validity_days} days</span>
        </div>
        <div className="px-4 py-3">
          <p className="text-[13.5px] font-medium text-ink-900">{q.product}</p>
          <p className="text-[12px] text-ink-500">SKU {q.sku} · {specText(q.specs)} · warranty {q.warranty_months} months</p>
          <dl className="mt-3 divide-y divide-line text-[13.5px]">
            <Row k="Per-unit cost" v={<>{inr(q.unit_price, true)}{opening && opening.unit_price !== q.unit_price && <span className="ml-2 text-[12px] text-ink-400 line-through">{inr(opening.unit_price, true)}</span>}</>} />
            <Row k={`Quantity`} v={`${num(q.quantity)} ${q.unit}`} />
            <Row k="Total cost (before GST)" v={inr(q.subtotal)} />
            <Row k={`GST @ ${q.gst_pct}%`} v={inr(q.gst)} />
            <Row k="Cost after GST" v={inr(q.total_after_gst)} />
            <Row k={`Transportation (${q.freight_mode}, ${num(q.distance_km)} km)`} v={q.freight_included ? <Badge tone="green">Included by vendor</Badge> : inr(q.freight)} />
            <Row k="Total landed cost" v={<span className="text-base font-semibold">{inr(q.total)}</span>} />
            <Row k="Landed cost per unit" v={inr(q.per_unit_landed, true)} />
          </dl>
        </div>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <Info icon={<Truck className="h-4 w-4" />} title="Delivery">
          <p>Full {num(q.quantity)}: <b>{d(q.full_qty_date)}</b>{q.full_qty_days !== null && <> ({q.full_qty_days} days incl. {q.transit_days} days transit)</>}</p>
          <p className="mt-1">By your required date: <b>{num(q.qty_by_required_date)}</b> {q.unit}
            {q.qty_by_required_date < q.quantity && <Badge tone="amber" className="ml-1">partial</Badge>}</p>
        </Info>
        <Info icon={<Store className="h-4 w-4" />} title="Commercial terms">
          <p>Payment: {q.payment_terms}</p>
          <p className="mt-1">List price {inr(q.list_price, true)} / unit</p>
        </Info>
      </div>
      {t.quotes.length > 1 && (
        <div>
          <p className="mb-1.5 text-[12px] font-medium uppercase tracking-wide text-ink-500">Price movement</p>
          <div className="flex flex-wrap items-center gap-1.5 text-[13px]">
            {t.quotes.map((x, i) => (
              <React.Fragment key={i}>
                {i > 0 && <span className="text-ink-300">→</span>}
                <span className={cn("rounded-md px-2 py-0.5 tabular", i === t.quotes.length - 1 ? "bg-emerald-50 font-semibold text-emerald-700" : "bg-canvas text-ink-700")}>{inr(x.unit_price, true)}</span>
              </React.Fragment>
            ))}
            <span className="ml-2 text-ink-500">saved {inr((t.quotes[0].unit_price - q.unit_price) * q.quantity)} on this quotation</span>
          </div>
        </div>
      )}
      {t.orders.length > 0 && (
        <div>
          <p className="mb-1.5 text-[12px] font-medium uppercase tracking-wide text-ink-500">Orders</p>
          {t.orders.map((o) => (
            <div key={o.id} className="flex items-center justify-between rounded-lg border border-line px-3 py-2 text-[13px]">
              <span className="font-medium">{o.id} · {num(o.quantity)} {o.unit}</span>
              <span className="flex items-center gap-2">ETA {d(o.eta)} <OrderTag s={o.stage} late={!!(o.eta && o.promised && o.eta.slice(0, 10) > o.promised.slice(0, 10) && o.stage !== "delivered")} /></span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function Row({ k, v }: { k: React.ReactNode; v: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-4 py-2">
      <dt className="text-ink-500">{k}</dt>
      <dd className="text-right font-medium tabular text-ink-900">{v}</dd>
    </div>
  );
}

function Info({ icon, title, children }: { icon: React.ReactNode; title: string; children: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-line px-4 py-3 text-[13px] text-ink-700">
      <p className="mb-1 flex items-center gap-1.5 text-[12px] font-medium uppercase tracking-wide text-ink-500">{icon}{title}</p>
      {children}
    </div>
  );
}

export function Conversation({ t, onSent }: { t: Thread; onSent?: (t: Thread) => void }) {
  return (
    <div className="space-y-3">
      <p className="text-[12px] text-ink-500">
        Messages between <b>KayaAI (our buyer agent)</b> and <b>the sales agent of {t.vendor_name}</b>. Both sides are software agents in this
        simulation; the vendor agent never reveals its lowest price. You can also write to them yourself at the bottom.
      </p>
      {t.messages.map((m) => {
        const mine = m.from === "buyer";
        const you = mine && m.by_user;
        const q = (m.data && "unit_price" in m.data ? (m.data as unknown as Quote) : null);
        return (
          <div key={m.id} className={cn("flex gap-2", mine ? "flex-row-reverse" : "flex-row")}>
            <div className={cn("mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full", mine ? "bg-brand-100 text-brand-700" : "bg-amber-100 text-amber-800")}>
              {you ? <UserRound className="h-4 w-4" /> : mine ? <Bot className="h-4 w-4" /> : <Store className="h-4 w-4" />}
            </div>
            <div className={cn("max-w-[85%] rounded-2xl px-3.5 py-2.5 text-[13px] leading-relaxed", mine ? "rounded-tr-sm bg-brand-600 text-white" : "rounded-tl-sm border border-line bg-canvas text-ink-800")}>
              <p className={cn("mb-0.5 text-[11px]", mine ? "text-white/70" : "text-ink-400")}>
                {you ? `You (${m.name})` : mine ? "KayaAI buyer agent" : `${t.vendor_name} agent`} · {d(m.at, true)} · {m.kind.replace(/_/g, " ")}
              </p>
              <p className="whitespace-pre-line">{m.text}</p>
              <PhotoStrip items={m.attachments} />
              {q && (
                <p className={cn("mt-1.5 rounded-lg px-2 py-1 text-[12px] tabular", mine ? "bg-white/10" : "bg-surface")}>
                  {inr(q.unit_price, true)}/unit · total {inr(q.total)} incl. GST{q.freight_included ? " & freight" : ` + freight ${inr(q.freight)}`}
                  {q.full_qty_date && <> · full qty {d(q.full_qty_date)}</>}
                </p>
              )}
              {mine && !you && m.data && typeof (m.data as Record<string, unknown>).reason === "string" && (m.data as Record<string, unknown>).reason !== "" && (
                <p className="mt-1.5 rounded-lg bg-white/10 px-2 py-1 text-[11.5px] text-white/85" title="Internal note: not sent to the vendor">
                  Why (qwen, internal): {String((m.data as Record<string, unknown>).reason)}
                </p>
              )}
              {m.kind === "delivery_status" && m.data && "eta" in m.data && (
                <p className="mt-1 flex items-center gap-1 text-[12px] text-ink-500"><Truck className="h-3 w-3" /> ETA reported: {d(String(m.data.eta))}</p>
              )}
            </div>
          </div>
        );
      })}
      {onSent && <WriteToVendor t={t} onSent={onSent} />}
    </div>
  );
}

/** The user's own message to the vendor, e.g. one last price after our negotiation. */
function WriteToVendor({ t, onSent }: { t: Thread; onSent: (t: Thread) => void }) {
  const { actor } = useLive();
  const [text, setText] = React.useState("");
  const photos = usePhotos();
  const [busy, setBusy] = React.useState(false);
  const [note, setNote] = React.useState<{ ok: boolean; text: string } | null>(null);
  if (t.status === "declined" || t.status === "no_response") return null;
  const q = t.latest_quote;
  const send = async () => {
    if (!actor) return;
    setBusy(true);
    setNote(null);
    try {
      const r = await kaya.writeToVendor(actor, t.inquiry_id, t.vendor_id, text, photos.ids);
      setText("");
      photos.clear();
      setNote({ ok: true, text: r.note });
      onSent(r.thread);
    } catch (e) {
      setNote({ ok: false, text: (e as Error).message });
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="sticky bottom-0 mt-4 space-y-2 border-t border-line bg-surface pt-3">
      <p className="text-[12px] text-ink-500">
        Write to {t.vendor_name} yourself.{" "}
        {t.status === "ordered" ? "Ask about the delivery, or anything else." : q ? `Their current price is ${inr(q.unit_price, true)}/unit; put a price in your message to make your own offer.` : ""}
      </p>
      <PendingPhotos items={photos.items} onRemove={photos.remove} error={photos.error} />
      <Textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} onPaste={photos.onPaste} aria-label={`Message to ${t.vendor_name}`}
        placeholder={t.status === "ordered" ? "Any update on dispatch? When will it reach the site?" : q ? `We can close today at ₹${Math.round(q.unit_price * 0.97).toLocaleString("en-IN")} per unit.` : "Your message"} />
      <div className="flex items-center justify-between gap-2">
        <AttachButton onFiles={photos.add} busy={photos.uploading} disabled={busy} label={`Attach photos for ${t.vendor_name}`} />
        {note ? <p className={cn("flex-1 text-[12px]", note.ok ? "text-ink-500" : "text-red-600")}>{note.text}</p> : <span className="flex-1" />}
        <Button size="sm" onClick={send} loading={busy} disabled={(text.trim().length < 2 && !photos.items.length) || photos.uploading}><Send className="h-3.5 w-3.5" /> Send</Button>
      </div>
    </div>
  );
}
