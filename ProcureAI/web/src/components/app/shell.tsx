"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Bell, LogOut, Menu, X, ChevronDown, Clock3, FastForward, Pause, Play, Settings } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { NAV, ROLE_LABEL, canRunClock, type Role } from "@/lib/roles";
import { useLive } from "@/lib/live";
import { d, simAgo } from "@/lib/kaya";
import { Logo } from "./logo";
import { DeploymentStatus } from "./deployment-status";
import { cn } from "@/lib/utils";
import { Md } from "@/components/kaya/md";

export function useRequireAuth() {
  const { user, ready } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  React.useEffect(() => {
    if (ready && !user) router.replace(`/login?next=${encodeURIComponent(pathname)}`);
  }, [ready, user, router, pathname]);
  return { user, ready: ready && !!user };
}

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  const { chat } = useLive();
  const pendingGates = chat ? Object.values(chat.gates).filter((g) => g.status === "pending").length : 0;
  const active = (href: string) => (href === "/app" ? pathname === href : pathname === href || pathname.startsWith(href + "/"));
  return (
    <div className="flex h-full flex-col">
      <div className="flex h-14 items-center px-4">
        <Logo href="/app" />
      </div>
      <nav className="flex-1 space-y-0.5 overflow-y-auto px-2.5 pb-4 pt-2">
        {NAV.map((i) => (
          <Link
            key={i.key}
            href={i.href}
            onClick={onNavigate}
            className={cn(
              "flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-[13.5px] font-medium transition-colors",
              active(i.href) ? "bg-surface text-ink-950 shadow-[var(--shadow-card)] ring-1 ring-line" : "text-ink-500 hover:bg-ink-900/[0.04] hover:text-ink-900",
            )}
          >
            <i.icon className={cn("h-4 w-4", active(i.href) ? "text-brand-600" : "text-ink-400")} />
            <span className="flex-1">{i.label}</span>
            {i.key === "assistant" && pendingGates > 0 && (
              <span className="rounded-full bg-amber-100 px-1.5 text-[11px] font-semibold text-amber-800" title="Waiting for your approval">{pendingGates}</span>
            )}
          </Link>
        ))}
      </nav>
      <div className="border-t border-line p-3 text-[11px] leading-relaxed text-ink-400">
        KayaAI · internal procurement workspace.
        <br />
        Vendors are synthetic; each is represented by its own agent.
      </div>
    </div>
  );
}

