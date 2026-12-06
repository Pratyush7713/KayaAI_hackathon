"use client";

import * as React from "react";
import { Activity, Clock, Cpu, Plug, Terminal, ChevronDown, ChevronRight, RefreshCw, Play } from "lucide-react";
import { api } from "@/lib/api/client";
import { useApi, usePipeline } from "@/lib/api/hooks";
import type { AgentRunResult, AgentCatalogEntry } from "@/lib/api/types";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Callout, SkeletonRows } from "@/components/ui/misc";
import { PageHeader, RunAgainButton } from "@/components/app/page";
import { AgentStatusBadge, ConfidenceBadge } from "@/components/app/status";
import { cn, formatDate, relativeTime, formatMs } from "@/lib/utils";

// Fallback catalogue used only when the API is unreachable (mirrors GET /agents).
const OFFLINE_CATALOG: AgentCatalogEntry[] = [
  { key: "bid_leveling", name: "Bid Leveling Agent", class: "BidLevelingAgent", endpoint: "/agents/bid-leveling", mcp_tool: "level_vendor_bids", input_schema: "BidLevelingInput", output_schema: "BidLevelingOutput", description: "Compares quotations on a common commercial scope." },
  { key: "technical_compliance", name: "Specification Compliance Agent", class: "SpecComplianceAgent", endpoint: "/agents/compliance", mcp_tool: "check_technical_compliance", input_schema: "SpecComplianceInput", output_schema: "SpecComplianceOutput", description: "Checks vendor datasheets against the spec parameter by parameter." },
  { key: "vendor_discovery", name: "Vendor & Product Discovery Agent", class: "VendorDiscoveryAgent", endpoint: "/agents/discovery", mcp_tool: "discover_vendors_and_products", input_schema: "VendorDiscoveryInput", output_schema: "VendorDiscoveryOutput", description: "Finds vendors and equivalent products." },
  { key: "vendor_prequalification", name: "Vendor Prequalification Agent", class: "VendorPrequalificationAgent", endpoint: "/agents/prequalification", mcp_tool: "evaluate_vendor_qualification", input_schema: "VendorPrequalInput", output_schema: "VendorPrequalOutput", description: "Builds evidence-backed scorecards." },
  { key: "delivery_risk", name: "Schedule & Delivery Risk Agent", class: "DeliveryRiskAgent", endpoint: "/agents/delivery-risk", mcp_tool: "assess_delivery_risk", input_schema: "DeliveryRiskInput", output_schema: "DeliveryRiskOutput", description: "Ranks delivery risk with lead-time ranges." },
  { key: "recommendation", name: "Recommendation Engine", class: "RecommendationEngine", endpoint: "/agents/recommend", mcp_tool: "recommend_award", input_schema: "RecommendationInput", output_schema: "RecommendationOutput", description: "Combines specialist outputs into a ranking." },
];

