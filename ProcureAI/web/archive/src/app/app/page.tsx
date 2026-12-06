"use client";

import * as React from "react";
import Link from "next/link";
import { FolderKanban, FileStack, Building2, ClipboardCheck, ArrowRight, Activity, Bell, Server, CheckCircle2, XCircle, Plus, Sparkles } from "lucide-react";
import { useRouter } from "next/navigation";
import { useWorkspace } from "@/lib/workspace";
import { useAuth } from "@/lib/auth";
import { api } from "@/lib/api/client";
import { useApi, usePipeline } from "@/lib/api/hooks";
import { STAGES } from "@/lib/demo/seed";
import { Card, CardHeader, CardBody } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { ButtonLink } from "@/components/ui/button";
import { Table, THead, TH, TR, TD } from "@/components/ui/table";
import { EmptyState, Skeleton } from "@/components/ui/misc";
import { PageHeader, DemoNote } from "@/components/app/page";
import { StageBadge, AgentStatusBadge, ConfidenceBadge } from "@/components/app/status";
import { formatCompact, formatDate, relativeTime, humanize, cn } from "@/lib/utils";
import { can, type Role } from "@/lib/roles";

const AGENT_LABEL: Record<string, string> = {
  vendor_discovery: "Vendor Discovery Agent", vendor_prequalification: "Prequalification Agent", bid_leveling: "Bid Leveling Agent",
  technical_compliance: "Compliance Agent", delivery_risk: "Delivery Risk Agent", recommendation: "Recommendation Engine",
};

function headline(step: string, r: Record<string, unknown>): string {
  const res = r as Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
  switch (step) {
    case "vendor_discovery": return `${res.vendors?.length ?? 0} vendors, ${res.product_matches?.length ?? 0} product matches (${res.search_mode})`;
    case "vendor_prequalification": return res.summary ?? "";
    case "bid_leveling": return `${res.leveled_bids?.length ?? 0} bids leveled, ${res.deviations?.length ?? 0} deviations flagged`;
    case "technical_compliance": return res.summary ?? "";
    case "delivery_risk": return res.summary ?? "";
    case "recommendation": return res.summary ?? "";
    default: return "";
  }
}

