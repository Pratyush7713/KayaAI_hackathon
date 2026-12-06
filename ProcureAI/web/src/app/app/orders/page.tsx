"use client";

import * as React from "react";
import Link from "next/link";
import { ChevronDown, ChevronRight } from "lucide-react";
import { useLiveQuery } from "@/lib/live";
import { kaya, d, num, inr, inrShort, type Order } from "@/lib/kaya";
import { PageHeader } from "@/components/app/page-header";
import { Card } from "@/components/ui/card";
import { EmptyState, SkeletonRows } from "@/components/ui/misc";
import { Segmented } from "@/components/ui/tabs";
import { OrderTag } from "@/components/kaya/tags";
import { isLate } from "@/components/kaya/cards";
import { cn } from "@/lib/utils";

const STAGES = ["placed", "confirmed", "in_production", "in_transit", "delivered"];

export default function Orders() {
  const { data, loading } = useLiveQuery(() => kaya.orders());
  const [f, setF] = React.useState<"open" | "late" | "delivered" | "all">("open");
  const [open, setOpen] = React.useState<string | null>(null);
  const rows = (data ?? []).filter((o) => f === "all" || (f === "open" ? o.stage !== "delivered" : f === "late" ? isLate(o) : o.stage === "delivered"));
  return (
    <div>
      <PageHeader
        title="Orders & deliveries"
        description="Purchase orders placed by the assistant after approval. It checks with each vendor's agent every couple of days and right after the committed date, without anyone asking."
        actions={<Segmented value={f} onChange={setF} options={[{ value: "open", label: "Open" }, { value: "late", label: "Late" }, { value: "delivered", label: "Delivered" }, { value: "all", label: "All" }]} />}
      />
      <Card>
        {loading && !data ? <SkeletonRows /> : rows.length === 0 ? <EmptyState title="No orders here" /> : (
          <div className="divide-y divide-line">
            {rows.map((o) => (
              <div key={o.id}>
                <button onClick={() => setOpen(open === o.id ? null : o.id)} className="grid w-full grid-cols-[20px_1.6fr_1fr_1fr_1fr_auto] items-center gap-3 px-5 py-3 text-left text-[13px] hover:bg-canvas max-md:grid-cols-[20px_1fr_auto]">
                  {open === o.id ? <ChevronDown className="h-4 w-4 text-ink-400" /> : <ChevronRight className="h-4 w-4 text-ink-400" />}
                  <div>
                    <p className="font-medium">{o.id} · {o.vendor_name}</p>
                    <p className="text-[12px] text-ink-500">{num(o.quantity)} × {o.product}</p>
                  </div>
                  <div className="max-md:hidden"><p className="tabular">{inrShort(o.total)}</p><p className="text-[12px] text-ink-500">{inr(o.unit_price, true)}/unit</p></div>
                  <div className="max-md:hidden"><p className="text-[12px] text-ink-500">Committed</p><p className="tabular">{d(o.promised)}</p></div>
                  <div className="max-md:hidden"><p className="text-[12px] text-ink-500">{o.delivered_at ? "Delivered" : "ETA"}</p><p className={cn("tabular", isLate(o) && "font-medium text-red-700")}>{d(o.delivered_at ?? o.eta)}</p></div>
                  <OrderTag s={o.stage} late={isLate(o)} />
                </button>
                {open === o.id && <Tracking o={o} />}
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}

function Tracking({ o }: { o: Order }) {
  const idx = STAGES.indexOf(o.stage);
  return (
    <div className="border-t border-line bg-canvas/60 px-5 py-4 pl-12">
      <div className="mb-4 flex flex-wrap items-center gap-1 text-[12px]">
        {STAGES.map((s, i) => (
          <React.Fragment key={s}>
            {i > 0 && <span className={cn("h-px w-6", i <= idx ? "bg-brand-500" : "bg-line-strong")} />}
            <span className={cn("rounded-full px-2.5 py-0.5", i <= idx ? "bg-brand-600 text-white" : "bg-surface text-ink-500 ring-1 ring-line")}>{s.replace("_", " ")}</span>
          </React.Fragment>
        ))}
      </div>
      <div className="grid gap-4 text-[13px] md:grid-cols-[1fr_1.4fr]">
        <dl className="space-y-1">
          <p><span className="text-ink-500">Deliver to:</span> {o.deliver_to}</p>
          <p><span className="text-ink-500">Required on site:</span> {d(o.required_by)}</p>
          <p><span className="text-ink-500">Placed:</span> {d(o.placed_at, true)} by {o.placed_by}</p>
          <p><span className="text-ink-500">Amount:</span> {inr(o.subtotal)} + GST {inr(o.gst)} + freight {inr(o.freight)} = <b>{inr(o.total)}</b></p>
          <p><span className="text-ink-500">Payment:</span> {o.payment_terms}</p>
          {o.damaged > 0 && <p className="text-red-700">{o.damaged} units damaged in transit (replacement requested)</p>}
          <p className="pt-1"><Link href={`/app/inquiries/${o.inquiry_id}`} className="text-brand-700 hover:underline">Open inquiry {o.inquiry_id}</Link></p>
        </dl>
        <div>
          <p className="mb-1.5 text-[12px] font-medium uppercase tracking-wide text-ink-500">Check-ins with the vendor&apos;s agent</p>
          <ol className="space-y-2">
            {[...o.checkins].reverse().map((c, i) => (
              <li key={i} className="rounded-lg border border-line bg-surface px-3 py-2">
                <p className="text-[11.5px] text-ink-500">{d(c.at, true)} · {c.stage.replace("_", " ")}{c.eta && ` · ETA ${d(c.eta)}`}</p>
                <p className="text-[12.5px] text-ink-800">{c.text}</p>
              </li>
            ))}
            {o.checkins.length === 0 && <p className="text-[12.5px] text-ink-500">Waiting for the vendor to acknowledge the PO.</p>}
          </ol>
        </div>
      </div>
    </div>
  );
}
