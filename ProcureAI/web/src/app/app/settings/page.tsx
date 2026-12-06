"use client";

import * as React from "react";
import { useSearchParams } from "next/navigation";
import { useAuth } from "@/lib/auth";
import { useLive } from "@/lib/live";
import { kaya, d, type SearchProvider } from "@/lib/kaya";
import { ROLE_LABEL, ROLE_NOTE, canRunClock, type Role } from "@/lib/roles";
import { useHealth } from "@/components/app/deployment-status";
import { PageHeader } from "@/components/app/page-header";
import { Card, CardHeader, CardBody } from "@/components/ui/card";
import { Tabs } from "@/components/ui/tabs";
import { Button } from "@/components/ui/button";
import { Field, Input, Select } from "@/components/ui/form";
import { Badge } from "@/components/ui/badge";
import { Callout, KV } from "@/components/ui/misc";
import { useToast } from "@/components/ui/toast";

type Tab = "profile" | "users" | "simulation" | "infrastructure";

function SettingsInner() {
  const params = useSearchParams();
  const { user } = useAuth();
  const [tab, setTab] = React.useState<Tab>((params.get("tab") as Tab) || "profile");
  const tabs: { value: Tab; label: string }[] = [
    { value: "profile", label: "Profile" },
    ...(user?.role === "admin" ? [{ value: "users" as Tab, label: "Users & roles" }] : []),
    { value: "simulation", label: "Simulation" },
    { value: "infrastructure", label: "AI infrastructure" },
  ];
  return (
    <div>
      <PageHeader title="Settings" />
      <Tabs className="mb-5" tabs={tabs} value={tab} onChange={setTab} />
      {tab === "profile" && <Profile />}
      {tab === "users" && <Users />}
      {tab === "simulation" && <Simulation />}
      {tab === "infrastructure" && <Infra />}
    </div>
  );
}

export default function Settings() {
  return (
    <React.Suspense>
      <SettingsInner />
    </React.Suspense>
  );
}

function Profile() {
  const { user, updateProfile } = useAuth();
  const toast = useToast();
  const [f, setF] = React.useState({ name: user?.name ?? "", title: user?.title ?? "", phone: user?.phone ?? "" });
  if (!user) return null;
  return (
    <Card className="max-w-xl">
      <CardHeader title="Your profile" description={`${user.email} · ${user.role === "pending" ? "Pending" : ROLE_LABEL[user.role as Role]}`} />
      <CardBody className="space-y-3">
        <Field label="Name"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
        <Field label="Job title"><Input value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
        <Field label="Phone"><Input value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} /></Field>
        {user.role !== "pending" && <p className="text-[12.5px] text-ink-500">{ROLE_NOTE[user.role as Role]}</p>}
        <Button onClick={() => { updateProfile(f); toast({ kind: "success", title: "Profile saved" }); }}>Save</Button>
      </CardBody>
    </Card>
  );
}

