import * as React from "react";
import Link from "next/link";
import { ChevronRight } from "lucide-react";
import { BackButton } from "./back-button";

export function PageHeader({ title, description, actions, crumbs, badge }: {
  title: React.ReactNode;
  description?: React.ReactNode;
  actions?: React.ReactNode;
  crumbs?: { label: string; href?: string }[];
  badge?: React.ReactNode;
}) {
  return (
    <div className="mb-6">
      {crumbs && crumbs.some((c) => c.href) && <BackButton fallback={[...crumbs].reverse().find((c) => c.href)!.href!} />}
      {crumbs && (
        <nav className="mb-2 flex items-center gap-1 text-[12.5px] text-ink-500">
          {crumbs.map((c, i) => (
            <React.Fragment key={i}>
              {i > 0 && <ChevronRight className="h-3 w-3" />}
              {c.href ? <Link href={c.href} className="hover:text-ink-900">{c.label}</Link> : <span className="text-ink-700">{c.label}</span>}
            </React.Fragment>
          ))}
        </nav>
      )}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-[22px] font-semibold tracking-tight text-ink-950">{title}</h1>
            {badge}
          </div>
          {description && <p className="mt-1 max-w-3xl text-sm text-ink-500">{description}</p>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
    </div>
  );
}
