"use client";

import Link from "next/link";
import { useVendorScope } from "@/lib/vendor-scope";
import { useWorkspace } from "@/lib/workspace";
import { Card, CardHeader } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/misc";
import { PageHeader } from "@/components/app/page";
import { cn, formatDate } from "@/lib/utils";

export default function VendorNotifications() {
  const s = useVendorScope();
  const { markRead } = useWorkspace();
  return (
    <>
      <PageHeader title="Notifications" description="RFQs, clarification requests and order updates from the buyer." />
      <Card>
        <CardHeader title={`${s.notifications.filter((n) => !n.read).length} unread`} action={<Button size="sm" variant="ghost" onClick={() => s.notifications.forEach((n) => markRead(n.id))}>Mark all read</Button>} />
        {s.notifications.length === 0 ? <EmptyState title="No notifications" /> : (
          <ul className="divide-y divide-line">
            {s.notifications.map((n) => (
              <li key={n.id} className={cn("px-5 py-3.5", !n.read && "bg-brand-50/40")}>
                <div className="flex items-start justify-between gap-3">
                  <Link href={n.href ?? "#"} onClick={() => markRead(n.id)} className="text-sm font-medium text-ink-900 hover:text-brand-600">{n.title}</Link>
                  <span className="shrink-0 text-[12px] text-ink-400">{formatDate(n.at, true)}</span>
                </div>
                <p className="mt-0.5 text-[13px] text-ink-500">{n.body}</p>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </>
  );
}