function ClockControl() {
  const { clock, setClock, actor, busy } = useLive();
  const [open, setOpen] = React.useState(false);
  const ref = React.useRef<HTMLDivElement>(null);
  React.useEffect(() => {
    const h = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, []);
  if (!clock) return null;
  const allowed = canRunClock(actor?.role);
  return (
    <div className="relative" ref={ref}>
      <button
        onClick={() => setOpen((o) => !o)}
        className="flex items-center gap-2 rounded-lg border border-line bg-surface px-2.5 py-1.5 text-[12.5px] shadow-[var(--shadow-card)] hover:border-line-strong"
        title="Simulated business date"
        data-testid="sim-clock"
      >
        <Clock3 className={cn("h-3.5 w-3.5", clock.paused ? "text-amber-600" : "text-emerald-600")} />
        <span className="font-medium tabular text-ink-900">{d(clock.now, true)}</span>
        <span className="hidden text-ink-400 md:inline">{clock.paused ? "paused" : `1 day = ${fmtDay(clock.one_day_real_seconds)}`}</span>
      </button>
      {open && (
        <div className="absolute right-0 z-40 mt-1 w-[300px] rounded-xl border border-line bg-surface p-3 shadow-[var(--shadow-pop)]">
          <p className="text-sm font-semibold">Simulated business clock</p>
          <p className="mt-1 text-[12px] leading-relaxed text-ink-500">
            Vendors take days to quote and deliver, so the demo runs on a faster clock. Quotations, negotiation rounds and
            delivery check-ins happen on this clock even when nobody is in the chat.
          </p>
          {allowed ? (
            <>
              <div className="mt-3 grid grid-cols-3 gap-1.5">
                {[1, 3, 7].map((n) => (
                  <button key={n} disabled={busy} onClick={() => setClock({ advance_days: n })}
                    className="flex items-center justify-center gap-1 rounded-lg border border-line py-1.5 text-[12.5px] font-medium hover:bg-canvas disabled:opacity-50">
                    <FastForward className="h-3.5 w-3.5" /> {n === 7 ? "1 week" : `${n} day${n > 1 ? "s" : ""}`}
                  </button>
                ))}
              </div>
              <div className="mt-2 flex gap-1.5">
                <button disabled={busy} onClick={() => setClock({ paused: !clock.paused })}
                  className="flex flex-1 items-center justify-center gap-1 rounded-lg border border-line py-1.5 text-[12.5px] font-medium hover:bg-canvas">
                  {clock.paused ? <Play className="h-3.5 w-3.5" /> : <Pause className="h-3.5 w-3.5" />} {clock.paused ? "Resume" : "Pause"}
                </button>
                <Link href="/app/settings?tab=simulation" onClick={() => setOpen(false)}
                  className="flex flex-1 items-center justify-center gap-1 rounded-lg border border-line py-1.5 text-[12.5px] font-medium hover:bg-canvas">
                  <Settings className="h-3.5 w-3.5" /> Speed
                </Link>
              </div>
            </>
          ) : (
            <p className="mt-2 text-[12px] text-ink-400">Only administrators and procurement managers can fast-forward.</p>
          )}
        </div>
      )}
    </div>
  );
}

const fmtDay = (s: number | null) => (!s ? "—" : s < 90 ? `${Math.round(s)} s` : `${Math.round(s / 60)} min`);

function Notifications() {
  const { chat, actor, refresh } = useLive();
  const [open, setOpen] = React.useState(false);
  const ref = React.useRef<HTMLDivElement>(null);
  React.useEffect(() => {
    const h = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, []);
  const items = (chat?.messages ?? []).filter((m) => m.role === "assistant" && (m.proactive || m.gate_id)).slice(-12).reverse();
  const unread = (chat?.messages ?? []).filter((m) => m.role === "assistant" && m.proactive && !m.read).length;
  const markRead = async () => {
    if (!actor) return;
    const { kaya } = await import("@/lib/kaya");
    await kaya.markRead(actor.email);
    refresh();
  };
  return (
    <div className="relative" ref={ref}>
      <button onClick={() => setOpen((o) => !o)} className="relative rounded-lg p-2 text-ink-500 hover:bg-ink-900/5 hover:text-ink-900" aria-label="Notifications">
        <Bell className="h-[18px] w-[18px]" />
        {unread > 0 && (
          <span className="absolute -right-0.5 -top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-red-500 px-1 text-[10px] font-semibold text-white ring-2 ring-canvas">{unread}</span>
        )}
      </button>
      {open && (
        <div className="absolute right-0 z-40 mt-1 w-[min(400px,92vw)] rounded-xl border border-line bg-surface shadow-[var(--shadow-pop)]">
          <div className="flex items-center justify-between border-b border-line px-4 py-2.5">
            <p className="text-sm font-semibold">Updates from your assistant</p>
            <button onClick={markRead} className="text-xs text-brand-600 hover:underline">Mark all read</button>
          </div>
          <div className="max-h-[400px] overflow-y-auto">
            {items.length === 0 && <p className="px-4 py-8 text-center text-[13px] text-ink-500">Nothing yet. Quotation, negotiation and delivery updates appear here.</p>}
            {items.map((m) => (
              <Link key={m.id} href="/app/assistant" onClick={() => setOpen(false)}
                className={cn("block border-b border-line px-4 py-3 last:border-0 hover:bg-canvas", !m.read && "bg-brand-50/40")}>
                <div className="line-clamp-3 text-[12.5px] text-ink-700"><Md text={m.text} /></div>
                <p className="mt-1 text-[11px] text-ink-400">{d(m.at, true)} · {simAgo(m.at, chat?.clock.now)}</p>
              </Link>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function UserMenu() {
  const { user, logout } = useAuth();
  const router = useRouter();
  const [open, setOpen] = React.useState(false);
  const ref = React.useRef<HTMLDivElement>(null);
  React.useEffect(() => {
    const h = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, []);
  if (!user) return null;
  const initials = user.name.split(" ").map((x) => x[0]).slice(0, 2).join("");
  return (
    <div className="relative" ref={ref}>
      <button onClick={() => setOpen((o) => !o)} className="flex items-center gap-2 rounded-lg p-1 pr-2 hover:bg-ink-900/5">
        <span className="flex h-7 w-7 items-center justify-center rounded-full bg-brand-100 text-[12px] font-semibold text-brand-700">{initials}</span>
        <span className="hidden text-left lg:block">
          <span className="block text-[13px] font-medium leading-tight text-ink-900">{user.name}</span>
          <span className="block text-[11px] leading-tight text-ink-500">{user.role === "pending" ? "Pending" : ROLE_LABEL[user.role as Role]}</span>
        </span>
        <ChevronDown className="hidden h-3.5 w-3.5 text-ink-400 lg:block" />
      </button>
      {open && (
        <div className="absolute right-0 z-40 mt-1 w-60 rounded-xl border border-line bg-surface p-1 shadow-[var(--shadow-pop)]">
          <div className="px-3 py-2">
            <p className="text-sm font-medium">{user.name}</p>
            <p className="text-xs text-ink-500">{user.email}</p>
            <p className="mt-1 text-xs text-ink-500">{user.organization}</p>
          </div>
          <div className="my-1 border-t border-line" />
          <Link href="/app/settings" onClick={() => setOpen(false)} className="flex items-center gap-2 rounded-lg px-3 py-2 text-sm hover:bg-canvas">
            <Settings className="h-4 w-4 text-ink-400" /> Profile & settings
          </Link>
          <button onClick={() => { logout(); router.push("/login"); }} className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-sm text-red-600 hover:bg-red-50">
            <LogOut className="h-4 w-4" /> Sign out
          </button>
        </div>
      )}
    </div>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const [mobile, setMobile] = React.useState(false);
  const { error } = useLive();
  return (
    <div className="min-h-screen">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-[232px] border-r border-line bg-canvas lg:block">
        <Sidebar />
      </aside>
      {mobile && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-ink-950/30" onClick={() => setMobile(false)} />
          <aside className="absolute inset-y-0 left-0 w-[260px] border-r border-line bg-canvas shadow-[var(--shadow-pop)]">
            <button className="absolute right-3 top-3.5 rounded-md p-1 text-ink-500" onClick={() => setMobile(false)}><X className="h-4 w-4" /></button>
            <Sidebar onNavigate={() => setMobile(false)} />
          </aside>
        </div>
      )}
      <div className="lg:pl-[232px]">
        <header className="sticky top-0 z-20 flex h-14 items-center gap-2 border-b border-line bg-canvas/85 px-4 backdrop-blur md:px-6">
          <button className="rounded-lg p-2 text-ink-500 hover:bg-ink-900/5 lg:hidden" onClick={() => setMobile(true)} aria-label="Open menu"><Menu className="h-5 w-5" /></button>
          <div className="flex-1" />
          <ClockControl />
          <DeploymentStatus compact />
          <Notifications />
          <UserMenu />
        </header>
        {error && (
          <div className="border-b border-red-200 bg-red-50 px-6 py-2 text-[13px] text-red-700">{error}</div>
        )}
        <main className="mx-auto max-w-[1400px] px-4 py-6 md:px-8 md:py-8">{children}</main>
      </div>
    </div>
  );
}