function Users() {
  const { users, adminUpdateUser } = useAuth();
  return (
    <Card>
      <CardHeader title="Users & roles" description="Only our own staff have accounts. New sign-ups wait here until you assign a role." />
      <div className="divide-y divide-line">
        {users.map((u) => (
          <div key={u.id} className="flex flex-wrap items-center gap-3 px-5 py-3">
            <div className="min-w-0 flex-1">
              <p className="text-[13.5px] font-medium">{u.name} {u.status === "pending_approval" && <Badge tone="amber">awaiting role</Badge>}</p>
              <p className="text-[12px] text-ink-500">{u.email} · {u.organization}</p>
            </div>
            <Select className="w-56" value={u.role === "pending" ? "" : u.role} onChange={(e) => adminUpdateUser(u.id, { role: e.target.value as Role })} aria-label={`Role for ${u.name}`}>
              <option value="" disabled>Assign role…</option>
              {(Object.keys(ROLE_LABEL) as Role[]).map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
            </Select>
            <Select className="w-36" value={u.status} onChange={(e) => adminUpdateUser(u.id, { status: e.target.value as "active" | "disabled" })} aria-label={`Status for ${u.name}`}>
              <option value="active">Active</option>
              <option value="disabled">Disabled</option>
              {u.status === "pending_approval" && <option value="pending_approval">Pending</option>}
            </Select>
          </div>
        ))}
      </div>
    </Card>
  );
}

function Simulation() {
  const { clock, setClock, actor, busy, refresh } = useLive();
  const toast = useToast();
  const allowed = canRunClock(actor?.role);
  const [secs, setSecs] = React.useState(String(clock?.one_day_real_seconds ?? 120));
  const [resetting, setResetting] = React.useState(false);
  return (
    <div className="grid max-w-4xl gap-4 md:grid-cols-2">
      <Card>
        <CardHeader title="Business clock" description="Quotations, negotiation replies and deliveries happen on this clock." />
        <CardBody className="space-y-3">
          <KV k="Simulated date" v={d(clock?.now, true)} />
          <KV k="Speed" v={clock?.paused ? "Paused" : `1 business day = ${clock?.one_day_real_seconds} real seconds`} />
          {allowed ? (
            <>
              <Field label="Real seconds per simulated day" hint="120 = one day every two minutes (default). Lower is faster.">
                <div className="flex gap-2">
                  <Input type="number" min={5} value={secs} onChange={(e) => setSecs(e.target.value)} />
                  <Button variant="outline" disabled={busy} onClick={() => setClock({ one_day_real_seconds: Math.max(5, Number(secs) || 120) })}>Apply</Button>
                </div>
              </Field>
              <div className="flex flex-wrap gap-2">
                {[1, 3, 7, 14].map((n) => <Button key={n} size="sm" variant="outline" disabled={busy} onClick={() => setClock({ advance_days: n })}>+{n} day{n > 1 && "s"}</Button>)}
                <Button size="sm" variant="outline" disabled={busy} onClick={() => setClock({ paused: !clock?.paused })}>{clock?.paused ? "Resume" : "Pause"}</Button>
              </div>
            </>
          ) : <p className="text-[13px] text-ink-500">Only administrators and procurement managers can change the clock.</p>}
        </CardBody>
      </Card>
      <Card>
        <CardHeader title="Demo data" />
        <CardBody className="space-y-3 text-[13px] text-ink-600">
          <p>The vendor database (78 synthetic vendors, products, stock, prices, reviews, past orders) is generated by <code className="font-mono text-[12px]">scripts/build_vendor_db.py</code> into <code className="font-mono text-[12px]">data/market/vendors.json</code>.</p>
          <p>Resetting clears all inquiries, negotiations, orders and chat history. The vendor database and the clock stay as they are.</p>
          {allowed && (
            <Button variant="danger" size="sm" loading={resetting} onClick={async () => {
              if (!confirm("Clear all inquiries, orders and chats?")) return;
              setResetting(true);
              try { await kaya.reset(actor!); await refresh(); toast({ kind: "success", title: "Demo data cleared" }); } finally { setResetting(false); }
            }}>Reset demo data</Button>
          )}
        </CardBody>
      </Card>
    </div>
  );
}

function Infra() {
  const { health } = useHealth(15000);
  const { actor } = useLive();
  const [ai, setAi] = React.useState<Awaited<ReturnType<typeof kaya.ai>> | null>(null);
  const [switching, setSwitching] = React.useState(false);
  React.useEffect(() => { kaya.ai().then(setAi).catch(() => {}); }, []);
  const toggleAi = async () => {
    if (!actor || !ai) return;
    setSwitching(true);
    try {
      await kaya.setAi(actor, !ai.enabled);
      setAi(await kaya.ai());
    } finally {
      setSwitching(false);
    }
  };
  return (
    <div className="grid max-w-4xl gap-4 md:grid-cols-2">
      <Card>
        <CardHeader title="Backend" />
        <CardBody>
          {!health ? <p className="text-sm text-ink-500">Checking…</p> : !health.ok ? <Callout tone="danger">The KayaAI API is not reachable.</Callout> : (
            <dl>
              <KV k="API" v="Running (FastAPI)" />
              <KV k="Language model" v={health.llm_provider === "ollama" ? `${health.llm_model} via Ollama (local)` : "Rule-based parser (no LLM running)"} />
              <KV k="Offline mode" v={health.offline_mode ? "Yes" : "No"} />
            </dl>
          )}
        </CardBody>
      </Card>
      <Card>
        <CardHeader title="Conversational AI" description="Local model via Ollama. Nothing is sent outside this machine." />
        <CardBody>
          {!ai ? <p className="text-sm text-ink-500">Checking…</p> : (
            <dl>
              <KV k="Status" v={ai.available ? <Badge tone="green">Running</Badge> : <Badge tone="amber">{ai.enabled ? "Not running" : "Switched off"}: rules & templates only</Badge>} />
              <KV k="Chat & understanding" v={ai.chat_model} />
              <KV k="Vendor-message rewriting" v={`${ai.polish_model} · ${ai.polish_queue} queued`} />
            </dl>
          )}
          {ai && canRunClock(actor?.role) && (
            <div className="mt-3 flex items-center justify-between gap-3 rounded-lg border border-line px-3 py-2">
              <p className="text-[13px] text-ink-700">{ai.enabled ? "AI model on. Switch it off to run on KayaAI's own rule-based engine." : "AI model off: KayaAI runs on its own rule-based engine."}</p>
              <Button size="sm" variant={ai.enabled ? "ghost" : "primary"} disabled={switching} onClick={toggleAi}>{switching ? "…" : ai.enabled ? "Switch AI off" : "Switch AI on"}</Button>
            </div>
          )}
          {ai && ai.learned_items.length > 0 && (
            <div className="mt-3">
              <p className="text-[12px] font-medium uppercase tracking-wide text-ink-500">Items learned beyond the catalogue</p>
              <ul className="mt-1 space-y-1 text-[13px]">
                {ai.learned_items.map((i) => <li key={i.key}><b>{i.label}</b> · HSN {i.hsn} · GST {i.gst_pct}% · ~₹{i.reference_price}/{i.unit} <span className="text-ink-400">(AI estimate)</span></li>)}
              </ul>
            </div>
          )}
        </CardBody>
      </Card>
      <SearchKeys />
      <Card>
        <CardHeader title="How the agents work" />
        <CardBody className="space-y-2 text-[13px] text-ink-600">
          <p><b>Buyer agent (KayaAI)</b> understands requirements, screens vendors on spec, stock, transport and trust, drafts RFQs, negotiates and tracks deliveries. It only sees what vendors publish.</p>
          <p><b>Vendor agents</b>: one per vendor, each with private data (lowest price, negotiation style, real reliability). They quote, counter, commit dates and report delivery progress, sometimes late, as real suppliers do.</p>
          <p><b>Conversation</b>: a local open-weight model answers greetings and questions, and understands items outside the catalogue (it works out name, HSN, GST and a typical price, and labels them as estimates). Prices, quantities and dates always come from vendor agents and arithmetic, never from the model.</p>
          <p><b>Human-like messages</b>: every vendor contact and our buyer have their own writing style; the model may rewrite a message, but only if every number stays exactly the same.</p>
        </CardBody>
      </Card>
    </div>
  );
}

function SearchKeys() {
  const { actor } = useLive();
  const toast = useToast();
  const allowed = canRunClock(actor?.role);
  const [st, setSt] = React.useState<{ providers: SearchProvider[]; sources: string[]; online_enabled: boolean } | null>(null);
  const [draft, setDraft] = React.useState<Record<string, string>>({});
  const [busy, setBusy] = React.useState<string | null>(null);
  React.useEffect(() => { kaya.searchKeys().then(setSt).catch(() => {}); }, []);
  const save = async (p: SearchProvider["provider"], key: string | null) => {
    setBusy(p);
    try {
      setSt(await kaya.setSearchKey(actor!, p, key));
      setDraft((x) => ({ ...x, [p]: "" }));
      if (key) {
        const r = await kaya.testSearchKey(actor!, p);
        toast({ kind: r.ok ? "success" : "error", title: r.ok ? "Key saved and working" : "Key saved, but the test failed", body: r.message });
      } else toast({ kind: "success", title: "Key removed" });
    } catch (e) {
      toast({ kind: "error", title: "Couldn't save the key", body: String((e as Error).message) });
    } finally { setBusy(null); }
  };
  return (
    <Card className="md:col-span-2">
      <CardHeader title="Online supplier search" description="Used only after you approve a search in the chat. Only the item name and city are sent: never quantities, budgets or your company name." />
      <CardBody className="space-y-3 text-[13px]">
        {!st ? <p className="text-ink-500">Checking…</p> : (
          <>
            <p className="text-ink-600">Always on: <b>OpenStreetMap</b> (free, real shops; mostly retailers). Free web search pages (DuckDuckGo, Bing) block automated searches, and KayaAI does not get around that. Add a key from one of these official APIs to find B2B suppliers and real reviews. All three have a free tier.</p>
            <div className="divide-y divide-ink-100 rounded-md border border-ink-100">
              {st.providers.map((p) => (
                <div key={p.provider} className="flex flex-wrap items-center gap-3 p-3">
                  <div className="min-w-[220px] flex-1">
                    <div className="font-medium">{p.label} {p.configured ? <Badge tone="green">Configured {p.hint ?? ""}</Badge> : <Badge tone="neutral">Not set</Badge>}
                      {p.from === "environment" && <span className="ml-1 text-[12px] text-ink-400">(from environment)</span>}</div>
                    <div className="text-[12px] text-ink-500">{p.gives} · <a className="text-brand-600 underline" href={p.signup} target="_blank" rel="noreferrer">get a key</a></div>
                  </div>
                  {allowed && p.from !== "environment" && (
                    <div className="flex items-center gap-2">
                      <Input type="password" autoComplete="off" placeholder={p.configured ? "Replace key" : "Paste API key"} className="w-56"
                        value={draft[p.provider] ?? ""} onChange={(e) => setDraft((x) => ({ ...x, [p.provider]: e.target.value }))} />
                      <Button size="sm" variant="outline" loading={busy === p.provider} disabled={!draft[p.provider]} onClick={() => save(p.provider, draft[p.provider])}>Save & test</Button>
                      {p.configured && <Button size="sm" variant="ghost" disabled={busy === p.provider} onClick={() => save(p.provider, null)}>Remove</Button>}
                    </div>
                  )}
                </div>
              ))}
            </div>
            {!allowed && <p className="text-ink-500">Only administrators and procurement managers can change these keys.</p>}
            <p className="text-[12px] text-ink-500">Keys are stored on this server (storage/config/search_keys.json, readable only by the server&apos;s user) and are never shown again. Active sources now: {st.sources.join(", ") || "none (online search off)"}.</p>
          </>
        )}
      </CardBody>
    </Card>
  );
}