export default function Dashboard() {
  const { data } = useWorkspace();
  const { user } = useAuth();
  const vendors = useApi(() => api.vendors(), []);
  const sys = useApi(() => api.systemStatus(), []);
  const pipeline = usePipeline();

  const activeProjects = data.projects.filter((p) => p.status === "Active").length;
  const activeReqs = data.requests.filter((r) => r.stage !== "completed");
  const pending = data.approvals.filter((a) => a.status === "pending");
  const stageCount = STAGES.map((s) => ({ ...s, n: data.requests.filter((r) => r.stage === s.key).length }));
  const project = (id: string) => data.projects.find((p) => p.id === id)?.name ?? id;
  const steps = pipeline.data ? Object.entries(pipeline.data.steps) : [];

  return (
    <>
      <PageHeader
        title={`Good ${new Date().getHours() < 12 ? "morning" : "afternoon"}, ${user?.name.split(" ")[0]}`}
        description="Here's where procurement stands across your projects."
        actions={
          can(user?.role as Role, "procurement:create") && (
            <ButtonLink href="/app/procurement/new"><Plus className="h-4 w-4" /> New procurement</ButtonLink>
          )
        }
      />

      {can(user?.role as Role, "procurement:create") && <AskKivi />}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Kpi icon={FolderKanban} label="Active Projects" value={activeProjects} sub={`${data.projects.length} total`} href="/app/projects" />
        <Kpi icon={FileStack} label="Active Procurement Requests" value={activeReqs.length} sub={`${data.requests.filter((r) => r.stage === "analysis" || r.stage === "approval").length} in analysis / approval`} href="/app/projects" />
        <Kpi
          icon={Building2}
          label="Registered Vendors"
          value={vendors.loading ? null : vendors.data ? vendors.data.vendors.length : "—"}
          sub={vendors.error ? "API offline – count unavailable" : "Local vendor database"}
          href="/app/vendors"
        />
        <Kpi icon={ClipboardCheck} label="Pending Approvals" value={pending.length} sub="Require an authorized person" href="/app/recommendations" accent={pending.length > 0} />
      </div>

      {/* pipeline */}
      <Card className="mt-6">
        <CardHeader title="Procurement pipeline" description="Requests by stage across all projects" />
        <CardBody>
          <div className="grid grid-cols-3 gap-3 sm:grid-cols-5 lg:grid-cols-9">
            {stageCount.map((s, i) => (
              <div key={s.key} className="relative">
                <div className={cn("h-1.5 rounded-full", s.n ? "bg-brand-500" : "bg-ink-900/[0.08]")} />
                <p className="mt-2.5 text-[11px] font-medium uppercase tracking-wide text-ink-400">{String(i + 1).padStart(2, "0")}</p>
                <p className="text-[13px] font-medium text-ink-900">{s.label}</p>
                <p className="text-xl font-semibold tabular text-ink-950">{s.n}</p>
              </div>
            ))}
          </div>
        </CardBody>
      </Card>

      <div className="mt-6 grid gap-6 xl:grid-cols-[1.6fr_1fr]">
        {/* recent requests */}
        <Card>
          <CardHeader title="Recent procurement requests" action={<ButtonLink href="/app/projects" variant="ghost" size="sm">All projects <ArrowRight className="h-3.5 w-3.5" /></ButtonLink>} />
          <Table>
            <THead>
              <tr><TH>Request</TH><TH>Project</TH><TH>Product</TH><TH className="text-right">Qty</TH><TH className="text-right">Budget</TH><TH>Stage</TH><TH>Updated</TH></tr>
            </THead>
            <tbody>
              {[...data.requests].sort((a, b) => b.updatedAt.localeCompare(a.updatedAt)).slice(0, 6).map((r) => (
                <TR key={r.id}>
                  <TD className="font-mono text-[12px]">
                    <Link href={`/app/projects/${r.projectId}?tab=requests`} className="hover:text-brand-600">{r.id}</Link>
                    {r.agentBacked && <Badge tone="brand" className="ml-1.5 font-sans">Agents</Badge>}
                  </TD>
                  <TD className="max-w-[160px] truncate text-ink-500">{project(r.projectId)}</TD>
                  <TD className="max-w-[200px] truncate">{r.product}</TD>
                  <TD className="text-right tabular">{r.quantity.toLocaleString()} <span className="text-ink-400">{r.unit}</span></TD>
                  <TD className="text-right tabular">{formatCompact(r.budget)}</TD>
                  <TD><StageBadge s={r.stage} /></TD>
                  <TD className="whitespace-nowrap text-ink-500">{relativeTime(r.updatedAt)}</TD>
                </TR>
              ))}
            </tbody>
          </Table>
        </Card>

        {/* agent activity */}
        <Card>
          <CardHeader
            title="AI agent activity"
            icon={<Activity className="h-4 w-4" />}
            description={
              pipeline.source === "live" ? "Latest backend run" : pipeline.source === "snapshot" ? "Recorded snapshot – backend offline" : "No runs yet"
            }
            action={<ButtonLink href="/app/agents" variant="ghost" size="sm">Monitor <ArrowRight className="h-3.5 w-3.5" /></ButtonLink>}
          />
          {pipeline.loading ? (
            <div className="space-y-3 p-5">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-12" />)}</div>
          ) : steps.length === 0 ? (
            <EmptyState title="No agent runs recorded" body="Run the specialists from Bid Comparison or Agent Monitor." />
          ) : (
            <ul className="divide-y divide-line">
              {steps.map(([k, run]) => (
                <li key={k} className="px-5 py-3">
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-[13px] font-medium text-ink-900">{AGENT_LABEL[k] ?? humanize(k)}</p>
                    <AgentStatusBadge s={run.status} />
                  </div>
                  <p className="mt-0.5 line-clamp-2 text-[12.5px] text-ink-500">{headline(k, run.result as unknown as Record<string, unknown>)}</p>
                  <div className="mt-1.5 flex items-center gap-2 text-[11.5px] text-ink-400">
                    <ConfidenceBadge c={{ ...run.confidence, human_review_required: false }} />
                    <span>{run.meta.model_name}</span>
                    <span>·</span>
                    <span>{relativeTime(run.meta.started_at)}</span>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        {/* approvals */}
        <Card>
          <CardHeader title="Pending approvals" icon={<ClipboardCheck className="h-4 w-4" />} />
          {pending.length === 0 ? (
            <EmptyState title="Nothing awaiting approval" />
          ) : (
            <ul className="divide-y divide-line">
              {pending.map((a) => (
                <li key={a.id} className="px-5 py-3">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="text-[13px] font-medium text-ink-900">{a.title}</p>
                      <p className="mt-0.5 text-[12px] text-ink-500">{humanize(a.type)} · {project(a.projectId)}</p>
                      <p className="text-[12px] text-ink-400">Requested by {a.requestedBy} · {formatDate(a.requestedAt)}</p>
                    </div>
                    <ButtonLink
                      href={a.type === "technical_assessment" ? "/app/compliance" : a.type === "purchase_order" ? `/app/purchase-orders/${a.subjectId}` : "/app/recommendations"}
                      size="sm"
                      variant="outline"
                    >
                      Review
                    </ButtonLink>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>

        {/* notifications */}
        <Card>
          <CardHeader title="Recent notifications" icon={<Bell className="h-4 w-4" />} />
          <ul className="divide-y divide-line">
            {data.notifications.filter((n) => n.audience === "internal").slice(0, 5).map((n) => (
              <li key={n.id} className="px-5 py-3">
                <div className="flex items-start justify-between gap-2">
                  <Link href={n.href ?? "#"} className="text-[13px] font-medium text-ink-900 hover:text-brand-600">{n.title}</Link>
                  <span className="shrink-0 text-[11px] text-ink-400">{relativeTime(n.at)}</span>
                </div>
                <p className="mt-0.5 text-[12.5px] text-ink-500">{n.body}</p>
              </li>
            ))}
          </ul>
        </Card>

        {/* system health */}
        <Card>
          <CardHeader title="System health" icon={<Server className="h-4 w-4" />} action={<ButtonLink href="/app/settings?tab=infrastructure" size="sm" variant="ghost">Details</ButtonLink>} />
          <CardBody className="space-y-2.5 text-[13px]">
            {sys.loading ? (
              [0, 1, 2, 3, 4].map((i) => <Skeleton key={i} className="h-5" />)
            ) : sys.error ? (
              <>
                <Health ok={false} k="Agent API" v="Unreachable" />
                <p className="text-[12px] text-ink-500">Start the backend: <code className="font-mono">uvicorn procureai.backend.main:app</code></p>
              </>
            ) : sys.data ? (
              <>
                <Health ok={sys.data.llm.active_provider === "ollama"} warn k="Active model" v={sys.data.llm.active_provider === "ollama" ? sys.data.llm.active_model : `${sys.data.llm.active_model} (Ollama not reachable)`} />
                <Health ok={sys.data.llm.ollama.reachable} warn k="Local LLM runtime" v={sys.data.llm.ollama.reachable ? `Ollama · ${sys.data.llm.ollama.models.length} models` : "Ollama offline"} />
                <Health ok={sys.data.storage.ok} k="Storage" v={humanize(sys.data.storage.backend)} />
                <Health ok={sys.data.agents_service === "ok"} k="Agent service" v="Running" />
                <Health ok k="Deployment mode" v={`${humanize(sys.data.deployment_mode)}${sys.data.offline_mode ? " · offline-first" : ""}`} />
              </>
            ) : null}
          </CardBody>
        </Card>
      </div>
      <DemoNote />
    </>
  );
}

function Kpi({ icon: Icon, label, value, sub, href, accent }: { icon: typeof Sparkles; label: string; value: React.ReactNode; sub: string; href: string; accent?: boolean }) {
  return (
    <Link href={href}>
      <Card className="group p-5 transition hover:border-line-strong">
        <div className="flex items-center justify-between">
          <p className="text-[13px] font-medium text-ink-500">{label}</p>
          <Icon className={cn("h-4 w-4", accent ? "text-violet-600" : "text-ink-400")} />
        </div>
        <p className="mt-3 text-[28px] font-semibold leading-none tracking-tight tabular text-ink-950">
          {value === null ? <Skeleton className="h-7 w-12" /> : value}
        </p>
        <p className="mt-2 text-[12px] text-ink-400">{sub}</p>
      </Card>
    </Link>
  );
}

function Health({ ok, warn, k, v }: { ok: boolean; warn?: boolean; k: string; v: string }) {
  return (
    <div className="flex items-center justify-between gap-3">
      <span className="text-ink-500">{k}</span>
      <span className="flex items-center gap-1.5 text-right font-medium text-ink-900">
        {ok ? <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" /> : <XCircle className={cn("h-3.5 w-3.5", warn ? "text-amber-500" : "text-red-500")} />}
        {v}
      </span>
    </div>
  );
}

/** The quickest way in: describe the need, the AI Assistant takes it from there. */
function AskKivi() {
  const router = useRouter();
  const [q, setQ] = React.useState("");
  return (
    <form
      onSubmit={(e) => { e.preventDefault(); if (q.trim()) router.push(`/app/assistant?q=${encodeURIComponent(q.trim())}`); }}
      className="mb-6 rounded-2xl border border-brand-200 bg-gradient-to-r from-brand-50 to-surface p-4"
    >
      <p className="flex items-center gap-2 text-[13px] font-semibold text-brand-700"><Sparkles className="h-4 w-4" />Tell KiviAI what you need</p>
      <div className="mt-2 flex gap-2">
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. Need 100 4-pole MCCBs, 100A, 415V, 25kA min, deliver to Pune Data Center site within 30 days"
          className="h-11 flex-1 rounded-lg border border-line-strong bg-surface px-3 text-sm focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/20" />
        <button type="submit" disabled={!q.trim()} className="inline-flex h-11 items-center gap-2 rounded-lg bg-brand-600 px-5 text-sm font-medium text-white shadow-sm hover:bg-brand-700 disabled:opacity-50">Start <ArrowRight className="h-4 w-4" /></button>
      </div>
      <p className="mt-1.5 text-[12px] text-ink-500">It finds and checks vendors, runs the RFQ and evaluates the quotes, and asks you before confirming, sending, awarding or issuing anything.</p>
    </form>
  );
}
