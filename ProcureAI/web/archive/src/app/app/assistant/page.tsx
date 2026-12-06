"use client";

import * as React from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Bot, Loader2, MessageSquarePlus, Send, ShieldCheck, Sparkles, Hand } from "lucide-react";
import { api, ApiError } from "@/lib/api/client";
import type { CopilotResponse, CopilotSession, CopilotSessionSummary } from "@/lib/api/types";
import { usePipeline } from "@/lib/api/hooks";
import { answer } from "@/lib/assistant";
import { useAuth } from "@/lib/auth";
import { useWorkspace } from "@/lib/workspace";
import { useApplyEffects } from "@/lib/copilot";
import { portalToQuotation } from "@/lib/quotes";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Select } from "@/components/ui/form";
import { Callout } from "@/components/ui/misc";
import { useToast } from "@/components/ui/toast";
import { PageHeader } from "@/components/app/page";
import { BiddingPanel, BotRow, CardView, GateCard, Md, Progress, UserBubble } from "@/components/app/copilot";
import { cn, relativeTime, humanize } from "@/lib/utils";

const EXAMPLES = [
  "Need 100 4-pole MCCBs, 100A, 415V, 25kA min, IEC 60947, deliver to Pune Data Center site within 30 days",
  "We need 40 units of 3P MCCB 250A 36kA at Campus Plant Room in 3 weeks, budget 14 lakh",
];
const QUESTIONS = ["Which vendor do you recommend and why?", "Which vendors fail compliance?", "Which deliveries are at risk?"];

const STAGE_LABEL: Record<string, string> = {
  intake: "Gathering details", confirm_requirement: "Confirm requirement", select_vendors: "Approve RFQ",
  awaiting_quotes: "Awaiting quotes", award: "Approve award", issue_po: "Approve PO", done: "Complete", closed: "Closed",
};