export default function AgentMonitorPage() {
  const catalog = useApi(() => api.agents(), []);
  const runs = useApi(() => api.runs(), []);
  const pipeline = usePipeline();
  const [openKey, setOpenKey] = React.useState<string | null>(null);
  const agents = catalog.data?.agents ?? OFFLINE_CATALOG;
  const offline = !!catalog.error;

  React.useEffect(() => { runs.reload(); }, [pipeline.data]); // eslint-disable-line react-hooks/exhaustive-deps

  const runsFor = (a: AgentCatalogEntry): AgentRunResult<unknown>[] => {
    const fromLog = (runs.data ?? []).filter((r) => r.agent === a.key || r.agent === a.class || r.meta.agent === a.class);
    if (fromLog.length) return fromLog;
    const step = pipeline.data?.steps[a.key as keyof NonNullable<typeof pipeline.data>["steps"]];
    return step ? [step] : [];
  };

  return (
    <>
      <PageHeader
        title="Agent Monitor"
        description="Live status of the specialist agents. Each one can be called on its own over MCP or REST."
        actions={<><Button variant="outline" onClick={() => { catalog.reload(); runs.reload(); }}><RefreshCw className="h-4 w-4" /> Refresh</Button><RunAgainButton /></>}
      />
      {offline && <Callout tone="warning" className="mb-5" title="Agent API unreachable">Showing the static catalogue and the recorded snapshot run. Start the backend for live status.</Callout>}
      <Card className="mb-6 p-4">
        <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-[13px]">
          <span className="flex items-center gap-2 font-medium"><Plug className="h-4 w-4 text-brand-600" /> MCP server</span>
          <code className="rounded bg-canvas px-2 py-0.5 font-mono text-[12px]">{catalog.data?.mcp ?? "python -m procureai.mcp_servers.server"}</code>
          <span className="text-ink-500">{agents.length} tools + <code className="font-mono">run_demo_electrical_switches_pipeline</code>, <code className="font-mono">get_agent_catalog</code></span>
        </div>
      </Card>
      {catalog.loading ? <Card><SkeletonRows rows={6} /></Card> : (
        <div className="space-y-3">
          {agents.map((a) => {
            const rs = runsFor(a);
            const last = rs[0];
            const open = openKey === a.key;
            return (
              <Card key={a.key}>
                <button onClick={() => setOpenKey(open ? null : a.key)} className="grid w-full gap-4 p-5 text-left md:grid-cols-[minmax(0,1.4fr)_repeat(4,minmax(0,1fr))_20px] md:items-center">
                  <div className="min-w-0">
                    <p className="flex items-center gap-2 font-semibold text-ink-950"><Activity className="h-4 w-4 text-brand-600" />{a.name}</p>
                    <p className="mt-0.5 line-clamp-2 text-[12.5px] text-ink-500">{a.description}</p>
                  </div>
                  <div><p className="text-[11px] uppercase tracking-wide text-ink-400">Status</p>{last ? <AgentStatusBadge s={last.status} /> : <Badge tone="slate">Idle – no runs</Badge>}</div>
                  <div><p className="text-[11px] uppercase tracking-wide text-ink-400">Model</p><p className="flex items-center gap-1 text-[13px]"><Cpu className="h-3.5 w-3.5 text-ink-400" />{last?.meta.model_name ?? "—"}</p></div>
                  <div><p className="text-[11px] uppercase tracking-wide text-ink-400">Last execution</p><p className="flex items-center gap-1 text-[13px]"><Clock className="h-3.5 w-3.5 text-ink-400" />{last ? `${relativeTime(last.meta.started_at)} · ${formatMs(last.meta.duration_ms)}` : "—"}</p></div>
                  <div><p className="text-[11px] uppercase tracking-wide text-ink-400">Confidence</p>{last ? <ConfidenceBadge c={{ ...last.confidence, human_review_required: false }} /> : "—"}</div>
                  {open ? <ChevronDown className="h-4 w-4 text-ink-400" /> : <ChevronRight className="h-4 w-4 text-ink-400" />}
                </button>
                {open && (
                  <div className="grid gap-5 border-t border-line p-5 lg:grid-cols-2">
                    <div className="space-y-4 text-[13px]">
                      <div className="grid grid-cols-2 gap-3">
                        <div><p className="text-ink-500">REST endpoint</p><code className="font-mono">POST {a.endpoint}</code></div>
                        <div><p className="text-ink-500">MCP tool</p><code className="font-mono">{a.mcp_tool}</code></div>
                        <div><p className="text-ink-500">Input schema</p><code className="font-mono">{a.input_schema}</code></div>
                        <div><p className="text-ink-500">Output schema</p><code className="font-mono">{a.output_schema} in AgentRunResult</code></div>
                        <div><p className="text-ink-500">Runtime</p><span>{last?.meta.model_runtime ?? "—"} · {last?.meta.offline ? "offline" : "online"}</span></div>
                        <div><p className="text-ink-500">Current task</p><span>{last ? (last.status === "needs_human_review" ? "Waiting for human review" : "Idle (last run complete)") : "Idle"}</span></div>
                      </div>
                      <div>
                        <p className="mb-1.5 flex items-center gap-1.5 font-medium"><Terminal className="h-3.5 w-3.5" />Recent logs (tool calls)</p>
                        <div className="max-h-56 overflow-auto rounded-lg bg-ink-950 p-3 font-mono text-[11.5px] leading-relaxed text-white/80">
                          {last?.meta.tool_calls.length ? last.meta.tool_calls.map((t, i) => <div key={i}>{JSON.stringify(t)}</div>) : <div className="text-white/40">No tool calls recorded.</div>}
                          {last?.human_review.map((h, i) => <div key={"h" + i} className="text-amber-300">HUMAN_REVIEW [{h.severity}] {h.reason}</div>)}
                          {last?.errors.map((e, i) => <div key={"e" + i} className="text-red-300">ERROR {e}</div>)}
                        </div>
                      </div>
                      <div>
                        <p className="mb-1.5 font-medium">Run history</p>
                        <ul className="space-y-1">
                          {rs.slice(0, 6).map((r) => (
                            <li key={r.run_id} className="flex items-center justify-between gap-2 text-[12.5px]">
                              <span className="font-mono text-ink-500">{r.run_id}</span><span className="text-ink-400">{formatDate(r.meta.started_at, true)}</span><AgentStatusBadge s={r.status} />
                            </li>
                          ))}
                          {rs.length === 0 && <li className="text-ink-400">No runs yet.</li>}
                        </ul>
                      </div>
                    </div>
                    <div>
                      <p className="mb-1.5 text-[13px] font-medium">Latest output (structured JSON)</p>
                      <pre className={cn("max-h-[420px] overflow-auto rounded-lg border border-line bg-canvas p-3 font-mono text-[11.5px] leading-relaxed", !last && "text-ink-400")}>
                        {last ? JSON.stringify({ status: last.status, confidence: last.confidence, missing_information: last.missing_information, result: last.result }, null, 2) : "No output yet."}
                      </pre>
                    </div>
                  </div>
                )}
              </Card>
            );
          })}
        </div>
      )}
      {!pipeline.data && !pipeline.loading && <Callout tone="info" className="mt-6" title="No runs yet"><span className="inline-flex items-center gap-1"><Play className="h-3.5 w-3.5" />Use “Re-run agents” to execute all specialists on the sample scenario.</span></Callout>}
    </>
  );
}
