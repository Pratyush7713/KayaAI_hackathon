"use client";

import * as React from "react";
import Link from "next/link";
import { Bot, Store } from "lucide-react";
import { useLive, useLiveQuery } from "@/lib/live";
import { kaya, d, simAgo } from "@/lib/kaya";
import { PageHeader } from "@/components/app/page-header";
import { Card } from "@/components/ui/card";
import { EmptyState, SkeletonRows } from "@/components/ui/misc";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

export default function Activity() {
  const { chat } = useLive();
  const { data, loading } = useLiveQuery(() => kaya.activity(300));
  return (
    <div>
      <PageHeader title="Agent activity" description="Every message between KayaAI's buyer agent and the vendor agents: RFQs, quotations, counter-offers, capacity questions, purchase orders and delivery check-ins." />
      <Card>
        {loading && !data ? <SkeletonRows rows={8} /> : (data ?? []).length === 0 ? <EmptyState title="No agent conversations yet" /> : (
          <div className="divide-y divide-line">
            {data!.map((a) => (
              <div key={a.id + a.vendor_id} className="flex gap-3 px-5 py-3">
                <div className={cn("mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full", a.from === "buyer" ? "bg-brand-100 text-brand-700" : "bg-amber-100 text-amber-800")}>
                  {a.from === "buyer" ? <Bot className="h-4 w-4" /> : <Store className="h-4 w-4" />}
                </div>
                <div className="min-w-0 flex-1">
                  <p className="flex flex-wrap items-center gap-1.5 text-[12px] text-ink-500">
                    <span className="font-medium text-ink-800">{a.from === "buyer" ? `KayaAI → ${a.vendor_name}` : `${a.vendor_name} → KayaAI`}</span>
                    <Badge tone="slate">{a.kind.replace(/_/g, " ")}</Badge>
                    <Link href={`/app/inquiries/${a.inquiry_id}`} className="hover:text-brand-700">{a.inquiry_id} · {a.inquiry_title}</Link>
                    <span>· {d(a.at, true)} ({simAgo(a.at, chat?.clock.now)})</span>
                  </p>
                  <p className="mt-0.5 text-[13px] text-ink-800">{a.text}</p>
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
