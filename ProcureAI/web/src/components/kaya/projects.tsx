"use client";

import Link from "next/link";
import { MapPin } from "lucide-react";
import type { Project } from "@/lib/kaya";
import { d, inrShort } from "@/lib/kaya";
import { Badge, type Tone } from "@/components/ui/badge";
import { Progress } from "@/components/ui/misc";
import { cn } from "@/lib/utils";

export const STATUS_TONE: Record<Project["status"], Tone> = { Running: "green", Planned: "blue", "On hold": "amber", Completed: "slate" };

/** One project site at a glance: where it is, how far along, and what procurement has going for it. */
export function ProjectTile({ p }: { p: Project }) {
  const spent = p.budget_inr ? Math.round((100 * p.spent_inr) / p.budget_inr) : 0;
  return (
    <Link href={`/app/projects/${p.id}`} className={cn("block rounded-xl border border-line bg-surface px-4 py-3.5 shadow-[var(--shadow-card)] hover:border-line-strong",
      p.status === "Completed" && "opacity-70")}>
      <div className="flex items-start justify-between gap-2">
        <p className="text-[13.5px] font-semibold leading-snug text-ink-900">{p.name}</p>
        <Badge tone={STATUS_TONE[p.status]}>{p.status}</Badge>
      </div>
      <p className="mt-0.5 flex items-center gap-1 text-[12px] text-ink-500"><MapPin className="h-3 w-3" />{p.city} {p.pincode} · {p.type}</p>
      <div className="mt-2.5 flex items-center justify-between text-[11.5px] text-ink-500">
        <span>{p.phase}</span>
        <span className="tabular">{p.progress_pct}%</span>
      </div>
      <Progress value={p.progress_pct} className="mt-1" tone={p.status === "Completed" ? "green" : "brand"} />
      <div className="mt-2.5 grid grid-cols-3 gap-1 text-[11.5px]">
        <div><p className="text-ink-400">Open requests</p><p className="font-semibold tabular text-ink-800">{p.open_requests}</p></div>
        <div><p className="text-ink-400">Deliveries due</p><p className={cn("font-semibold tabular", p.deliveries_pending ? "text-amber-700" : "text-ink-800")}>{p.deliveries_pending}</p></div>
        <div><p className="text-ink-400">Budget used</p><p className="font-semibold tabular text-ink-800">{spent}%</p></div>
      </div>
      <p className="mt-2 text-[11px] text-ink-400">{p.status === "Planned" ? `Starts ${d(p.start)}` : `Ends ${d(p.end)}`} · {inrShort(p.budget_inr)} budget · {p.site_manager}</p>
    </Link>
  );
}
