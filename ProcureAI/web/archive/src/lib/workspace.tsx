"use client";

/**
 * Workspace store for operational records (projects, requests, RFQs, POs, deliveries…).
 *
 * Until the relational backend (see ../db/schema.sql) is wired in, these records are kept in
 * the browser (localStorage) and seeded with clearly labelled demo data. Every human decision
 * (approve / reject / clarify) is ALSO written to the backend audit log (POST /approvals)
 * when the API is reachable — the UI reports whether that write succeeded.
 */
import * as React from "react";
import { SEED, type WorkspaceData, type ProcurementRequest, type Rfq, type PortalQuotation, type PurchaseOrder, type Delivery, type ApprovalItem, type Notification, type Stage } from "./demo/seed";
import { api } from "./api/client";
import { useAuth } from "./auth";

const KEY = "kivi.workspace.v1";

type Updater = (d: WorkspaceData) => WorkspaceData;

interface WorkspaceCtx {
  data: WorkspaceData;
  ready: boolean;
  update: (fn: Updater) => void;
  reset: () => void;
  addRequest: (r: ProcurementRequest) => void;
  setStage: (requestId: string, stage: Stage) => void;
  upsertRfq: (r: Rfq) => void;
  addPortalQuotation: (q: PortalQuotation) => void;
  upsertPo: (p: PurchaseOrder) => void;
  upsertDelivery: (d: Delivery) => void;
  notify: (n: Omit<Notification, "id" | "at" | "read" | "demo">) => void;
  markRead: (id?: string) => void;
  /** Record a human decision locally and in the backend audit log. Returns whether the backend write succeeded. */
  decide: (a: {
    approvalId?: string;
    subjectType: "vendor_selection" | "rfq_distribution" | "purchase_order" | "technical_assessment" | "requirement" | "other";
    subjectId: string;
    decision: "approved" | "rejected" | "clarification_requested" | "rerun_requested" | "alternate_selected";
    comment?: string;
    agentRunIds?: string[];
    payload?: Record<string, unknown>;
  }) => Promise<{ auditLogged: boolean }>;
}

const Ctx = React.createContext<WorkspaceCtx | null>(null);

export function WorkspaceProvider({ children }: { children: React.ReactNode }) {
  const { user } = useAuth();
  const [data, setData] = React.useState<WorkspaceData>(SEED);
  const [ready, setReady] = React.useState(false);

  React.useEffect(() => {
    try {
      const raw = localStorage.getItem(KEY);
      if (raw) setData({ ...SEED, ...JSON.parse(raw) });
    } catch {}
    setReady(true);
  }, []);

  const update = React.useCallback((fn: Updater) => {
    setData((d) => {
      const next = fn(d);
      localStorage.setItem(KEY, JSON.stringify(next));
      return next;
    });
  }, []);

  const upsert = <T extends { id: string }>(list: T[], item: T) =>
    list.some((x) => x.id === item.id) ? list.map((x) => (x.id === item.id ? item : x)) : [item, ...list];

  const value: WorkspaceCtx = {
    data,
    ready,
    update,
    reset() {
      localStorage.removeItem(KEY);
      setData(SEED);
    },
    addRequest: (r) => update((d) => ({ ...d, requests: upsert(d.requests, r) })),
    setStage: (id, stage) =>
      update((d) => ({ ...d, requests: d.requests.map((r) => (r.id === id ? { ...r, stage, updatedAt: new Date().toISOString() } : r)) })),
    upsertRfq: (r) => update((d) => ({ ...d, rfqs: upsert(d.rfqs, r) })),
    addPortalQuotation: (q) =>
      update((d) => ({
        ...d,
        portalQuotations: [
          q,
          ...d.portalQuotations.map((x) =>
            x.rfqId === q.rfqId && x.vendorId === q.vendorId && x.id !== q.id ? { ...x, status: "superseded" as const } : x,
          ),
        ],
      })),
    upsertPo: (p) => update((d) => ({ ...d, purchaseOrders: upsert(d.purchaseOrders, p) })),
    upsertDelivery: (dl) => update((d) => ({ ...d, deliveries: upsert(d.deliveries, dl) })),
    notify: (n) =>
      update((d) => ({
        ...d,
        notifications: [{ ...n, id: `N-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`, at: new Date().toISOString(), read: false, demo: false }, ...d.notifications],
      })),
    markRead: (id) =>
      update((d) => ({ ...d, notifications: d.notifications.map((n) => (!id || n.id === id ? { ...n, read: true } : n)) })),
    async decide({ approvalId, subjectType, subjectId, decision, comment, agentRunIds, payload }) {
      const status: ApprovalItem["status"] =
        decision === "approved" || decision === "alternate_selected" ? "approved" : decision === "rejected" ? "rejected" : "clarification_requested";
      if (approvalId) {
        update((d) => ({
          ...d,
          approvals: d.approvals.map((a) =>
            a.id === approvalId ? { ...a, status, decidedBy: user?.name, decidedAt: new Date().toISOString(), comment } : a,
          ),
        }));
      }
      try {
        await api.recordApproval({
          subject_type: subjectType,
          subject_id: subjectId,
          decision,
          decided_by: user?.name ?? "unknown",
          role: user?.role ?? "unknown",
          comment: comment ?? null,
          agent_run_ids: agentRunIds ?? [],
          payload: payload ?? {},
        });
        return { auditLogged: true };
      } catch {
        return { auditLogged: false };
      }
    },
  };

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useWorkspace() {
  const c = React.useContext(Ctx);
  if (!c) throw new Error("useWorkspace outside WorkspaceProvider");
  return c;
}
