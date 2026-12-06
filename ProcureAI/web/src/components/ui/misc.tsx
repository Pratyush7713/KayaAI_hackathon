import * as React from "react";
import { AlertTriangle, Info, Inbox, ShieldAlert, CheckCircle2 } from "lucide-react";
import { cn } from "@/lib/utils";

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded-md bg-ink-900/[0.06]", className)} />;
}

export function SkeletonRows({ rows = 4 }: { rows?: number }) {
  return (
    <div className="space-y-3 p-5">
      {Array.from({ length: rows }).map((_, i) => (
        <Skeleton key={i} className="h-9 w-full" />
      ))}
    </div>
  );
}

export function EmptyState({
  icon,
  title,
  body,
  action,
  className,
}: {
  icon?: React.ReactNode;
  title: string;
  body?: React.ReactNode;
  action?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-col items-center justify-center px-6 py-12 text-center", className)}>
      <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-xl bg-canvas text-ink-400 ring-1 ring-line">
        {icon ?? <Inbox className="h-5 w-5" />}
      </div>
      <p className="text-sm font-medium text-ink-900">{title}</p>
      {body && <div className="mt-1 max-w-md text-[13px] text-ink-500">{body}</div>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function Callout({
  tone = "info",
  title,
  children,
  className,
  action,
}: {
  tone?: "info" | "warning" | "danger" | "success";
  title?: React.ReactNode;
  children?: React.ReactNode;
  className?: string;
  action?: React.ReactNode;
}) {
  const s = {
    info: ["bg-brand-50/60 border-brand-200 text-brand-700", <Info key="i" className="h-4 w-4" />],
    warning: ["bg-amber-50 border-amber-200 text-amber-800", <AlertTriangle key="w" className="h-4 w-4" />],
    danger: ["bg-red-50 border-red-200 text-red-700", <ShieldAlert key="d" className="h-4 w-4" />],
    success: ["bg-emerald-50 border-emerald-200 text-emerald-700", <CheckCircle2 key="s" className="h-4 w-4" />],
  }[tone] as [string, React.ReactNode];
  return (
    <div className={cn("flex items-start gap-3 rounded-xl border px-4 py-3", s[0], className)}>
      <div className="mt-0.5 shrink-0">{s[1]}</div>
      <div className="min-w-0 flex-1 text-[13px] leading-relaxed">
        {title && <p className="font-semibold">{title}</p>}
        {children && <div className="text-ink-700">{children}</div>}
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
}

export function Progress({ value, className, tone = "brand" }: { value: number; className?: string; tone?: "brand" | "green" | "amber" | "red" }) {
  const c = { brand: "bg-brand-600", green: "bg-emerald-500", amber: "bg-amber-500", red: "bg-red-500" }[tone];
  return (
    <div className={cn("h-1.5 w-full overflow-hidden rounded-full bg-ink-900/[0.07]", className)}>
      <div className={cn("h-full rounded-full transition-all", c)} style={{ width: `${Math.max(0, Math.min(100, value))}%` }} />
    </div>
  );
}

export function KV({ k, v, className }: { k: React.ReactNode; v: React.ReactNode; className?: string }) {
  return (
    <div className={cn("flex items-start justify-between gap-4 py-2 text-sm", className)}>
      <dt className="text-ink-500">{k}</dt>
      <dd className="text-right font-medium text-ink-900">{v ?? "—"}</dd>
    </div>
  );
}
