"use client";

import * as React from "react";
import { useSearchParams, useRouter } from "next/navigation";
import { CheckCircle2, XCircle, AlertTriangle, Cpu, HardDrive, Database, Lock, Wifi, Server, RefreshCw, UserPlus, Plug, Terminal } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { useWorkspace } from "@/lib/workspace";
import { api } from "@/lib/api/client";
import { useApi } from "@/lib/api/hooks";
import { ROLE_LABEL, PERMISSIONS, type Role } from "@/lib/roles";
import { Card, CardHeader, CardBody } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Field, Input, Select } from "@/components/ui/form";
import { Tabs } from "@/components/ui/tabs";
import { Table, THead, TH, TR, TD } from "@/components/ui/table";
import { Callout, EmptyState, KV, Progress, SkeletonRows } from "@/components/ui/misc";
import { Dialog } from "@/components/ui/dialog";
import { PageHeader } from "@/components/app/page";
import { useToast } from "@/components/ui/toast";
import { cn, formatDate, humanize } from "@/lib/utils";

type Tab = "profile" | "organization" | "users" | "infrastructure" | "integrations" | "audit";

function Inner() {
  const { user } = useAuth();
  const sp = useSearchParams();
  const router = useRouter();
  const role = user?.role as Role;
  const tabs: { value: Tab; label: string }[] = [
    { value: "profile", label: "Profile" },
    ...(role === "admin" ? [{ value: "organization" as Tab, label: "Organization" }, { value: "users" as Tab, label: "Users & Roles" }] : []),
    { value: "infrastructure", label: "AI Infrastructure" },
    ...(role === "admin" ? [{ value: "integrations" as Tab, label: "Integrations" }] : []),
    ...(role === "admin" || role === "procurement_manager" ? [{ value: "audit" as Tab, label: "Audit log" }] : []),
  ];
  const requested = sp.get("tab") as Tab;
  const tab = tabs.some((t) => t.value === requested) ? requested : "profile";
  return (
    <>
      <PageHeader title="Settings" description="Your profile, organization, users, and the private AI infrastructure." />
      <Tabs className="mb-6" value={tab} onChange={(t) => router.replace(`/app/settings?tab=${t}`)} tabs={tabs} />
      {tab === "profile" && <Profile />}
      {tab === "organization" && <Organization />}
      {tab === "users" && <Users />}
      {tab === "infrastructure" && <Infrastructure />}
      {tab === "integrations" && <Integrations />}
      {tab === "audit" && <Audit />}
    </>
  );
}

function Profile() {
  const { user, updateProfile, changePassword } = useAuth();
  const toast = useToast();
  const [f, setF] = React.useState({ name: user?.name ?? "", title: user?.title ?? "", phone: user?.phone ?? "", organization: user?.organization ?? "" });
  const [pw, setPw] = React.useState({ current: "", next: "" });
  if (!user) return null;
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <Card>
        <CardHeader title="Personal information" />
        <CardBody className="space-y-4">
          <Field label="Full name"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
          <Field label="Job title"><Input value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
          <Field label="Phone"><Input value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} /></Field>
          <Field label="Email" hint="Managed by your administrator"><Input value={user.email} disabled /></Field>
          <Button onClick={() => { updateProfile(f); toast({ kind: "success", title: "Profile updated" }); }}>Save changes</Button>
        </CardBody>
      </Card>
      <div className="space-y-6">
        <Card>
          <CardHeader title="Role & permissions" />
          <CardBody>
            <Badge tone="brand">{user.role === "pending" ? "Pending" : ROLE_LABEL[user.role]}</Badge>
            <div className="mt-3 flex flex-wrap gap-1.5">{user.role !== "pending" && PERMISSIONS[user.role].map((p) => <Badge key={p}>{p}</Badge>)}{user.role !== "pending" && PERMISSIONS[user.role].length === 0 && <span className="text-sm text-ink-500">Read-only access</span>}</div>
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Change password" />
          <CardBody className="space-y-4">
            <Field label="Current password"><Input type="password" value={pw.current} onChange={(e) => setPw({ ...pw, current: e.target.value })} /></Field>
            <Field label="New password" hint="At least 8 characters"><Input type="password" value={pw.next} onChange={(e) => setPw({ ...pw, next: e.target.value })} /></Field>
            <Button variant="outline" onClick={async () => { try { await changePassword(pw.current, pw.next); setPw({ current: "", next: "" }); toast({ kind: "success", title: "Password changed" }); } catch (e) { toast({ kind: "error", title: (e as Error).message }); } }}>Update password</Button>
          </CardBody>
        </Card>
      </div>
    </div>
  );
}

