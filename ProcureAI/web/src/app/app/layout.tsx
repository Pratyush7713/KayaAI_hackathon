"use client";

import { Loader2 } from "lucide-react";
import { AppShell, useRequireAuth } from "@/components/app/shell";
import { LiveProvider } from "@/lib/live";
import { Suspense } from "react";
import { NavTracker } from "@/components/app/back-button";

export default function InternalLayout({ children }: { children: React.ReactNode }) {
  const { ready } = useRequireAuth();
  if (!ready)
    return (
      <div className="flex min-h-screen items-center justify-center text-ink-400">
        <Loader2 className="h-5 w-5 animate-spin" />
      </div>
    );
  return (
    <LiveProvider>
      <Suspense fallback={null}><NavTracker /></Suspense>
      <AppShell>{children}</AppShell>
    </LiveProvider>
  );
}
