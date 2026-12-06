"use client";

import * as React from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { ArrowLeft } from "lucide-react";

const KEY = "kaya.nav.v1";

function stack(): string[] {
  try {
    return JSON.parse(sessionStorage.getItem(KEY) || "[]");
  } catch {
    return [];
  }
}

/** Remembers the pages visited inside the app (this tab only), so Back can return to the page the user came from.
 * The browser's referrer can't do this: in a single-page app it only reflects the first page load. */
export function NavTracker() {
  const path = usePathname();
  const search = useSearchParams();
  React.useEffect(() => {
    const url = path + (search.toString() ? `?${search}` : "");
    const s = stack();
    if (s[s.length - 1] !== url) sessionStorage.setItem(KEY, JSON.stringify([...s, url].slice(-50)));
  }, [path, search]);
  return null;
}

/** Back to the previous page in the app (a project, the assistant...), or to the parent list when the page was opened directly. */
export function BackButton({ fallback, label = "Back" }: { fallback: string; label?: string }) {
  const router = useRouter();
  const go = () => {
    const s = stack();
    const target = s.length >= 2 ? s[s.length - 2] : fallback;
    sessionStorage.setItem(KEY, JSON.stringify(s.slice(0, Math.max(0, s.length - 2))));  // the tracker adds the target again
    router.push(target);
  };
  return (
    <button onClick={go} className="mb-3 inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface px-2.5 py-1 text-[12.5px] font-medium text-ink-700 shadow-[var(--shadow-card)] hover:border-line-strong hover:text-ink-950">
      <ArrowLeft className="h-3.5 w-3.5" /> {label}
    </button>
  );
}
