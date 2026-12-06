"use client";

import * as React from "react";
import Link from "next/link";
import { ChevronDown, ChevronRight, ClipboardPaste, Globe, Search, Trash2, UserRound } from "lucide-react";
import { kaya, d, inr, num, type Conversation, type ReviewLookup, type VendorDetail } from "@/lib/kaya";
import { useLive } from "@/lib/live";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Textarea } from "@/components/ui/form";
import { Callout } from "@/components/ui/misc";
import { Md } from "@/components/kaya/md";
import { cn } from "@/lib/utils";

const KIND: Record<Conversation["kind"], string> = { rfq: "RFQ & order", referral: "Asked for a referral", first_contact: "First contact" };

/** Every conversation we've had with a vendor, newest first. What they told us (stock, rates, dates) is only known from here. */
export function ConversationsPanel({ items }: { items: Conversation[] }) {
  const [open, setOpen] = React.useState<number | null>(items.length ? 0 : null);
  if (!items.length)
    return <p className="text-[13px] text-ink-500">No conversations with this vendor yet. Stock, rates and dates are only known once we ask them: tick them in a shortlist and approve the RFQ.</p>;
  return (
    <div className="divide-y divide-line rounded-lg border border-line">
      {items.map((c, i) => (
        <div key={`${c.kind}-${c.inquiry_id ?? ""}-${i}`}>
          <button onClick={() => setOpen(open === i ? null : i)} className="flex w-full items-start gap-2 px-3 py-2.5 text-left hover:bg-canvas">
            {open === i ? <ChevronDown className="mt-0.5 h-4 w-4 text-ink-400" /> : <ChevronRight className="mt-0.5 h-4 w-4 text-ink-400" />}
            <div className="min-w-0 flex-1">
              <p className="text-[13px] font-medium text-ink-900">
                {c.title}
                <Badge className="ml-1.5" tone={c.kind === "rfq" ? "blue" : c.kind === "referral" ? "violet" : "slate"}>{KIND[c.kind]}</Badge>
                {c.by_person && <Badge className="ml-1" tone="amber">replies by a person</Badge>}
                {c.simulated && <Badge className="ml-1">simulated</Badge>}
              </p>
              <p className="text-[11.5px] text-ink-500">
                {c.status} · {c.messages.length} message{c.messages.length !== 1 && "s"} · last {d(c.updated_at, true)}
                {c.latest_quote && <> · latest quote {inr(c.latest_quote.unit_price, true)}/{c.latest_quote.unit.replace(/s$/, "")}
                  {c.latest_quote.ready_stock != null && <>, {num(c.latest_quote.ready_stock)} ready in stock</>}
                  {`, ${num(c.latest_quote.qty_by_required_date)} by the required date`}</>}
              </p>
            </div>
            {c.inquiry_id && <Link onClick={(e) => e.stopPropagation()} href={`/app/inquiries/${c.inquiry_id}`} className="text-[12px] text-brand-700 hover:underline">{c.inquiry_id}</Link>}
          </button>
          {open === i && (
            <div className="space-y-2 bg-canvas/60 px-3 py-3">
              {c.messages.map((m, j) => (
                <div key={j} className={cn("max-w-[85%] rounded-lg px-3 py-2 text-[12.5px]",
                  m.from === "buyer" ? "ml-auto bg-brand-50 text-ink-900" : m.from === "system" ? "mx-auto bg-transparent text-center text-ink-500" : "bg-surface ring-1 ring-line")}>
                  {m.from !== "system" && <p className="mb-0.5 text-[11px] font-medium text-ink-500">{m.name || (m.from === "buyer" ? "Us (KayaAI)" : "Vendor")} · {d(m.at, true)}</p>}
                  <Md text={m.text} />
                </div>
              ))}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}

/** For a real business found on the map: look it up by name and location (Google Places, web listings) and keep only matches. */
export function FindReviews({ v, onChange }: { v: VendorDetail; onChange: () => void }) {
  const { actor } = useLive();
  const [busy, setBusy] = React.useState(false);
  const [err, setErr] = React.useState<string | null>(null);
  const [res, setRes] = React.useState<ReviewLookup | null>(v.review_lookup ?? null);
  if (!v.online) return null;
  const run = async (refresh: boolean) => {
    if (!actor) return;
    setBusy(true);
    setErr(null);
    try {
      const r = await kaya.findReviews(actor, v.vendor.id, refresh);
      setRes(r);
      onChange();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const got = res?.found ?? [];
  return (
    <div className="mb-4 space-y-2 rounded-lg border border-line bg-canvas px-3 py-3 text-[13px]">
      <div className="flex flex-wrap items-center gap-2">
        <Globe className="h-4 w-4 text-ink-500" />
        <p className="flex-1 text-ink-700">
          {v.lookup_available
            ? <>Search for <b>{v.vendor.name}</b> by name and location on Google Maps and business listings. Only the business name and its area are sent to the search provider; nothing about what we&apos;re buying.</>
            : <>Automatic lookup needs a search key: a <b>Google Places</b> key gives the Google rating and up to 5 reviews (Brave or Tavily find listing pages). Add one in <Link href="/app/settings" className="text-brand-700 hover:underline">Settings → AI infrastructure</Link>, or paste what you find below.</>}
        </p>
        {v.lookup_available && (
          <Button size="sm" variant="outline" loading={busy} onClick={() => run(!!res)}>
            <Search className="h-4 w-4" /> {res ? "Search again" : "Find reviews online"}
          </Button>
        )}
      </div>
      {err && <Callout tone="danger">{err}</Callout>}
      {res && (
        <div className="space-y-1 text-[12.5px]">
          {got.length > 0
            ? <p className="text-emerald-700">Found {got.map((g) => `${g.source}${g.ratings[0] ? ` ${g.ratings[0].value}/5${g.ratings[0].count ? ` (${num(g.ratings[0].count)})` : ""}` : ""}, ${g.reviews.length} review${g.reviews.length !== 1 ? "s" : ""}`).join("; ")}. Added to the rating below; remove any that isn&apos;t this business.</p>
            : <p className="text-ink-600">No rating or reviews found for this exact business.</p>}
          <details className="text-ink-500">
            <summary className="cursor-pointer">What was searched{res.cached ? " (results from the last 7 days)" : ""}</summary>
            <ul className="mt-1 list-disc pl-5">
              {res.searched.map((x, i) => <li key={i}>{x}</li>)}
              {res.skipped.map((x, i) => <li key={`s${i}`} className="text-ink-400">Not used: {x}</li>)}
            </ul>
          </details>
        </div>
      )}
    </div>
  );
}

/** Paste what you found on Google Maps, Justdial, IndiaMART...: their ratings and reviews then count in the vendor rating. */
export function EvidencePanel({ v, onChange }: { v: VendorDetail; onChange: () => void }) {
  const { actor } = useLive();
  const [text, setText] = React.useState("");
  const [source, setSource] = React.useState("");
  const [url, setUrl] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [msg, setMsg] = React.useState<{ tone: "success" | "danger"; text: string } | null>(null);
  const submit = async () => {
    if (!actor) return;
    setBusy(true);
    setMsg(null);
    try {
      const r = await kaya.addEvidence(actor, v.vendor.id, text, source, url);
      const e = r.entry;
      setMsg({ tone: "success", text: `Added ${e.ratings.length} rating${e.ratings.length !== 1 ? "s" : ""}, ${e.reviews.length} review${e.reviews.length !== 1 ? "s" : ""}`
        + `${e.phones.length ? `, phone ${e.phones.join(", ")}` : ""}${e.address ? ", address" : ""}. Vendor rating is now ${r.vendor_rating.toFixed(1)}/5 (${r.rating_basis}).` });
      setText("");
      onChange();
    } catch (err) {
      setMsg({ tone: "danger", text: (err as Error).message });
    } finally {
      setBusy(false);
    }
  };
  const del = async (eid: string) => {
    await kaya.deleteEvidence(v.vendor.id, eid);
    onChange();
  };
  return (
    <div className="space-y-3 text-[13px]">
      <FindReviews v={v} onChange={onChange} />
      <p className="text-ink-600">
        KayaAI can&apos;t read Google or Justdial pages itself (Google needs an API key, Justdial blocks automated reading). If you found this vendor there, copy the
        rating line and the reviews and paste them here, for example <code className="rounded bg-canvas px-1">4.9/5 Justdial · 200 votes</code>. They&apos;re read on this
        server, combined with everything else by number of votes, and shown as &ldquo;pasted by you&rdquo;. Nothing is sent anywhere.
      </p>
      {v.evidence_check?.phone_mismatch && (
        <Callout tone="warning" title="Phone number differs">
          The pasted listing shows {v.evidence_check.phones.join(", ")}, but we have {v.vendor.contact?.phone ?? "another number"}. Check that it&apos;s the same business before relying on its reviews.
        </Callout>
      )}
      <Textarea rows={6} value={text} onChange={(e) => setText(e.target.value)} placeholder={"4.9/5 Justdial · 200 votes\nGoogle 4.6 ★ (38 reviews)\n“Good quality chairs, delivered on time.”\nService Rd, Shindevadi, Maharashtra 412205\n097646 12353"} aria-label="Pasted ratings and reviews" />
      <div className="grid gap-2 sm:grid-cols-[180px_1fr_auto]">
        <Input value={source} onChange={(e) => setSource(e.target.value)} placeholder="Source (e.g. Justdial)" aria-label="Source" />
        <Input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="Link to the listing (optional)" aria-label="Link" />
        <Button onClick={submit} loading={busy} disabled={text.trim().length < 3}><ClipboardPaste className="h-4 w-4" /> Add to rating</Button>
      </div>
      {msg && <Callout tone={msg.tone}>{msg.text}</Callout>}
      {v.evidence.length > 0 && (
        <div className="divide-y divide-line rounded-lg border border-line">
          {v.evidence.map((e) => (
            <div key={e.id} className="flex items-start gap-3 px-3 py-2">
              <div className="min-w-0 flex-1 text-[12.5px]">
                <p className="font-medium">{e.source} <span className="font-normal text-ink-500">· {e.found_online ? "found online" : `pasted by ${e.added_by}`} · {d(e.added_at, true)}</span>
                  {e.url && <> · <a href={e.url} target="_blank" rel="noreferrer" className="text-brand-700 hover:underline">listing</a></>}</p>
                {e.ratings.length > 0 && <p className="text-ink-700">{e.ratings.map((r) => `${r.value}/${r.best} ${r.source}${r.count ? ` (${num(r.count)} votes)` : ""}`).join(" · ")}</p>}
                {e.reviews.slice(0, 3).map((r, i) => <p key={i} className="truncate text-ink-500">“{r.text}”</p>)}
                {(e.phones.length > 0 || e.address) && <p className="text-ink-500">{[...e.phones, e.address].filter(Boolean).join(" · ")}</p>}
              </div>
              <button aria-label="Remove" onClick={() => del(e.id)} className="text-ink-400 hover:text-red-600"><Trash2 className="h-4 w-4" /></button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export function PortalHint({ v }: { v: VendorDetail }) {
  return (
    <p className="flex items-center gap-1.5 text-[12px] text-ink-500">
      <UserRound className="h-3.5 w-3.5" />
      {v.portal_human ? "A person replies for this vendor in the vendor portal." : "Replies come from this vendor's simulated agent."}{" "}
      <Link href={`/portal?vendor=${v.vendor.id}`} className="text-brand-700 hover:underline">Open vendor portal</Link>
    </p>
  );
}