function Organization() {
  const toast = useToast();
  const { reset } = useWorkspace();
  const [o, setO] = React.useState({ name: "Demo Infra Developers", currency: "INR", threshold: "0.65", tz: "Asia/Kolkata" });
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <Card>
        <CardHeader title="Organization settings" description="Stored in this browser for the prototype." />
        <CardBody className="space-y-4">
          <Field label="Organization name"><Input value={o.name} onChange={(e) => setO({ ...o, name: e.target.value })} /></Field>
          <Field label="Default currency"><Select value={o.currency} onChange={(e) => setO({ ...o, currency: e.target.value })}><option>INR</option><option>USD</option><option>EUR</option></Select></Field>
          <Field label="Time zone"><Input value={o.tz} onChange={(e) => setO({ ...o, tz: e.target.value })} /></Field>
          <Field label="Human-review confidence threshold" hint="Agents escalate below this score. Backend value: HUMAN_REVIEW_THRESHOLD in .env"><Input value={o.threshold} disabled /></Field>
          <Button onClick={() => toast({ kind: "success", title: "Organization settings saved" })}>Save</Button>
        </CardBody>
      </Card>
      <Card>
        <CardHeader title="Demo workspace data" />
        <CardBody className="space-y-3 text-sm text-ink-500">
          <p>Projects, requests, RFQs, POs and deliveries are synthetic demo records stored in your browser. Resetting restores the original seed data. Agent runs and the audit log on the server are not affected.</p>
          <Button variant="danger" onClick={() => { reset(); toast({ kind: "info", title: "Demo workspace reset" }); }}>Reset demo workspace</Button>
        </CardBody>
      </Card>
    </div>
  );
}

