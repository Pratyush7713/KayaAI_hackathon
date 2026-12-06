"use client";

import * as React from "react";
import Link from "next/link";
import { ArrowUp, Bot, Sparkles, Loader2, Inbox, MapPin, X, Eraser, History } from "lucide-react";
import { useLive, useLiveQuery } from "@/lib/live";
import { kaya, d, simAgo } from "@/lib/kaya";
import { ChatCard } from "@/components/kaya/cards";
import { InquiryTag } from "@/components/kaya/tags";
import { Md } from "@/components/kaya/md";
import { AttachButton, PendingPhotos, PhotoStrip, usePhotos } from "@/components/kaya/photos";
import { cn } from "@/lib/utils";

const EXAMPLES = [
  "I want to order 1000 switch board of 15V and 3A",
  "We need 1,00,000 switch boards 24V 5A DC at our Chennai centre within 2 months",
  "I need 1000 bulbs for our Mumbai office in 3 weeks",
  "What's the difference between an MCB and an MCCB?",
  "What's the status on 1000 switches?",
  "Where are my deliveries?",
];

export default function AssistantPage() {
  const { chat, send, busy, actor, refresh, clearChat, restoreChat } = useLive();
  const [text, setText] = React.useState("");
  const photos = usePhotos();
  const endRef = React.useRef<HTMLDivElement>(null);
  const taRef = React.useRef<HTMLTextAreaElement>(null);
  const count = chat?.messages.length ?? 0;
  const { data: inquiries } = useLiveQuery(() => kaya.inquiries(actor?.email), [actor?.email]);
  // opened with "Order for this site" on a project page: new requests go to that site
  const [site, setSite] = React.useState<{ id: string; name: string; short: string; city: string; pincode: string } | null>(null);
  React.useEffect(() => {
    const id = new URLSearchParams(window.location.search).get("site");
    if (!id) return;
    kaya.project(id).then((p) => { setSite({ id: p.id, name: p.name, short: p.short, city: p.city, pincode: p.pincode }); taRef.current?.focus(); }).catch(() => {});
  }, []);
  const clearSite = () => {
    setSite(null);
    window.history.replaceState(null, "", "/app/assistant");
  };

  const first = React.useRef(true);
  React.useEffect(() => {
    if (!count) return;
    // jump straight to the latest message on open; animate only for new messages afterwards
    const t = setTimeout(() => endRef.current?.scrollIntoView({ behavior: first.current ? "auto" : "smooth" }), first.current ? 50 : 0);
    first.current = false;
    return () => clearTimeout(t);
  }, [count]);

  React.useEffect(() => {
    if (actor && chat?.unread) kaya.markRead(actor.email).then(() => refresh()).catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [count]);

  const submit = async (t?: string) => {
    const msg = (t ?? text).trim();
    const ids = t ? [] : photos.ids;
    if ((!msg && !ids.length) || busy || photos.uploading) return;
    setText("");
    try {
      await send(msg, site?.id, ids);
      if (ids.length) photos.clear();
    } catch {
      setText(msg);
    }
    taRef.current?.focus();
  };

  return (
    <div className="-mx-4 -my-6 flex h-[calc(100vh-56px)] md:-mx-8 md:-my-8">
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex items-center gap-2 border-b border-line bg-surface/80 px-4 py-2 text-[12.5px] md:px-8">
          <span className="font-medium text-ink-700">KayaAI assistant</span>
          {(chat?.hidden ?? 0) > 0 && (
            <button onClick={() => restoreChat()} disabled={busy}
              className="ml-auto inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-ink-600 hover:bg-canvas hover:text-ink-900">
              <History className="h-3.5 w-3.5" /> Show earlier messages ({chat!.hidden})
            </button>
          )}
          <button onClick={() => clearChat()} disabled={busy || count === 0}
            title="Clears this window only. Nothing is deleted: earlier messages can be shown again, and vendor conversations stay in Chats."
            className={cn("inline-flex items-center gap-1.5 rounded-md border border-line px-2.5 py-1 font-medium text-ink-700 hover:bg-canvas disabled:opacity-40",
              !((chat?.hidden ?? 0) > 0) && "ml-auto")}>
            <Eraser className="h-3.5 w-3.5" /> Clear chat
          </button>
        </div>
        <div className="flex-1 overflow-y-auto px-4 py-6 md:px-8">
          <div className="mx-auto max-w-4xl space-y-5">
            {chat && count === 0 && <Welcome onPick={submit} />}
            {!chat && <div className="flex justify-center py-20 text-ink-400"><Loader2 className="h-5 w-5 animate-spin" /></div>}
            {chat?.messages.map((m) => {
              const gate = m.gate_id ? chat.gates[m.gate_id] ?? null : null;
              if (m.role === "user")
                return (
                  <div key={m.id} className="flex justify-end">
                    <div className="max-w-[80%] rounded-2xl rounded-tr-sm bg-ink-900 px-4 py-2.5 text-[14px] text-white">
                      {m.author && m.author !== actor?.name && <p className="mb-0.5 text-[11px] text-white/60">{m.author}</p>}
                      {m.text && <p className="whitespace-pre-wrap">{m.text}</p>}
                      <PhotoStrip items={m.attachments} />
                    </div>
                  </div>
                );
              return (
                <div key={m.id} className="flex gap-3" data-testid="assistant-msg">
                  <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-brand-600 text-white"><Bot className="h-4 w-4" /></div>
                  <div className="min-w-0 flex-1">
                    <p className="mb-0.5 text-[11.5px] text-ink-400">
                      KayaAI · {d(m.at, true)}
                      {m.proactive && <span className="ml-1.5 rounded bg-brand-50 px-1.5 py-px text-[10.5px] font-medium text-brand-700">update</span>}
                    </p>
                    {m.text && <Md text={m.text} className="text-[14px] leading-relaxed text-ink-800" />}
                    {m.card && <ChatCard card={m.card} gate={gate} inquiryId={m.inquiry_id} />}
                  </div>
                </div>
              );
            })}
            {busy && (
              <div className="flex items-center gap-2 pl-11 text-[13px] text-ink-400"><Loader2 className="h-4 w-4 animate-spin" /> Working…</div>
            )}
            <div ref={endRef} />
          </div>
        </div>
        <div className="border-t border-line bg-canvas/90 px-4 py-3 backdrop-blur md:px-8">
          {site && (
            <div className="mx-auto mb-2 flex max-w-4xl items-center gap-2 rounded-xl border border-brand-200 bg-brand-50 px-3 py-2 text-[13px] text-brand-900">
              <MapPin className="h-4 w-4 shrink-0" />
              <p className="flex-1">You&apos;re ordering for <b>{site.name}</b> ({site.city} {site.pincode}). Tell me what to order; it will be delivered to this site.</p>
              <Link href={`/app/projects/${site.id}`} className="shrink-0 text-[12.5px] font-medium text-brand-700 hover:underline">Back to project</Link>
              <button onClick={clearSite} className="rounded p-1 hover:bg-brand-100" aria-label="Stop ordering for this site" title="Order for another site"><X className="h-3.5 w-3.5" /></button>
            </div>
          )}
          <form
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => { e.preventDefault(); photos.add(e.dataTransfer.files); }}
            className="mx-auto flex max-w-4xl flex-wrap items-end gap-2 rounded-2xl border border-line-strong bg-surface p-2 shadow-[var(--shadow-card)] focus-within:border-brand-500 focus-within:ring-2 focus-within:ring-brand-500/15"
            onSubmit={(e) => { e.preventDefault(); submit(); }}
          >
            {(photos.items.length > 0 || photos.error) && <div className="basis-full"><PendingPhotos items={photos.items} onRemove={photos.remove} error={photos.error} /></div>}
            <AttachButton onFiles={photos.add} busy={photos.uploading} disabled={busy} />
            <textarea
              ref={taRef}
              onPaste={photos.onPaste}
              value={text}
              rows={1}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(); } }}
              placeholder={site ? `You're ordering for ${site.short}. Tell me what to order, e.g. "200 office chairs by 15 Mar"` : 'Tell me what you need, e.g. "1000 switch boards 15V 3A for Pune in 6 weeks", or ask "status on 1000 switches"'}
              className="max-h-40 min-h-[40px] flex-1 resize-none bg-transparent px-2 py-2 text-[14px] outline-none placeholder:text-ink-400"
              aria-label="Message"
            />
            <button type="submit" disabled={(!text.trim() && !photos.items.length) || busy || photos.uploading} className="flex h-9 w-9 items-center justify-center rounded-xl bg-brand-600 text-white disabled:bg-ink-300" aria-label="Send">
              <ArrowUp className="h-4 w-4" />
            </button>
          </form>
          <p className="mx-auto mt-1.5 max-w-4xl text-[11px] text-ink-400">
            KayaAI asks before anything that leaves the company or commits money (sending an RFQ, placing an order). Vendors here are synthetic agents.
          </p>
        </div>
      </div>

      <aside className="hidden w-[300px] shrink-0 overflow-y-auto border-l border-line bg-canvas px-4 py-5 xl:block">
        <p className="mb-2 text-[11px] font-medium uppercase tracking-wider text-ink-400">Your inquiries</p>
        {(inquiries ?? []).length === 0 && <p className="text-[12.5px] text-ink-500">None yet. Type a requirement to start.</p>}
        <div className="space-y-1.5">
          {(inquiries ?? []).map((i) => {
            const c = i.vendor_counts;
            return (
              <Link key={i.id} href={`/app/inquiries/${i.id}`} className={cn("block rounded-lg border border-line bg-surface px-3 py-2 hover:border-brand-200", i.pending_gate && "border-amber-300")}>
                <p className="text-[13px] font-medium text-ink-900">{i.title}</p>
                <div className="mt-1 flex flex-wrap items-center gap-1">
                  <InquiryTag s={i.status} label={i.status_label} />
                </div>
                {i.rfq?.vendor_ids && (
                  <p className="mt-1 text-[11.5px] text-ink-500">
                    {[["rfq_sent", "waiting"], ["negotiating", "negotiating"], ["final", "final"], ["ordered", "ordered"]]
                      .filter(([k]) => c[k as keyof typeof c]).map(([k, l]) => `${c[k as keyof typeof c]} ${l}`).join(" · ")}
                  </p>
                )}
                <p className="mt-0.5 text-[11px] text-ink-400">{i.id} · {simAgo(i.created_at, chat?.clock.now)}</p>
              </Link>
            );
          })}
        </div>
        <Link href="/app/inquiries" className="mt-3 flex items-center gap-1 text-[12px] font-medium text-brand-700 hover:underline"><Inbox className="h-3.5 w-3.5" /> All inquiries</Link>
      </aside>
    </div>
  );
}

function Welcome({ onPick }: { onPick: (t: string) => void }) {
  return (
    <div className="py-8 text-center">
      <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-brand-600 text-white"><Sparkles className="h-6 w-6" /></div>
      <h2 className="mt-4 text-xl font-semibold tracking-tight">What do you need to buy?</h2>
      <p className="mx-auto mt-1.5 max-w-xl text-[13.5px] text-ink-500">
        Tell me the item, quantity, specs, deadline and site. I&apos;ll ask for anything missing, pick trustworthy vendors from our
        database, draft the RFQ for you to check, negotiate with each vendor&apos;s agent, and track delivery after you approve the order.
      </p>
      <div className="mx-auto mt-6 grid max-w-2xl gap-2 sm:grid-cols-2">
        {EXAMPLES.map((e) => (
          <button key={e} onClick={() => onPick(e)} className="rounded-xl border border-line bg-surface px-3.5 py-2.5 text-left text-[13px] text-ink-700 shadow-[var(--shadow-card)] hover:border-brand-200 hover:bg-brand-50/40">
            {e}
          </button>
        ))}
      </div>
    </div>
  );
}
