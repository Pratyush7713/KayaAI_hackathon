// Thin, typed client for the ProcureAI FastAPI backend.
// All calls go to the private API (default http://localhost:8000); nothing here calls a third party.
import type {
  CopilotResponse,
  CopilotSessionSummary,
  AgentCatalogEntry,
  ApprovalRecord,
  EvidenceDocument,
  PipelineResult,
  RunLogRow,
  SystemStatus,
  UploadedDocument,
  VendorList,
  VendorRecord,
  ProcurementRequirement,
  AgentRunResult,
  VendorDiscoveryOutput,
  VendorPrequalOutput,
  VendorProfile,
  RawQuotation,
} from "./types";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
    public kind: "network" | "http",
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit & { timeoutMs?: number }): Promise<T> {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), init?.timeoutMs ?? 30000);
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, { ...init, signal: ctrl.signal });
  } catch {
    throw new ApiError(`Cannot reach the KiviAI API at ${API_URL}`, 0, "network");
  } finally {
    clearTimeout(timer);
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const j = await res.json();
      detail = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail);
    } catch {}
    throw new ApiError(detail, res.status, "http");
  }
  return res.json() as Promise<T>;
}

type Actor = { name: string; role: string };

const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "content-type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  copilot: {
    sessions: () => request<CopilotSessionSummary[]>("/copilot/sessions"),
    get: (id: string) => request<CopilotResponse>(`/copilot/sessions/${id}`),
    create: (body: { project_id: string; project_name: string; actor: Actor }) => request<CopilotResponse>("/copilot/sessions", json(body)),
    message: (id: string, body: { text: string; actor: Actor }) => request<CopilotResponse>(`/copilot/sessions/${id}/messages`, { ...json(body), timeoutMs: 120000 }),
    decide: (id: string, gateId: string, body: { decision: "approve" | "reject"; actor: Actor; data?: Record<string, unknown>; comment?: string }) =>
      request<CopilotResponse>(`/copilot/sessions/${id}/gates/${gateId}`, { ...json(body), timeoutMs: 120000 }),
    closeBidding: (id: string, body: { actor: Actor; portal_quotations: unknown[]; use_recorded_samples: boolean }) =>
      request<CopilotResponse>(`/copilot/sessions/${id}/close-bidding`, { ...json(body), timeoutMs: 120000 }),
    note: (id: string, answer: unknown) => request<CopilotResponse>(`/copilot/sessions/${id}/notes`, json({ answer })),
  },
  health: () => request<{ status: string; llm_model: string; llm_provider: string; llm_available: boolean; offline_mode: boolean }>("/health", { timeoutMs: 4000 }),
  systemStatus: () => request<SystemStatus>("/system/status", { timeoutMs: 8000 }),
  agents: () => request<{ agents: AgentCatalogEntry[]; mcp: string }>("/agents"),
  runs: () => request<RunLogRow[]>("/runs"),
  latestPipeline: () => request<PipelineResult>("/pipeline/latest"),
  runSampleScenario: () => request<PipelineResult>("/demo/run", json({ discovery_mode: "offline" })),
  demoBundle: () =>
    request<{ requirement: ProcurementRequirement; quotations: RawQuotation[]; submittals: unknown[]; historical_lead_times: Record<string, number[]> }>("/demo/bundle"),
  runPipeline: (body: { requirement: ProcurementRequirement; quotations: unknown[]; submittals?: unknown[]; historical_lead_times?: Record<string, number[]> }) =>
    request<PipelineResult>("/pipeline/run", json(body)),
  discovery: (body: { requirement: ProcurementRequirement; mode?: "offline" | "online"; unavailable_model?: string | null }) =>
    request<AgentRunResult<VendorDiscoveryOutput>>("/agents/discovery", json(body)),
  prequalification: (body: { requirement: ProcurementRequirement; vendors: VendorProfile[] }) =>
    request<AgentRunResult<VendorPrequalOutput>>("/agents/prequalification", json(body)),
  vendors: (params: Record<string, string | undefined> = {}) => {
    const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v) as [string, string][]).toString();
    return request<VendorList>(`/vendors${qs ? `?${qs}` : ""}`);
  },
  vendor: (id: string) => request<VendorRecord>(`/vendors/${encodeURIComponent(id)}`),
  documents: () =>
    request<{ uploaded: UploadedDocument[]; sample: { file_name: string; path: string; folder: string; size_bytes: number; synthetic: boolean }[] }>("/documents"),
  upload: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<UploadedDocument>("/documents/upload", { method: "POST", body: fd, timeoutMs: 180000 });
  },
  evidence: (fileName: string) => request<EvidenceDocument>(`/evidence?file_name=${encodeURIComponent(fileName)}`),
  approvals: () => request<ApprovalRecord[]>("/approvals"),
  recordApproval: (body: Omit<ApprovalRecord, "approval_id" | "recorded_at" | "agent_run_ids" | "payload"> & { agent_run_ids?: string[]; payload?: Record<string, unknown> }) =>
    request<ApprovalRecord>("/approvals", json(body)),
};