function Inner() {
  const { user } = useAuth();
  const ws = useWorkspace();
  const { data: pipeline } = usePipeline();
  const apply = useApplyEffects();
  const toast = useToast();
  const router = useRouter();
  const sp = useSearchParams();

  const [sessions, setSessions] = React.useState<CopilotSessionSummary[]>([]);
  const [s, setS] = React.useState<CopilotSession | null>(null);
  const [q, setQ] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [offline, setOffline] = React.useState(false);
  const projects = ws.data.projects.filter((p) => p.status !== "Completed");
  const [projectId, setProjectId] = React.useState(projects[0]?.id ?? "");
  const end = React.useRef<HTMLDivElement>(null);
  const actor = { name: user?.name ?? "unknown", role: user?.role ?? "unknown" };

  const refreshList = React.useCallback(() => api.copilot.sessions().then(setSessions).then(() => setOffline(false)).catch(() => setOffline(true)), []);
  React.useEffect(() => { refreshList(); }, [refreshList]);

  const cid = sp.get("c");
  React.useEffect(() => {
    if (!cid) { setS(null); return; }
    api.copilot.get(cid).then((r) => setS(r.session)).catch(() => setS(null));
  }, [cid]);

  React.useEffect(() => end.current?.scrollIntoView({ behavior: "smooth" }), [s?.messages.length, busy]);

  const handle = async (r: CopilotResponse) => {
    apply(r.effects);
    setS(r.session);
    if (r.session.id !== cid) router.replace(`/app/assistant?c=${r.session.id}`);
    refreshList();
    return r;
  };

  const fail = (e: unknown) => {
    if (e instanceof ApiError && e.kind === "network") setOffline(true);
    toast({ kind: "error", title: e instanceof ApiError && e.status === 403 ? "Not allowed" : "Couldn't complete that", body: e instanceof Error ? e.message : String(e) });
  };

  const send = async (text: string) => {
    if (!text.trim() || busy) return;
    setBusy(true);
    setQ("");
    try {
      let sess = s;
      if (!sess || sess.stage === "done" || sess.stage === "closed") {
        const p = projects.find((x) => x.id === projectId) ?? projects[0];
        sess = (await api.copilot.create({ project_id: p?.id ?? "UNASSIGNED", project_name: p?.name ?? "Unassigned", actor })).session;
      }
      const r = await handle(await api.copilot.message(sess.id, { text, actor }));
      if (!r.handled) {
        // A question, not procurement input: answer it from the agents' cited outputs.
        const a = await answer(text, pipeline);
        await handle(await api.copilot.note(r.session.id, a));
      }
    } catch (e) {
      fail(e);
      setQ(text);
    } finally {
      setBusy(false);
    }
  };

  // Prefill from the dashboard ("Tell KiviAI what you need").
  const pre = sp.get("q");
  const started = React.useRef(false);
  React.useEffect(() => {
    if (pre && !started.current && user && ws.ready) {
      started.current = true;
      send(pre);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pre, user, ws.ready]);

  const decide = async (gateId: string, decision: "approve" | "reject", data?: Record<string, unknown>) => {
    if (!s) return;
    setBusy(true);
    try {
      await handle(await api.copilot.decide(s.id, gateId, { decision, actor, data }));
    } catch (e) {
      fail(e);
      api.copilot.get(s.id).then((r) => setS(r.session)).catch(() => {});
    } finally {
      setBusy(false);
    }
  };

  const portal = s?.rfq ? ws.data.portalQuotations.filter((x) => x.rfqId === s.rfq!.id && x.status === "submitted") : [];
  const closeBidding = async (useRecorded: boolean) => {
    if (!s) return;
    setBusy(true);
    try {
      await handle(await api.copilot.closeBidding(s.id, { actor, portal_quotations: portal.map(portalToQuotation), use_recorded_samples: useRecorded }));
    } catch (e) {
      fail(e);
    } finally {
      setBusy(false);
    }
  };

  const pending = s ? Object.values(s.gates).find((g) => g.status === "pending") : undefined;
  const lastRfqMsg = s ? [...s.messages].reverse().find((m) => m.card?.type === "rfq")?.id : undefined;
  const placeholder = !s || s.stage === "intake" || s.stage === "done" || s.stage === "closed"
    ? "Describe what you need to buy, or ask a question…"
    : pending ? "Reply “yes” to approve, or tell me what to change…" : "Ask about the quotes, compliance, risk…";

  return (
    <>
      <PageHeader
        title="AI Assistant"
        description="Tell KiviAI what you need. It finds and checks vendors, runs the RFQ and evaluates the quotes, and asks you only before steps that matter."
        actions={<Button variant="outline" onClick={() => { setS(null); router.replace("/app/assistant"); }}><MessageSquarePlus className="h-4 w-4" />New request</Button>}
      />
      {offline && <Callout tone="warning" title="KiviAI API unreachable" className="mb-4">The assistant runs the agents on the backend. Start it with <code className="font-mono">uvicorn procureai.backend.main:app --port 8000</code>.</Callout>}
      <div className="grid gap-6 xl:grid-cols-[1fr_300px]">
        <Card className="flex h-[calc(100vh-220px)] min-h-[560px] flex-col">
          <div className="flex-1 space-y-6 overflow-y-auto p-5">
            {!s ? (
              <div className="mx-auto max-w-2xl py-8 text-center">
                <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-xl bg-brand-50 text-brand-600"><Bot className="h-5 w-5" /></div>
                <p className="mt-4 text-lg font-semibold text-ink-950">What do you need to buy, {user?.name.split(" ")[0]}?</p>
                <p className="mx-auto mt-1 max-w-lg text-sm text-ink-500">Describe it in your own words. I&apos;ll do the legwork and stop for your approval before confirming the requirement, sending the RFQ, awarding, and issuing the PO.</p>
                <div className="mx-auto mt-5 flex max-w-md items-center gap-2 text-left text-[13px]">
                  <span className="shrink-0 text-ink-500">Project</span>
                  <Select value={projectId} onChange={(e) => setProjectId(e.target.value)} className="h-9">
                    {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                  </Select>
                </div>
                <p className="mt-6 text-left text-[12px] font-medium uppercase tracking-wide text-ink-400">Start a request</p>
                <div className="mt-2 grid gap-2">
                  {EXAMPLES.map((x) => <button key={x} onClick={() => send(x)} className="flex items-start gap-2 rounded-xl border border-line px-3 py-2.5 text-left text-[13px] text-ink-700 transition hover:border-brand-200 hover:bg-brand-50/50"><Sparkles className="mt-0.5 h-3.5 w-3.5 shrink-0 text-brand-500" />{x}</button>)}
                </div>
                <p className="mt-5 text-left text-[12px] font-medium uppercase tracking-wide text-ink-400">Or ask about the latest analysis</p>
                <div className="mt-2 flex flex-wrap gap-2">
                  {QUESTIONS.map((x) => <button key={x} onClick={() => send(x)} className="rounded-full border border-line px-3 py-1.5 text-[12.5px] text-ink-700 hover:border-brand-200 hover:bg-brand-50/50">{x}</button>)}
                </div>
              </div>
            ) : (
              s.messages.map((m) => {
                if (m.role === "user") return <UserBubble key={m.id} m={m} />;
                const gate = m.gate_id ? s.gates[m.gate_id] : undefined;
                return (
                  <BotRow key={m.id}>
                    {m.text && <Md text={m.text} />}
                    {gate ? <GateCard g={gate} session={s} busy={busy} onDecide={(d, data) => decide(gate.id, d, data)} /> : m.card && <CardView card={m.card} />}
                    {m.id === lastRfqMsg && s.stage === "awaiting_quotes" && <BiddingPanel session={s} portalCount={portal.length} onClose={closeBidding} busy={busy} />}
                  </BotRow>
                );
              })
            )}
            {busy && <div className="flex items-center gap-2 text-sm text-ink-500"><Loader2 className="h-4 w-4 animate-spin" /> Working…</div>}
            <div ref={end} />
          </div>
          <form onSubmit={(e) => { e.preventDefault(); send(q); }} className="flex gap-2 border-t border-line p-3">
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={placeholder} disabled={busy}
              className="h-10 flex-1 rounded-lg border border-line-strong px-3 text-sm focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/20" />
            <Button type="submit" size="lg" disabled={!q.trim() || busy}><Send className="h-4 w-4" /></Button>
          </form>
        </Card>

        <div className="space-y-4">
          <Card className="p-4">
            <p className="text-[13px] font-semibold">{s ? s.title : "How it works"}</p>
            {s && <p className="mb-3 text-[12px] text-ink-500">{s.project_name} · {s.id}</p>}
            <div className={cn(!s && "mt-3")}><Progress s={s} /></div>
            <div className="mt-4 flex items-start gap-2 rounded-lg bg-canvas p-3 text-[12px] text-ink-500">
              <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-green-600" />
              <span>Steps marked <Hand className="inline h-3 w-3" /> never happen without your approval. Each one is permission-checked and written to the audit log with your name.</span>
            </div>
          </Card>
          <Card className="p-4">
            <p className="mb-2 text-[13px] font-semibold">Conversations</p>
            {sessions.length === 0 ? <p className="text-[12.5px] text-ink-500">None yet.</p> : (
              <ul className="-mx-2 max-h-80 space-y-0.5 overflow-y-auto">
                {sessions.map((x) => (
                  <li key={x.id}>
                    <button onClick={() => router.replace(`/app/assistant?c=${x.id}`)} className={cn("w-full rounded-lg px-2 py-2 text-left hover:bg-ink-900/[0.04]", x.id === s?.id && "bg-brand-50")}>
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate text-[13px] font-medium">{x.title}</span>
                        {x.pending_gate && <Hand className="h-3.5 w-3.5 shrink-0 text-brand-600" />}
                      </div>
                      <div className="mt-0.5 flex items-center gap-2 text-[11.5px] text-ink-500">
                        <Badge tone={x.pending_gate ? "brand" : x.stage === "done" ? "green" : "slate"}>{STAGE_LABEL[x.stage] ?? humanize(x.stage)}</Badge>
                        <span>{relativeTime(x.updated_at)}</span>
                      </div>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      </div>
    </>
  );
}

export default function AssistantPage() {
  return <React.Suspense><Inner /></React.Suspense>;
}
