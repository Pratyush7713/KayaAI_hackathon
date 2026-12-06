"use client";

import * as React from "react";
import Link from "next/link";
import { Lock, Wifi, WifiOff, Cpu, ServerOff } from "lucide-react";
import { kaya } from "@/lib/kaya";
import { cn } from "@/lib/utils";

interface Health {
  ok: boolean;
  offline_mode?: boolean;
  llm_model?: string;
  llm_provider?: string;
  llm_available?: boolean;
}

export function useHealth(intervalMs = 30000) {
  const [h, setH] = React.useState<Health | null>(null);
  const [online, setOnline] = React.useState(true);
  React.useEffect(() => {
    let alive = true;
    const tick = () =>
      kaya
        .health()
        .then((d) => alive && setH({ ok: true, ...d }))
        .catch(() => alive && setH({ ok: false }));
    tick();
    const t = setInterval(tick, intervalMs);
    const on = () => setOnline(navigator.onLine);
    on();
    window.addEventListener("online", on);
    window.addEventListener("offline", on);
    return () => {
      alive = false;
      clearInterval(t);
      window.removeEventListener("online", on);
      window.removeEventListener("offline", on);
    };
  }, [intervalMs]);
  return { health: h, online };
}

export function DeploymentStatus({ compact }: { compact?: boolean }) {
  const { health, online } = useHealth();
  const llmReal = health?.ok && health.llm_provider === "ollama";
  return (
    <Link
      href="/app/settings?tab=infrastructure"
      className="hidden items-center gap-1 rounded-lg border border-line bg-surface px-1 py-1 text-[12px] font-medium shadow-[var(--shadow-card)] hover:bg-canvas md:flex"
      title="AI Infrastructure"
    >
      <Pill tone="green" icon={<Lock className="h-3 w-3" />}>{health?.offline_mode === false ? "Private" : "Private · Local"}</Pill>
      {!compact && (
        <Pill tone={online ? "neutral" : "amber"} icon={online ? <Wifi className="h-3 w-3" /> : <WifiOff className="h-3 w-3" />}>
          {online ? "Online" : "Offline"}
        </Pill>
      )}
      {health === null ? (
        <Pill tone="neutral" icon={<Cpu className="h-3 w-3" />}>Checking…</Pill>
      ) : !health.ok ? (
        <Pill tone="red" icon={<ServerOff className="h-3 w-3" />}>API offline</Pill>
      ) : (
        <Pill tone={llmReal ? "green" : "amber"} icon={<Cpu className="h-3 w-3" />}>
          {llmReal ? health.llm_model : "LLM: rule-based fallback"}
        </Pill>
      )}
    </Link>
  );
}

function Pill({ tone, icon, children }: { tone: "green" | "amber" | "red" | "neutral"; icon: React.ReactNode; children: React.ReactNode }) {
  const c = {
    green: "text-emerald-700 bg-emerald-50",
    amber: "text-amber-800 bg-amber-50",
    red: "text-red-700 bg-red-50",
    neutral: "text-ink-700 bg-canvas",
  }[tone];
  return <span className={cn("inline-flex items-center gap-1 rounded-md px-2 py-0.5", c)}>{icon}{children}</span>;
}