function Users() {
  const { users, adminUpdateUser, adminCreateUser, user: me } = useAuth();
  const toast = useToast();
  const [open, setOpen] = React.useState(false);
  const [nu, setNu] = React.useState({ name: "", email: "", role: "technical_reviewer" as Role, organization: "Demo Infra Developers" });
  const pending = users.filter((u) => u.status === "pending_approval");
  return (
    <div className="space-y-6">
      {pending.length > 0 && <Callout tone="warning" title={`${pending.length} account(s) awaiting role assignment`}>Internal sign-ups receive no access until you assign a role.</Callout>}
      <Card>
        <CardHeader title="Users" description={`${users.length} accounts`} action={<Button size="sm" onClick={() => setOpen(true)}><UserPlus className="h-4 w-4" /> Add user</Button>} />
        <Table>
          <THead><tr><TH>Name</TH><TH>Email</TH><TH>Organization</TH><TH>Role</TH><TH>Status</TH><TH>Created</TH></tr></THead>
          <tbody>
            {users.map((u) => (
              <TR key={u.id}>
                <TD className="font-medium">{u.name}{u.id === me?.id && <Badge className="ml-1.5">You</Badge>}</TD>
                <TD className="text-ink-500">{u.email}</TD>
                <TD className="text-ink-500">{u.organization}</TD>
                <TD>
                  {u.role === "vendor" ? <Badge tone="blue">Vendor{u.vendor_id ? ` · ${u.vendor_id}` : " · unlinked"}</Badge> : (
                    <Select className="h-8 w-52" value={u.role} disabled={u.id === me?.id} onChange={(e) => { adminUpdateUser(u.id, { role: e.target.value as Role }); toast({ kind: "success", title: `${u.name} is now ${ROLE_LABEL[e.target.value as Role]}` }); }}>
                      {u.role === "pending" && <option value="pending">— Assign role —</option>}
                      {(["admin", "procurement_manager", "project_manager", "technical_reviewer"] as Role[]).map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
                    </Select>
                  )}
                </TD>
                <TD>
                  <Badge tone={u.status === "active" ? "green" : u.status === "pending_approval" ? "amber" : "slate"} dot>{humanize(u.status)}</Badge>
                  {u.id !== me?.id && u.status !== "pending_approval" && <button className="ml-2 text-[12px] text-ink-500 hover:text-ink-900" onClick={() => adminUpdateUser(u.id, { status: u.status === "active" ? "disabled" : "active" })}>{u.status === "active" ? "Disable" : "Enable"}</button>}
                </TD>
                <TD className="text-ink-500">{formatDate(u.created_at)}</TD>
              </TR>
            ))}
          </tbody>
        </Table>
      </Card>
      <Card>
        <CardHeader title="Role permissions" description="Navigation access and approval rights are separate. Admins configure the system but do not approve awards or POs." />
        <Table>
          <THead><tr><TH>Permission</TH>{(Object.keys(ROLE_LABEL) as Role[]).map((r) => <TH key={r} className="text-center">{ROLE_LABEL[r]}</TH>)}</tr></THead>
          <tbody>
            {Array.from(new Set(Object.values(PERMISSIONS).flat())).map((p) => (
              <TR key={p}><TD className="font-mono text-[12.5px]">{p}</TD>{(Object.keys(ROLE_LABEL) as Role[]).map((r) => <TD key={r} className="text-center">{PERMISSIONS[r].includes(p) ? <CheckCircle2 className="mx-auto h-4 w-4 text-emerald-600" /> : <span className="text-ink-300">—</span>}</TD>)}</TR>
            ))}
          </tbody>
        </Table>
      </Card>
      <Dialog open={open} onClose={() => setOpen(false)} title="Add user" description={`Password defaults to the demo password; the user should change it on first sign-in.`} footer={<><Button variant="outline" onClick={() => setOpen(false)}>Cancel</Button><Button disabled={!nu.name || !nu.email} onClick={() => { adminCreateUser(nu); setOpen(false); toast({ kind: "success", title: "User created" }); }}>Create</Button></>}>
        <div className="space-y-4">
          <Field label="Name"><Input value={nu.name} onChange={(e) => setNu({ ...nu, name: e.target.value })} /></Field>
          <Field label="Email"><Input type="email" value={nu.email} onChange={(e) => setNu({ ...nu, email: e.target.value })} /></Field>
          <Field label="Role"><Select value={nu.role} onChange={(e) => setNu({ ...nu, role: e.target.value as Role })}>{(["admin", "procurement_manager", "project_manager", "technical_reviewer"] as Role[]).map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}</Select></Field>
        </div>
      </Dialog>
    </div>
  );
}

function Status({ ok, warn, children }: { ok: boolean; warn?: boolean; children: React.ReactNode }) {
  return <span className={cn("inline-flex items-center gap-1.5 font-medium", ok ? "text-emerald-700" : warn ? "text-amber-700" : "text-red-600")}>{ok ? <CheckCircle2 className="h-4 w-4" /> : warn ? <AlertTriangle className="h-4 w-4" /> : <XCircle className="h-4 w-4" />}{children}</span>;
}

function Infrastructure() {
  const { data: s, loading, error, reload } = useApi(() => api.systemStatus(), []);
  if (loading) return <Card><SkeletonRows rows={6} /></Card>;
  if (error || !s) return <Callout tone="danger" title="Agent API unreachable" action={<Button size="sm" variant="outline" onClick={reload}><RefreshCw className="h-3.5 w-3.5" />Retry</Button>}>Start the backend with <code className="font-mono">uvicorn procureai.backend.main:app --port 8000</code> or <code className="font-mono">docker compose up</code>.</Callout>;
  const ollamaUp = s.llm.ollama.reachable;
  const offlineReady = !s.cloud_llm_enabled && s.storage.ok;
  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Tile icon={Lock} label="Deployment mode" value={humanize(s.deployment_mode)} ok sub={s.network_egress} />
        <Tile icon={Wifi} label="Offline readiness" value={offlineReady ? "Ready" : "Not ready"} ok={offlineReady} sub={s.cloud_llm_enabled ? "Cloud LLM is enabled" : "No cloud dependency"} />
        <Tile icon={Cpu} label="Active model" value={s.llm.active_model} ok={s.llm.active_provider === "ollama"} warn sub={s.llm.active_provider === "ollama" ? "Served by Ollama" : "Rule-based fallback (Ollama not reachable)"} />
        <Tile icon={Server} label="Agent service" value={s.agents_service === "ok" ? "Healthy" : s.agents_service} ok={s.agents_service === "ok"} sub={`Checked ${formatDate(s.checked_at, true)}`} />
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title="Local LLM runtime" icon={<Cpu className="h-4 w-4" />} action={<Button size="sm" variant="ghost" onClick={reload}><RefreshCw className="h-3.5 w-3.5" /></Button>} />
          <CardBody className="divide-y divide-line py-2">
            <KV k="Runtime" v={s.llm.runtime} />
            <KV k="Endpoint" v={<code className="font-mono text-[12.5px]">{s.llm.base_url}</code>} />
            <KV k="Runtime reachable" v={<Status ok={ollamaUp} warn>{ollamaUp ? "Yes" : `No${s.llm.ollama.detail ? ` (${s.llm.ollama.detail})` : ""}`}</Status>} />
            <KV k="Configured model" v={s.llm.configured_model} />
            <KV k="Model pulled" v={<Status ok={s.llm.configured_model_pulled} warn>{s.llm.configured_model_pulled ? "Available" : "Not pulled"}</Status>} />
            <KV k="Installed models" v={s.llm.ollama.models.join(", ") || "—"} />
            <KV k="Embedding model" v={s.embedding_model} />
            <KV k="Cloud LLM" v={<Status ok={!s.cloud_llm_enabled}>{s.cloud_llm_enabled ? "Enabled (benchmark)" : "Disabled"}</Status>} />
          </CardBody>
          {!ollamaUp && (
            <div className="border-t border-line p-4 text-[12.5px] text-ink-500">
              <p className="mb-2 flex items-center gap-1.5 font-medium text-ink-900"><Terminal className="h-3.5 w-3.5" />Enable the local model</p>
              <pre className="rounded-lg bg-ink-950 p-3 font-mono text-[11.5px] text-white/80">{`ollama serve\nollama pull ${s.llm.configured_model}`}</pre>
              <p className="mt-2">Until then, agents run on their deterministic rule-based path. Commercial maths, compliance rules and risk rules still apply.</p>
            </div>
          )}
        </Card>
        <Card>
          <CardHeader title="Hardware & storage" icon={<HardDrive className="h-4 w-4" />} />
          <CardBody className="space-y-4 text-sm">
            <div>
              <p className="mb-1 text-ink-500">GPU</p>
              {!s.gpu ? <p className="font-medium">No NVIDIA driver detected – CPU inference</p> : !s.gpu.available ? <p className="font-medium text-amber-700">GPU present but unavailable: {s.gpu.detail}</p> : (
                <>
                  <p className="font-medium">{s.gpu.name} · {s.gpu.utilization_pct}% utilisation</p>
                  <Progress className="mt-2" value={((s.gpu.memory_used_mb ?? 0) / (s.gpu.memory_total_mb ?? 1)) * 100} />
                  <p className="mt-1 text-[12px] text-ink-500">VRAM {s.gpu.memory_used_mb} / {s.gpu.memory_total_mb} MB</p>
                </>
              )}
            </div>
            <div>
              <p className="mb-1 text-ink-500">System memory</p>
              {s.memory ? (
                <>
                  <Progress value={((s.memory.total_mb - s.memory.available_mb) / s.memory.total_mb) * 100} tone="amber" />
                  <p className="mt-1 text-[12px] text-ink-500">{((s.memory.total_mb - s.memory.available_mb) / 1024).toFixed(1)} / {(s.memory.total_mb / 1024).toFixed(1)} GB used</p>
                </>
              ) : <p className="text-ink-400">Unavailable on this OS</p>}
            </div>
            <div className="divide-y divide-line">
              <KV k={<span className="flex items-center gap-1.5"><Database className="h-3.5 w-3.5" />Storage</span>} v={<Status ok={s.storage.ok}>{humanize(s.storage.backend)} · {s.storage.ok ? "OK" : "Error"}</Status>} />
              <KV k="Database URL scheme" v={<span title="Relational DB integration is planned; see db/schema.sql">{s.database_url_configured} <span className="text-[12px] font-normal text-ink-400">(configured, not yet used)</span></span>} />
              <KV k="Hardware notes" v={<span className="text-[12.5px]">{s.hardware_notes}</span>} />
            </div>
          </CardBody>
        </Card>
      </div>
      <Callout tone="info" title="Privacy guarantees">
        All agents, documents, prompts and outputs stay on this server. No endpoint calls an external service. Live web discovery is the only feature that would need internet access, and it is not connected in this deployment.
      </Callout>
    </div>
  );
}

