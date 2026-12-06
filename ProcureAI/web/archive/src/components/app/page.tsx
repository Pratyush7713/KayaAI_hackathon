"use client";

import * as React from "react";
import Link from "next/link";
import { ChevronRight, Play, Cpu, Clock, Hash, AlertTriangle, RefreshCw, ServerOff } from "lucide-react";
import { usePipeline } from "@/lib/api/hooks";
import type { AgentRunResult } from "@/lib/api/types";
import { Button } from "@/components/ui/button";
import { Callout, EmptyState, SkeletonRows } from "@/components/ui/misc";
import { Card } from "@/components/ui/card";
import { ConfidenceBadge, AgentStatusBadge } from "./status";
import { useToast } from "@/components/ui/toast";
import { formatDate, formatMs } from "@/lib/utils";
import { useAuth } from "@/lib/auth";
import { can } from "@/lib/roles";

export function PageHeader({
  title,
  description,
  actions,
  crumbs,
  badge,
}: {
  title: React.ReactNode;
  description?: React.ReactNode;
  actions?: React.ReactNode;
  crumbs?: { label: string; href?: string }[];
  badge?: React.ReactNode;
}) {
  return (
    <div className="mb-6">
      {crumbs && (
        <nav className="mb-2 flex items-center gap-1 text-[12.5px] text-ink-500">
          {crumbs.map((c, i) => (
            <React.Fragment key={i}>
              {i > 0 && <ChevronRight className="h-3 w-3" />}
              {c.href ? (
                <Link href={c.href} className="hover:text-ink-900">
                  {c.label}
                </Link>
              ) : (
                <span className="text-ink-700">{c.label}</span>
              )}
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

/** Shows which run produced the findings on screen: run id, model, duration, confidence, review flags. */
export function AgentRunStrip({ run, label }: { run: AgentRunResult<unknown>; label: string }) {
  return (
    <Card className="mb-5 flex flex-wrap items-center gap-x-5 gap-y-2 px-4 py-3 text-[12.5px] text-ink-500">
      <span className="font-medium text-ink-900">{label}</span>
      <AgentStatusBadge s={run.status} />
      <ConfidenceBadge c={run.confidence} />
      <span className="inline-flex items-center gap-1"><Hash className="h-3.5 w-3.5" />{run.run_id}</span>
      <span className="inline-flex items-center gap-1"><Cpu className="h-3.5 w-3.5" />{run.meta.model_name ?? "—"} ({run.meta.model_runtime ?? "—"})</span>
      <span className="inline-flex items-center gap-1"><Clock className="h-3.5 w-3.5" />{formatMs(run.meta.duration_ms)} · {formatDate(run.meta.started_at, true)}</span>
      {run.confidence.reasons.length > 0 && (
        <details className="w-full text-[12.5px]">
          <summary className="cursor-pointer text-ink-700">Why this confidence? ({run.confidence.reasons.length})</summary>
          <ul className="mt-1 list-disc pl-5">
            {run.confidence.reasons.map((r, i) => (
              <li key={i}>{r}</li>
            ))}
          </ul>
        </details>
      )}
    </Card>
  );
}

/** Wraps agent-output pages: loading, backend-offline snapshot, never-run empty state. */
export function PipelineGate({ children }: { children: React.ReactNode }) {
  const { loading, source, data, running, runSample, error, reload } = usePipeline();
  const toast = useToast();
  const { user } = useAuth();
  const run = async () => {
    try {
      await runSample();
      toast({ kind: "success", title: "Agents completed", body: "All specialists ran on the sample scenario." });
    } catch (e) {
      toast({ kind: "error", title: "Run failed", body: (e as Error).message });
    }
  };
  if (loading) return <Card><SkeletonRows rows={6} /></Card>;
  if (source === "none" || !data)
    return (
      <Card>
        <EmptyState
          icon={<Play className="h-5 w-5" />}
          title="No agent analysis has been run yet"
          body={
            <>
              The backend is reachable but has no stored pipeline run. Run all five specialists on the sample scenario
              (100 × 4P 100 A switches, 4 vendor quotations) to populate this page.
              {error && error.kind === "http" && <span className="mt-2 block text-ink-400">API said: {error.message}</span>}
            </>
          }
          action={
            can(user?.role as never, "agents:run") ? (
              <Button onClick={run} loading={running}>
                <Play className="h-4 w-4" /> Run agents on sample scenario
              </Button>
            ) : (
              <p className="text-[13px] text-ink-500">Ask a procurement manager to run the analysis.</p>
            )
          }
        />
      </Card>
    );
  return (
    <>
      {source === "snapshot" && (
        <Callout
          tone="warning"
          className="mb-5"
          title="Backend unreachable — showing a recorded snapshot"
          action={
            <Button size="sm" variant="outline" onClick={reload}>
              <RefreshCw className="h-3.5 w-3.5" /> Retry
            </Button>
          }
        >
          These findings are the stored JSON output of a real run of the backend agents (completed {formatDate(data.completed_at, true)}).
          Start the API (<code className="font-mono">uvicorn procureai.backend.main:app</code>) to see live results and open source documents.
        </Callout>
      )}
      {children}
    </>
  );
}

export function RunAgainButton() {
  const { runSample, running, source } = usePipeline();
  const toast = useToast();
  const { user } = useAuth();
  if (!can(user?.role as never, "agents:run")) return null;
  return (
    <Button
      variant="outline"
      onClick={async () => {
        try {
          await runSample();
          toast({ kind: "success", title: "Agents re-ran", body: "Findings refreshed from the backend." });
        } catch (e) {
          toast({ kind: "error", title: "Run failed", body: (e as Error).message });
        }
      }}
      loading={running}
      disabled={source === "snapshot"}
      title={source === "snapshot" ? "Backend unreachable" : undefined}
    >
      {source === "snapshot" ? <ServerOff className="h-4 w-4" /> : <RefreshCw className="h-4 w-4" />} Re-run agents
    </Button>
  );
}

export function DemoNote({ children }: { children?: React.ReactNode }) {
  return (
    <p className="mt-6 flex items-center gap-1.5 text-[12px] text-ink-400">
      <AlertTriangle className="h-3.5 w-3.5" />
      {children ??
        "Operational records on this page are synthetic demo data stored in your browser. Agent findings come from the backend."}
    </p>
  );
}
