"use client";

import * as React from "react";
import { kaya, ApiError, type Project } from "@/lib/kaya";
import { useLive, useLiveQuery } from "@/lib/live";
import { Dialog } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { Callout } from "@/components/ui/misc";

export const STATUSES: Project["status"][] = ["Planned", "Running", "On hold", "Completed"];
export const EDITOR_ROLES = ["admin", "procurement_manager", "project_manager"];

type Form = Record<string, string>;

const EMPTY: Form = {
  name: "", short: "", type: "", city: "", address: "", pincode: "", site_manager: "", receiving: "",
  start: "", end: "", budget_inr: "", status: "Planned", phase: "", description: "", packages: "",
};

/** The server rejects a status change that would strand open work unless the user confirms it (409). */
function conflict(e: unknown): string | null {
  if (!(e instanceof ApiError) || e.status !== 409) return null;
  try {
    return JSON.parse(e.message).message ?? e.message;
  } catch {
    return e.message;
  }
}

export function NewProjectDialog({ open, onClose, onCreated }: { open: boolean; onClose: () => void; onCreated: (p: Project) => void }) {
  const { actor } = useLive();
  const meta = useLiveQuery(() => kaya.meta());
  const [f, setF] = React.useState<Form>(EMPTY);
  const [busy, setBusy] = React.useState(false);
  const [err, setErr] = React.useState<string | null>(null);
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setF((x) => ({ ...x, [k]: e.target.value }));
  const cities = Object.keys(meta.data?.cities ?? {}).sort();
  const submit = async () => {
    if (!actor) return;
    setBusy(true);
    setErr(null);
    try {
      const fields: Record<string, unknown> = Object.fromEntries(Object.entries(f).filter(([, v]) => v.trim() !== ""));
      const p = await kaya.createProject(actor, fields);
      setF(EMPTY);
      onCreated(p);
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const ready = f.name && f.city && f.address && /^[1-9]\d{5}$/.test(f.pincode) && f.site_manager;
  return (
    <Dialog open={open} onClose={onClose} size="lg" title="New project"
      description="A site we deliver to. The assistant can order for it as soon as it's Planned or Running."
      footer={<>
        <Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button onClick={submit} disabled={!ready || busy}>{busy ? "Saving…" : "Add project"}</Button>
      </>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Project name" required className="sm:col-span-2"><Input value={f.name} onChange={set("name")} placeholder="e.g. Hinjewadi Phase 3 Office Fit-out" /></Field>
        <Field label="Short name" hint="Used in chat, e.g. “Hinjewadi P3”. Defaults to the first two words."><Input value={f.short} onChange={set("short")} /></Field>
        <Field label="Type"><Input value={f.type} onChange={set("type")} placeholder="e.g. Commercial office, Data centre" /></Field>
        <Field label="City" required hint="Cities we have vendor coverage for.">
          <Select value={f.city} onChange={set("city")}>
            <option value="">Select…</option>
            {cities.map((c) => <option key={c} value={c}>{c}</option>)}
          </Select>
        </Field>
        <Field label="PIN code" required error={f.pincode && !/^[1-9]\d{5}$/.test(f.pincode) ? "6 digits" : undefined}>
          <Input value={f.pincode} onChange={set("pincode")} inputMode="numeric" maxLength={6} />
        </Field>
        <Field label="Site address" required className="sm:col-span-2" hint="Deliveries go here. The map pin uses the city centre; the address isn't sent to any map service.">
          <Input value={f.address} onChange={set("address")} />
        </Field>
        <Field label="Site manager" required hint="Name and phone the vendor's driver should call."><Input value={f.site_manager} onChange={set("site_manager")} /></Field>
        <Field label="Receiving hours / gate"><Input value={f.receiving} onChange={set("receiving")} placeholder="e.g. Gate 2, Mon–Sat 9am–5pm" /></Field>
        <Field label="Start"><Input type="date" value={f.start} onChange={set("start")} /></Field>
        <Field label="Planned finish"><Input type="date" value={f.end} onChange={set("end")} /></Field>
        <Field label="Budget (₹)" hint="Total procurement budget for the site."><Input value={f.budget_inr} onChange={set("budget_inr")} inputMode="numeric" /></Field>
        <Field label="Status">
          <Select value={f.status} onChange={set("status")}>{STATUSES.filter((s) => s !== "Completed").map((s) => <option key={s}>{s}</option>)}</Select>
        </Field>
        <Field label="Current phase"><Input value={f.phase} onChange={set("phase")} placeholder="e.g. Civil works" /></Field>
        <Field label="Packages" hint="Comma-separated, e.g. Civil, MEP, Furniture"><Input value={f.packages} onChange={set("packages")} /></Field>
        <Field label="Description" className="sm:col-span-2"><Textarea value={f.description} onChange={set("description")} /></Field>
      </div>
      {err && <div className="mt-3"><Callout tone="danger">{err}</Callout></div>}
    </Dialog>
  );
}

export function EditProjectDialog({ p, open, onClose, onSaved }: { p: Omit<Project, "orders">; open: boolean; onClose: () => void; onSaved: () => void }) {
  const { actor } = useLive();
  const init = React.useCallback((): Form => ({
    status: p.status, phase: p.phase, progress_pct: String(p.progress_pct), site_manager: p.site_manager, receiving: p.receiving,
    end: p.end || "", budget_inr: String(p.budget_inr), address: p.address, pincode: p.pincode, description: p.description,
    packages: p.packages.join(", "),
  }), [p]);
  const [f, setF] = React.useState<Form>(init);
  const [busy, setBusy] = React.useState(false);
  const [err, setErr] = React.useState<string | null>(null);
  const [warn, setWarn] = React.useState<string | null>(null);
  React.useEffect(() => { if (open) { setF(init()); setErr(null); setWarn(null); } }, [open, init]);
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setF((x) => ({ ...x, [k]: e.target.value }));
  const save = async (force = false) => {
    if (!actor) return;
    setBusy(true);
    setErr(null);
    try {
      const fields: Record<string, unknown> = { ...f, packages: f.packages.split(",").map((x) => x.trim()).filter(Boolean) };
      await kaya.updateProject(actor, p.id, fields, force);
      onSaved();
    } catch (e) {
      const c = conflict(e);
      if (c) setWarn(c);
      else setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open={open} onClose={onClose} size="lg" title={`Edit ${p.short}`} description="Every change is logged with your name and the time."
      footer={<>
        <Button variant="ghost" onClick={onClose}>Cancel</Button>
        {warn ? <Button variant="danger" onClick={() => save(true)} disabled={busy}>Mark {f.status} anyway</Button>
          : <Button onClick={() => save(false)} disabled={busy}>{busy ? "Saving…" : "Save changes"}</Button>}
      </>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Status" hint={f.status === "Completed" || f.status === "On hold" ? "The assistant won't take new orders for this site." : undefined}>
          <Select value={f.status} onChange={(e) => { set("status")(e); setWarn(null); }}>{STATUSES.map((s) => <option key={s}>{s}</option>)}</Select>
        </Field>
        <Field label="Progress (%)"><Input type="number" min={0} max={100} value={f.progress_pct} onChange={set("progress_pct")} /></Field>
        <Field label="Current phase"><Input value={f.phase} onChange={set("phase")} /></Field>
        <Field label="Planned finish"><Input type="date" value={f.end} onChange={set("end")} /></Field>
        <Field label="Site manager"><Input value={f.site_manager} onChange={set("site_manager")} /></Field>
        <Field label="Receiving hours / gate"><Input value={f.receiving} onChange={set("receiving")} /></Field>
        <Field label="Site address" className="sm:col-span-2"><Input value={f.address} onChange={set("address")} /></Field>
        <Field label="PIN code"><Input value={f.pincode} onChange={set("pincode")} maxLength={6} /></Field>
        <Field label="Budget (₹)"><Input value={f.budget_inr} onChange={set("budget_inr")} inputMode="numeric" /></Field>
        <Field label="Packages" className="sm:col-span-2"><Input value={f.packages} onChange={set("packages")} /></Field>
        <Field label="Description" className="sm:col-span-2"><Textarea value={f.description} onChange={set("description")} /></Field>
      </div>
      {warn && <div className="mt-3"><Callout tone="warning">{warn}</Callout></div>}
      {err && <div className="mt-3"><Callout tone="danger">{err}</Callout></div>}
    </Dialog>
  );
}
