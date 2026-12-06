"use client";

import * as React from "react";
import Link from "next/link";
import { Bot, Inbox, Lock, Truck, AlertTriangle, MessagesSquare, Wallet, ArrowRight, Store } from "lucide-react";
import { useLive, useLiveQuery } from "@/lib/live";
import { kaya, inrShort, d, num, simAgo } from "@/lib/kaya";
import { PageHeader } from "@/components/app/page-header";
import { Card, CardHeader } from "@/components/ui/card";
import { ButtonLink } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/misc";
import { InquiryTag, OrderTag } from "@/components/kaya/tags";
import { isLate } from "@/components/kaya/cards";
import { ProjectTile } from "@/components/kaya/projects";
import { cn } from "@/lib/utils";

export default function Overview() {
  const { actor, chat } = useLive();
  const inq = useLiveQuery(() => kaya.inquiries());
  const orders = useLiveQuery(() => kaya.orders());
  const act = useLiveQuery(() => kaya.activity(8));
  const projs = useLiveQuery(() => kaya.projects());
  const sites = (projs.data ?? []).filter((p) => p.status !== "Completed");
  const all = inq.data ?? [];
  const ords = orders.data ?? [];
  const pending = all.filter((i) => i.pending_gate);
  const late = ords.filter(isLate);
  const negotiating = all.reduce((s, i) => s + (i.vendor_counts.negotiating ?? 0) + (i.vendor_counts.quoted ?? 0), 0);
  const waiting = all.reduce((s, i) => s + (i.vendor_counts.rfq_sent ?? 0), 0);
  const open = ords.filter((o) => o.stage !== "delivered");
  const spend = ords.reduce((s, o) => s + o.total, 0);

  return (
    <div>
      <PageHeader
        title={`Good to see you, ${actor?.name.split(" ")[0] ?? ""}`}
        description={`Business date ${d(chat?.clock.now)}. Here's what your procurement assistant is working on.`}
        actions={<ButtonLink href="/app/assistant"><Bot className="h-4 w-4" /> Open assistant</ButtonLink>}
      />
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <Kpi icon={<Lock />} label="Waiting for approval" value={pending.length} tone={pending.length ? "amber" : undefined} href="/app/assistant" />
        <Kpi icon={<Inbox />} label="Quotations awaited" value={waiting} href="/app/inquiries" />
        <Kpi icon={<MessagesSquare />} label="Vendors in negotiation" value={negotiating} href="/app/inquiries" />
        <Kpi icon={<Truck />} label="Orders on the way" value={open.length} sub={late.length ? `${late.length} running late` : undefined} tone={late.length ? "red" : undefined} href="/app/orders" />
        <Kpi icon={<Wallet />} label="Committed spend" value={inrShort(spend)} href="/app/orders" />
      </div>

      <div className="mt-6">
        <div className="mb-2 flex items-baseline justify-between">
          <h2 className="text-[15px] font-semibold text-ink-900">Our projects <span className="font-normal text-ink-500">· {sites.filter((p) => p.status === "Running").length} running, {sites.filter((p) => p.status === "Planned").length} planned</span></h2>
          <Link href="/app/projects" className="text-[12.5px] font-medium text-brand-700 hover:underline">All projects</Link>
        </div>
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {sites.map((p) => <ProjectTile key={p.id} p={p} />)}
        </div>
      </div>

      <div className="mt-6 grid gap-4 lg:grid-cols-[1.4fr_1fr]">
        <Card>
          <CardHeader title="Needs your attention" />
          <div className="divide-y divide-line">
            {pending.length === 0 && late.length === 0 && <EmptyState title="Nothing waiting on you" body="Approvals and late deliveries show up here." />}
            {pending.map((i) => (
              <Link key={i.id} href="/app/assistant" className="flex items-center gap-3 px-5 py-3 hover:bg-canvas">
                <Lock className="h-4 w-4 text-amber-600" />
                <div className="min-w-0 flex-1">
                  <p className="text-[13.5px] font-medium">{i.pending_gate!.title}: {i.title}</p>
                  <p className="text-[12px] text-ink-500">{i.id} · {i.pending_gate!.why}</p>
                </div>
                <ArrowRight className="h-4 w-4 text-ink-400" />
              </Link>
            ))}
            {late.map((o) => (
              <Link key={o.id} href="/app/orders" className="flex items-center gap-3 px-5 py-3 hover:bg-canvas">
                <AlertTriangle className="h-4 w-4 text-red-600" />
                <div className="min-w-0 flex-1">
                  <p className="text-[13.5px] font-medium">{o.id} from {o.vendor_name} is running late</p>
                  <p className="text-[12px] text-ink-500">Committed {d(o.promised)}, now expected {d(o.eta)} · required {d(o.required_by)}</p>
                </div>
                <OrderTag s={o.stage} />
              </Link>
            ))}
          </div>
        </Card>

        <Card>
          <CardHeader title="Latest agent-to-agent messages" action={<Link href="/app/activity" className="text-[12.5px] font-medium text-brand-700 hover:underline">All activity</Link>} />
          <div className="divide-y divide-line">
            {(act.data ?? []).length === 0 && <EmptyState title="No vendor conversations yet" />}
            {(act.data ?? []).map((a) => (
              <div key={a.id} className="flex gap-2.5 px-5 py-2.5">
                <div className={cn("mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full", a.from === "buyer" ? "bg-brand-100 text-brand-700" : "bg-amber-100 text-amber-800")}>
                  {a.from === "buyer" ? <Bot className="h-3.5 w-3.5" /> : <Store className="h-3.5 w-3.5" />}
                </div>
                <div className="min-w-0">
                  <p className="text-[12px] text-ink-500">{a.from === "buyer" ? `KayaAI → ${a.vendor_name}` : `${a.vendor_name} → KayaAI`} · {simAgo(a.at, chat?.clock.now)}</p>
                  <p className="line-clamp-2 text-[12.5px] text-ink-800">{a.text}</p>
                </div>
              </div>
            ))}
          </div>
        </Card>
      </div>

      <Card className="mt-4">
        <CardHeader title="Inquiries" action={<Link href="/app/inquiries" className="text-[12.5px] font-medium text-brand-700 hover:underline">View all</Link>} />
        {all.length === 0 ? (
          <EmptyState title="No inquiries yet" body='Open the assistant and type something like "I want to order 1000 switch board of 15V and 3A".' action={<ButtonLink href="/app/assistant" size="sm">Start</ButtonLink>} />
        ) : (
          <div className="divide-y divide-line">
            {all.slice(0, 6).map((i) => (
              <Link key={i.id} href={`/app/inquiries/${i.id}`} className="flex flex-wrap items-center gap-3 px-5 py-3 hover:bg-canvas">
                <div className="min-w-0 flex-1">
                  <p className="text-[13.5px] font-medium">{i.title}</p>
                  <p className="text-[12px] text-ink-500">{i.id} · {i.requirement ? `${i.requirement.destination.project_name ?? i.requirement.destination.city} by ${d(i.requirement.required_by)}` : "details pending"} · {i.created_by}</p>
                </div>
                {i.rfq?.vendor_ids && <span className="text-[12px] text-ink-500">{num(i.rfq.vendor_ids.length)} vendors</span>}
                <InquiryTag s={i.status} label={i.status_label} />
              </Link>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}

function Kpi({ icon, label, value, sub, tone, href }: { icon: React.ReactElement<{ className?: string }>; label: string; value: React.ReactNode; sub?: string; tone?: "amber" | "red"; href: string }) {
  return (
    <Link href={href} className={cn("rounded-xl border bg-surface px-4 py-3.5 shadow-[var(--shadow-card)] hover:border-line-strong", tone === "amber" ? "border-amber-300" : tone === "red" ? "border-red-300" : "border-line")}>
      <div className="flex items-center gap-2 text-[12.5px] text-ink-500">
        {React.cloneElement(icon, { className: cn("h-4 w-4", tone === "amber" ? "text-amber-600" : tone === "red" ? "text-red-600" : "text-ink-400") })}
        {label}
      </div>
      <p className="mt-1.5 text-2xl font-semibold tabular tracking-tight">{value}</p>
      {sub && <p className="text-[12px] font-medium text-red-700">{sub}</p>}
    </Link>
  );
}
