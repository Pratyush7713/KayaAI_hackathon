"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Bot, MessagesSquare, Search, Store, UserRound, Users } from "lucide-react";
import { useLive, useLiveQuery } from "@/lib/live";
import { kaya, d, simAgo, type ChatSummary, type Thread } from "@/lib/kaya";
import { PageHeader } from "@/components/app/page-header";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/form";
import { Badge, type Tone } from "@/components/ui/badge";
import { Callout, EmptyState, SkeletonRows } from "@/components/ui/misc";
import { Conversation } from "@/components/kaya/vendor-drawer";
import { PhotoStrip } from "@/components/kaya/photos";
import { cn } from "@/lib/utils";

const KIND: Record<string, { label: string; tone: Tone }> = {
  rfq: { label: "RFQ · order", tone: "brand" },
  referral: { label: "Asked for a suggestion", tone: "violet" },
  first_contact: { label: "First contact", tone: "blue" },
  customer: { label: "Customer reference", tone: "amber" },
};

export default function ChatsPage() {
  return (
    <React.Suspense fallback={<SkeletonRows rows={8} />}>
      <Chats />
    </React.Suspense>
  );
}

function Chats() {
  const { chat } = useLive();
  const params = useSearchParams();
  const router = useRouter();
  const selected = params.get("c");
  const [q, setQ] = React.useState("");
  const [who, setWho] = React.useState<"all" | "vendor" | "customer">("all");
  const { data, loading, error } = useLiveQuery(() => kaya.chats());
  const rows = (data ?? []).filter((c) => (who === "all" || c.with_kind === who) &&
    (!q || `${c.with} ${c.title ?? ""} ${c.last_text} ${c.inquiry_id ?? ""}`.toLowerCase().includes(q.toLowerCase())));
  const open = (key: string) => router.push(`/app/chats?c=${encodeURIComponent(key)}`);

  return (
    <div>
      <PageHeader
        title="Chats"
        description="Every conversation between KayaAI (our buyer agent) and a vendor or a customer: RFQs and negotiations, orders and delivery check-ins, complaints, requests for suggestions, and reference calls. Latest first."
      />
      {error && <Callout tone="danger">{error}</Callout>}
      <div className="grid gap-4 lg:grid-cols-[380px_1fr]">
        <Card className={cn("overflow-hidden", selected && "hidden lg:block")}>
          <div className="space-y-2 border-b border-line p-3">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-ink-400" />
              <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search name, item or request" className="pl-8" aria-label="Search chats" />
            </div>
            <div className="flex gap-1.5 text-[12px]">
              {(["all", "vendor", "customer"] as const).map((k) => (
                <button key={k} onClick={() => setWho(k)}
                  className={cn("rounded-full px-2.5 py-1 font-medium", who === k ? "bg-brand-600 text-white" : "bg-canvas text-ink-600 hover:bg-ink-900/[0.05]")}>
                  {k === "all" ? "All" : k === "vendor" ? "Vendors" : "Customers"}
                </button>
              ))}
              <span className="ml-auto self-center text-ink-400">{rows.length} chat{rows.length === 1 ? "" : "s"}</span>
            </div>
          </div>
          {loading && !data ? <div className="p-4"><SkeletonRows rows={8} /></div> : rows.length === 0 ? (
            <EmptyState title="No conversations yet" body="They appear here as soon as KayaAI writes to a vendor or a customer." />
          ) : (
            <ul className="max-h-[calc(100vh-260px)] divide-y divide-line overflow-y-auto">
              {rows.map((c) => (
                <li key={c.key}>
                  <button onClick={() => open(c.key)}
                    className={cn("flex w-full gap-3 px-4 py-3 text-left hover:bg-canvas", selected === c.key && "bg-brand-50")}>
                    <Avatar c={c} />
                    <div className="min-w-0 flex-1">
                      <div className="flex items-baseline gap-2">
                        <span className="truncate text-[13.5px] font-semibold text-ink-900">{c.with}</span>
                        <span className="ml-auto shrink-0 text-[11px] text-ink-400">{simAgo(c.updated_at, chat?.clock.now)}</span>
                      </div>
                      <p className="truncate text-[12px] text-ink-500">{c.title}</p>
                      <p className={cn("mt-0.5 line-clamp-2 text-[12.5px]", c.last_from === "them" ? "text-ink-800" : "text-ink-500")}>
                        <span className="font-medium">{c.last_from === "us" ? "KayaAI: " : ""}</span>{c.last_text}
                      </p>
                      <div className="mt-1 flex flex-wrap gap-1">
                        <Badge tone={KIND[c.kind]?.tone ?? "slate"}>{KIND[c.kind]?.label ?? c.kind}</Badge>
                        {c.status && <Badge tone="slate">{c.status}</Badge>}
                      </div>
                    </div>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Card>
        <div className={cn(!selected && "hidden lg:block")}>
          {selected ? <ChatPane k={selected} onBack={() => router.push("/app/chats")} /> : (
            <Card className="flex h-full min-h-[300px] items-center justify-center p-8 text-center text-[13px] text-ink-500">
              <div><MessagesSquare className="mx-auto mb-2 h-6 w-6 text-ink-300" />Pick a conversation to read it.</div>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}

function Avatar({ c }: { c: ChatSummary }) {
  return (
    <div className={cn("mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-full",
      c.with_kind === "customer" ? "bg-amber-100 text-amber-800" : "bg-brand-100 text-brand-700")}>
      {c.with_kind === "customer" ? <Users className="h-4 w-4" /> : <Store className="h-4 w-4" />}
    </div>
  );
}

function ChatPane({ k, onBack }: { k: string; onBack: () => void }) {
  const { data: c, error } = useLiveQuery(() => kaya.chat(k), [k]);
  const isRfq = c?.kind === "rfq" && c.inquiry_id && c.vendor_id;
  const [thread, setThread] = React.useState<Thread | null>(null);
  const { data: th } = useLiveQuery(() => (isRfq ? kaya.vendorThread(c!.inquiry_id!, c!.vendor_id!) : Promise.resolve(null)), [k, isRfq]);
  React.useEffect(() => setThread(th ?? null), [th]);
  const box = React.useRef<HTMLDivElement>(null);
  const n = (thread?.messages.length ?? 0) + (c?.messages.length ?? 0);
  React.useEffect(() => {  // open at the latest message, like a messenger
    if (box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [k, n]);
  if (error) return <Callout tone="danger">{error}</Callout>;
  if (!c) return <Card className="p-4"><SkeletonRows rows={6} /></Card>;
  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-start gap-3 border-b border-line px-5 py-4">
        <button onClick={onBack} className="rounded-md border border-line px-2 py-1 text-[12px] font-medium text-ink-600 hover:bg-canvas lg:hidden">← All chats</button>
        <Avatar c={c} />
        <div className="min-w-0 flex-1">
          <p className="text-[15px] font-semibold text-ink-950">{c.with}</p>
          <p className="text-[12.5px] text-ink-500">{c.title}</p>
          <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-[12px]">
            <Badge tone={KIND[c.kind]?.tone ?? "slate"}>{KIND[c.kind]?.label ?? c.kind}</Badge>
            {c.status && <Badge tone="slate">{c.status}</Badge>}
            {c.simulated && <Badge tone="amber">Simulated agent</Badge>}
            {c.vendor_id && <Link href={`/app/vendors/${c.vendor_id}`} className="text-brand-700 hover:underline">Vendor page</Link>}
            {c.inquiry_id && <Link href={`/app/inquiries/${c.inquiry_id}`} className="text-brand-700 hover:underline">{c.inquiry_id}</Link>}
            <span className="text-ink-400">· {c.count} messages · started {d(c.started_at, true)}</span>
          </div>
        </div>
      </div>
      <div ref={box} className="max-h-[calc(100vh-300px)] overflow-y-auto px-5 py-4">
        {isRfq && thread ? <Conversation t={thread} onSent={setThread} /> : (
          <div className="space-y-3">
            <p className="text-[12px] text-ink-500">
              {c.with_kind === "customer"
                ? "KayaAI asking a customer of this supplier how the purchase went. The person and the conversation are simulated."
                : "Messages between KayaAI (our buyer agent) and this vendor's simulated agent. No real business was contacted."}
            </p>
            {c.messages.map((m, i) => {
              const mine = m.from === "buyer";
              return (
                <div key={i} className={cn("flex gap-2", mine ? "flex-row-reverse" : "flex-row")}>
                  <div className={cn("mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full", mine ? "bg-brand-100 text-brand-700" : "bg-amber-100 text-amber-800")}>
                    {mine ? (m.by_user ? <UserRound className="h-4 w-4" /> : <Bot className="h-4 w-4" />) : c.with_kind === "customer" ? <Users className="h-4 w-4" /> : <Store className="h-4 w-4" />}
                  </div>
                  <div className={cn("max-w-[85%] rounded-2xl px-3.5 py-2.5 text-[13px] leading-relaxed", mine ? "rounded-tr-sm bg-brand-600 text-white" : "rounded-tl-sm border border-line bg-canvas text-ink-800")}>
                    <p className={cn("mb-0.5 text-[11px]", mine ? "text-white/70" : "text-ink-400")}>
                      {mine ? (m.by_user ? `You (${m.name})` : "KayaAI buyer agent") : m.name || c.with} · {d(m.at, true)}
                    </p>
                    <p className="whitespace-pre-line">{m.text}</p>
                    <PhotoStrip items={m.attachments} />
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </Card>
  );
}