function Tile({ icon: Icon, label, value, sub, ok, warn }: { icon: typeof Cpu; label: string; value: string; sub: string; ok: boolean; warn?: boolean }) {
  return (
    <Card className="p-5">
      <div className="flex items-center justify-between"><p className="text-[13px] text-ink-500">{label}</p><Icon className="h-4 w-4 text-ink-400" /></div>
      <p className="mt-2 text-lg font-semibold"><Status ok={ok} warn={warn}>{value}</Status></p>
      <p className="mt-1 text-[12px] text-ink-400">{sub}</p>
    </Card>
  );
}

function Integrations() {
  const health = useApi(() => api.health(), []);
  const rows: [string, string, "connected" | "available" | "not_connected", string][] = [
    ["KiviAI Agent API", "FastAPI · REST", health.data ? "connected" : "not_connected", health.data ? "Healthy" : "Unreachable"],
    ["MCP server", "Model Context Protocol (stdio)", "available", "Run: python -m procureai.mcp_servers.server"],
    ["Ollama", "Local LLM runtime", health.data?.llm_provider === "ollama" ? "connected" : "not_connected", health.data?.llm_provider === "ollama" ? health.data.llm_model : "Not reachable – rule-based fallback"],
    ["Email (RFQ distribution)", "SMTP", "not_connected", "Not implemented – RFQs are delivered via the supplier portal"],
    ["Live web discovery", "Allow-listed public sources", "not_connected", "Not implemented in private mode"],
    ["ERP / accounting", "SAP, Oracle, Tally", "not_connected", "Not implemented"],
    ["Identity provider", "OIDC / SAML", "not_connected", "Prototype uses mock browser auth"],
  ];
  return (
    <Card>
      <CardHeader title="Integrations" description="Shown exactly as they are. Nothing listed as connected is simulated." />
      <Table>
        <THead><tr><TH>Integration</TH><TH>Type</TH><TH>Status</TH><TH>Details</TH></tr></THead>
        <tbody>{rows.map(([n, t, s, d]) => <TR key={n}><TD className="font-medium"><span className="flex items-center gap-2"><Plug className="h-4 w-4 text-ink-400" />{n}</span></TD><TD className="text-ink-500">{t}</TD><TD><Badge tone={s === "connected" ? "green" : s === "available" ? "blue" : "slate"} dot>{humanize(s)}</Badge></TD><TD className="text-[12.5px] text-ink-500">{d}</TD></TR>)}</tbody>
      </Table>
    </Card>
  );
}

