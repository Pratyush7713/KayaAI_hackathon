"use client";

import * as React from "react";
import Link from "next/link";
import { useLive, useLiveQuery } from "@/lib/live";
import { kaya, d, num } from "@/lib/kaya";
import { PageHeader } from "@/components/app/page-header";
import { Card } from "@/components/ui/card";
import { Button, ButtonLink } from "@/components/ui/button";
import { EmptyState, SkeletonRows } from "@/components/ui/misc";
import { InquiryTag } from "@/components/kaya/tags";
import { Bot, Trash2 } from "lucide-react";

const ORDER = ["rfq_sent", "quoted", "negotiating", "final", "ordered", "declined", "no_response", "not_selected"] as const;
const LABEL: Record<string, string> = { rfq_sent: "no quote yet", quoted: "quoted", negotiating: "negotiating", final: "final price", ordered: "ordered", declined: "declined", no_response: "no response", not_selected: "not selected" };

export default function Inquiries() {
  const { actor, refresh } = useLive();
  const { data, loading } = useLiveQuery(() => kaya.inquiries());
  const [busy, setBusy] = React.useState(false);
  const [note, setNote] = React.useState<string | null>(null);
  const manager = !!actor && ["procurement_manager", "admin"].includes(actor.role);
  const mine = (i: { created_by: string; draft: Record<string, unknown> }) => manager || i.created_by === actor?.name;
  const incomplete = (data ?? []).filter((i) => i.deletable && mine(i));

  async function remove(ids: string[], what: string) {
    if (!actor || !ids.length) return;
    if (!window.confirm(`Delete ${what}? This only removes requests that never reached a vendor, and it can't be undone.`)) return;
    setBusy(true);
    try {
      const r = await kaya.deleteInquiries(actor, ids);
      setNote(`Deleted ${r.deleted.length} incomplete inquir${r.deleted.length === 1 ? "y" : "ies"}.` +
        (r.skipped.length ? ` Kept ${r.skipped.length}: ${r.skipped.map((s) => `${s.id} (${s.reason})`).join(", ")}.` : ""));
      refresh();
    } catch (e) {
      setNote(e instanceof Error ? e.message : "Delete failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <PageHeader title="Inquiries" description="Every requirement raised through the assistant, from first message to delivery." actions={<div className="flex gap-2">
        {incomplete.length > 0 && (
          <Button variant="outline" loading={busy} onClick={() => remove(incomplete.map((i) => i.id), `all ${incomplete.length} incomplete inquir${incomplete.length === 1 ? "y" : "ies"}`)}>
            <Trash2 className="h-4 w-4" /> Delete incomplete ({incomplete.length})
          </Button>
        )}
        <ButtonLink href="/app/assistant"><Bot className="h-4 w-4" /> New requirement</ButtonLink>
      </div>} />
      {note && <p className="mb-3 rounded-md border border-line bg-canvas px-4 py-2 text-[13px] text-ink-700">{note}</p>}
      <Card>
        {loading && !data ? <SkeletonRows /> : (data ?? []).length === 0 ? (
          <EmptyState title="No inquiries yet" body="Tell the assistant what you need to buy." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[820px] text-[13px]">
              <thead className="border-b border-line bg-canvas text-left text-[12px] text-ink-500">
                <tr>
                  <th className="px-5 py-2 font-medium">Inquiry</th>
                  <th className="px-3 py-2 font-medium">Deliver to · by</th>
                  <th className="px-3 py-2 font-medium">RFQ</th>
                  <th className="px-3 py-2 font-medium">Vendors</th>
                  <th className="px-3 py-2 font-medium">Status</th>
                  <th className="px-3 py-2" />
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {data!.map((i) => (
                  <tr key={i.id} className="hover:bg-canvas">
                    <td className="px-5 py-3">
                      <Link href={`/app/inquiries/${i.id}`} className="font-medium text-ink-900 hover:text-brand-700">{i.title}</Link>
                      <p className="text-[12px] text-ink-500">{i.id} · raised by {i.created_by} · {d(i.created_at)}</p>
                    </td>
                    <td className="px-3 py-3">{i.requirement ? <>{i.requirement.destination.city}<p className="text-[12px] text-ink-500">{d(i.requirement.required_by)}</p></> : "—"}</td>
                    <td className="px-3 py-3">{i.rfq?.sent_at ? <>{i.rfq.id}<p className="text-[12px] text-ink-500">sent to {num(i.rfq.vendor_ids?.length)}</p></> : i.rfq ? <span className="text-ink-500">draft</span> : "—"}</td>
                    <td className="px-3 py-3 text-[12px] text-ink-600">
                      {ORDER.filter((k) => i.vendor_counts[k]).map((k) => `${i.vendor_counts[k]} ${LABEL[k]}`).join(" · ") || "—"}
                    </td>
                    <td className="px-3 py-3"><InquiryTag s={i.status} label={i.status_label} /></td>
                    <td className="px-3 py-3 text-right">
                      {i.deletable && mine(i) && (
                        <button aria-label={`Delete ${i.id}`} title="Delete this incomplete inquiry (never sent to a vendor)" disabled={busy}
                          onClick={() => remove([i.id], `${i.id} (${i.title})`)} className="text-ink-400 hover:text-red-600 disabled:opacity-40">
                          <Trash2 className="h-4 w-4" />
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