function Audit() {
  const { data, loading, error, reload } = useApi(() => api.approvals(), []);
  return (
    <Card>
      <CardHeader title="Decision audit log" description="Every human approval, rejection and clarification, as stored by the backend (storage/approvals.jsonl)." action={<Button size="sm" variant="ghost" onClick={reload}><RefreshCw className="h-3.5 w-3.5" /></Button>} />
      {loading ? <SkeletonRows /> : error ? <Callout tone="warning" className="m-5">API unreachable – the audit log is stored server-side.</Callout> : !data?.length ? <EmptyState title="No decisions recorded yet" /> : (
        <Table>
          <THead><tr><TH>When</TH><TH>Subject</TH><TH>Decision</TH><TH>By</TH><TH>Comment</TH><TH>Agent runs</TH></tr></THead>
          <tbody>{data.map((a) => (
            <TR key={a.approval_id}>
              <TD className="whitespace-nowrap text-ink-500">{formatDate(a.recorded_at, true)}</TD>
              <TD><span className="font-medium">{humanize(a.subject_type)}</span><p className="font-mono text-[11.5px] text-ink-400">{a.subject_id}</p></TD>
              <TD><Badge tone={a.decision === "approved" || a.decision === "alternate_selected" ? "green" : a.decision === "rejected" ? "red" : "amber"}>{humanize(a.decision)}</Badge></TD>
              <TD>{a.decided_by}<p className="text-[11.5px] text-ink-400">{humanize(a.role)}</p></TD>
              <TD className="max-w-[260px] text-[12.5px]">{a.comment || "—"}</TD>
              <TD className="font-mono text-[11px] text-ink-500">{a.agent_run_ids.length ? `${a.agent_run_ids.length} run(s)` : "—"}</TD>
            </TR>
          ))}</tbody>
        </Table>
      )}
    </Card>
  );
}

export default function SettingsPage() {
  return <React.Suspense><Inner /></React.Suspense>;
}
