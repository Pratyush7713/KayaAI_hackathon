"use client";

import * as React from "react";
import { useSearchParams, useRouter } from "next/navigation";
import { Upload, FileText, Loader2, CheckCircle2, XCircle, Trash2, Plus, Sparkles, PenLine, ArrowLeft, ArrowRight, Radar, BadgeCheck } from "lucide-react";
import { useWorkspace } from "@/lib/workspace";
import { useAuth } from "@/lib/auth";
import { api, ApiError } from "@/lib/api/client";
import type { UploadedDocument, AgentRunResult, VendorDiscoveryOutput, VendorPrequalOutput } from "@/lib/api/types";
import { emptyDraft, fromExtracted, toRequirement, validateDraft, KNOWN_PARAMS, type DraftRequirement } from "@/lib/requirement";
import { Card, CardHeader, CardBody } from "@/components/ui/card";
import { Button, ButtonLink } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Field, Input, Select, Textarea, Checkbox } from "@/components/ui/form";
import { Segmented } from "@/components/ui/tabs";
import { Callout, EmptyState } from "@/components/ui/misc";
import { Table, THead, TH, TR, TD } from "@/components/ui/table";
import { PageHeader } from "@/components/app/page";
import { EvidenceChip } from "@/components/app/evidence";
import { ConfidenceBadge, QualBadge } from "@/components/app/status";
import { useToast } from "@/components/ui/toast";
import { cn, formatDate, uid } from "@/lib/utils";

type Step = "input" | "review" | "started";

function Inner() {
  const sp = useSearchParams();
  const router = useRouter();
  const { data, addRequest } = useWorkspace();
  const { user } = useAuth();
  const toast = useToast();
  const [method, setMethod] = React.useState<"upload" | "manual">("upload");
  const [step, setStep] = React.useState<Step>("input");
  const [draft, setDraft] = React.useState<DraftRequirement>(emptyDraft(sp.get("project") ?? ""));
  const [files, setFiles] = React.useState<(Partial<UploadedDocument> & { localName: string; state: "uploading" | "parsed" | "failed"; size: number; at: string })[]>([]);
  const [errors, setErrors] = React.useState<Record<string, string>>({});
  const [running, setRunning] = React.useState(false);
  const [result, setResult] = React.useState<{ id: string; discovery?: AgentRunResult<VendorDiscoveryOutput>; prequal?: AgentRunResult<VendorPrequalOutput>; error?: string } | null>(null);
  const inputRef = React.useRef<HTMLInputElement>(null);
  const [drag, setDrag] = React.useState(false);

  const set = <K extends keyof DraftRequirement>(k: K, v: DraftRequirement[K]) => setDraft((d) => ({ ...d, [k]: v }));

  async function handleFiles(list: FileList | null) {
    if (!list) return;
    for (const f of Array.from(list)) {
      const row = { localName: f.name, state: "uploading" as const, size: f.size, at: new Date().toISOString() };
      setFiles((s) => [...s, row]);
      try {
        const res = await api.upload(f);
        setFiles((s) => s.map((x) => (x === row || (x.localName === f.name && x.state === "uploading") ? { ...x, ...res, state: res.status === "parsed" ? "parsed" : "failed" } : x)));
        if (res.extracted_requirement) {
          setDraft((d) => {
            const ex = fromExtracted(res.extracted_requirement!, d.projectId);
            // merge: keep anything the user already typed, add newly extracted specs
            const keys = new Set(d.specs.map((s) => s.key));
            return {
              ...d,
              product: d.product || ex.product,
              category: d.category || ex.category,
              quantity: d.quantity || ex.quantity,
              deliveryDays: d.deliveryDays || ex.deliveryDays,
              deliveryLocation: d.deliveryLocation || ex.deliveryLocation,
              certifications: d.certifications || ex.certifications,
              specs: [...d.specs, ...ex.specs.filter((s) => !keys.has(s.key))],
              sourceDocuments: [...d.sourceDocuments, ...ex.sourceDocuments],
              evidence: [...d.evidence, ...ex.evidence],
            };
          });
        }
      } catch (e) {
        const msg = e instanceof ApiError && e.kind === "network" ? "API unreachable – start the backend to process documents." : (e as Error).message;
        setFiles((s) => s.map((x) => (x.localName === f.name && x.state === "uploading" ? { ...x, state: "failed", error: msg } : x)));
      }
    }
  }

  const goReview = () => {
    if (method === "manual") {
      const e = validateDraft(draft);
      setErrors(e);
      if (Object.keys(e).length) return;
    }
    setStep("review");
  };

  async function start() {
    const e = validateDraft(draft);
    setErrors(e);
    if (Object.keys(e).length) {
      toast({ kind: "error", title: "Fix the highlighted fields", body: "Some required information is missing." });
      return;
    }
    const id = `REQ-${draft.projectId.split("-")[1] ?? "GEN"}-${uid("").slice(1)}`;
    const project = data.projects.find((p) => p.id === draft.projectId);
    const requirement = toRequirement(draft, id, project?.name);
    addRequest({
      id, projectId: draft.projectId, product: draft.product, category: draft.category.toLowerCase(), quantity: Number(draft.quantity), unit: draft.unit,
      budget: draft.budget ? Number(draft.budget) : null, requiredBy: draft.requiredBy || null, deliveryLocation: draft.deliveryLocation,
      certifications: requirement.required_certifications,
      specs: draft.specs.map((s) => ({ parameter: s.label || s.key, value: s.value, unit: s.unit || undefined, rule: s.rule })),
      instructions: draft.instructions, stage: "vendor_discovery", updatedAt: new Date().toISOString(), createdBy: user?.name ?? "—",
      sourceDocuments: files.filter((f) => f.state === "parsed").map((f) => f.localName), demo: false,
    });
    setRunning(true);
    setStep("started");
    try {
      const discovery = await api.discovery({ requirement, mode: "offline" });
      const prequal = discovery.result.vendors.length
        ? await api.prequalification({ requirement, vendors: discovery.result.vendors })
        : undefined;
      setResult({ id, discovery, prequal });
    } catch (err) {
      setResult({ id, error: err instanceof ApiError && err.kind === "network" ? "The agent API is unreachable. The request was saved; run discovery once the backend is up." : (err as Error).message });
    } finally {
      setRunning(false);
    }
  }

  return (
    <>
      <PageHeader
        crumbs={[{ label: "Procurement" }, { label: "New request" }]}
        title="New procurement request"
        description="Capture what you need to buy. Extracted values are always shown for your review before any agent runs."
      />

      <Stepper step={step} />

      {step === "input" && (
        <>
          <div className="mb-5"><Segmented value={method} onChange={setMethod} options={[{ value: "upload", label: <span className="flex items-center gap-1.5"><Upload className="h-3.5 w-3.5" />Upload documents</span> }, { value: "manual", label: <span className="flex items-center gap-1.5"><PenLine className="h-3.5 w-3.5" />Manual entry</span> }]} /></div>
          <div className="grid gap-6 xl:grid-cols-[1.4fr_1fr]">
            {method === "upload" ? (
              <Card>
                <CardHeader title="Upload specifications & purchase documents" description="PDF, DOCX, XLSX, CSV or TXT · up to 25 MB each · processed by the private API" />
                <CardBody>
                  <div
                    onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
                    onDragLeave={() => setDrag(false)}
                    onDrop={(e) => { e.preventDefault(); setDrag(false); handleFiles(e.dataTransfer.files); }}
                    onClick={() => inputRef.current?.click()}
                    className={cn("flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-12 text-center transition", drag ? "border-brand-500 bg-brand-50/50" : "border-line-strong hover:border-brand-200 hover:bg-canvas")}
                  >
                    <Upload className="h-6 w-6 text-ink-400" />
                    <p className="mt-3 text-sm font-medium text-ink-900">Drop files here or click to browse</p>
                    <p className="mt-1 text-[12.5px] text-ink-500">Multiple files supported. Text, tables and page numbers are preserved for citations.</p>
                    <input ref={inputRef} type="file" multiple accept=".pdf,.docx,.xlsx,.xls,.csv,.txt" className="hidden" onChange={(e) => { handleFiles(e.target.files); e.target.value = ""; }} />
                  </div>
                  {files.length > 0 && (
                    <div className="mt-5 overflow-hidden rounded-xl border border-line">
                      <Table>
                        <THead><tr><TH>File</TH><TH>Type</TH><TH>Uploaded</TH><TH>Status</TH><TH /></tr></THead>
                        <tbody>
                          {files.map((f, i) => (
                            <TR key={i}>
                              <TD><span className="flex items-center gap-2"><FileText className="h-4 w-4 text-ink-400" />{f.localName}</span>{f.error && <p className="mt-1 text-[12px] text-red-600">{f.error}</p>}</TD>
                              <TD className="uppercase text-ink-500">{f.localName.split(".").pop()}</TD>
                              <TD className="text-ink-500">{formatDate(f.at, true)}</TD>
                              <TD>
                                {f.state === "uploading" ? <Badge tone="blue"><Loader2 className="h-3 w-3 animate-spin" />Processing</Badge>
                                  : f.state === "parsed" ? <Badge tone="green"><CheckCircle2 className="h-3 w-3" />Parsed · {f.pages} page(s){f.processing_ms !== undefined && ` · ${f.processing_ms} ms`}</Badge>
                                  : <Badge tone="red"><XCircle className="h-3 w-3" />Failed</Badge>}
                              </TD>
                              <TD className="text-right"><button onClick={() => setFiles((s) => s.filter((_, j) => j !== i))} className="text-ink-400 hover:text-red-600"><Trash2 className="h-4 w-4" /></button></TD>
                            </TR>
                          ))}
                        </tbody>
                      </Table>
                    </div>
                  )}
                  <div className="mt-5 flex items-center justify-between gap-3">
                    <Field label="Project" required error={errors.projectId} className="w-72">
                      <Select value={draft.projectId} onChange={(e) => set("projectId", e.target.value)}>
                        <option value="">Select project…</option>
                        {data.projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                      </Select>
                    </Field>
                    <Button onClick={goReview} disabled={!files.some((f) => f.state === "parsed") || !draft.projectId}>Review extracted requirements <ArrowRight className="h-4 w-4" /></Button>
                  </div>
                </CardBody>
              </Card>
            ) : (
              <ManualForm draft={draft} set={set} setDraft={setDraft} errors={errors} projects={data.projects} onNext={goReview} />
            )}
            <Card className="h-fit">
              <CardHeader title="What happens next" />
              <CardBody className="space-y-4 text-[13px] text-ink-500">
                <Step n={1} t="Extraction" b="The private API reads each document and pulls out quantity, parameters, certifications and delivery terms, keeping page references." />
                <Step n={2} t="Your review" b="You confirm or correct every field. Values the extractor couldn&apos;t find stay empty. Nothing is guessed." />
                <Step n={3} t="Agent analysis" b="Vendor Discovery searches the local vendor database and the Prequalification agent scores each vendor against the evidence." />
                <Callout tone="info">Rule-based extraction runs today; when Ollama is up, the local LLM assists. Neither may invent values.</Callout>
              </CardBody>
            </Card>
          </div>
        </>
      )}

      {step === "review" && (
        <div className="space-y-6">
          {draft.specs.some((s) => (s.extractionConfidence ?? 1) < 0.95) && (
            <Callout tone="warning" title="Please confirm extracted values">Fields extracted with less than 95% confidence are highlighted. Check each one against its source before continuing.</Callout>
          )}
          {method === "upload" && draft.specs.length === 0 && (
            <Callout tone="warning" title="No technical parameters were extracted">The extractor didn&apos;t find any parameter it recognises. Add the parameters manually below.</Callout>
          )}
          <ManualForm draft={draft} set={set} setDraft={setDraft} errors={errors} projects={data.projects} review />
          <div className="flex justify-between">
            <Button variant="outline" onClick={() => setStep("input")}><ArrowLeft className="h-4 w-4" /> Back</Button>
            <Button size="lg" onClick={start}><Sparkles className="h-4 w-4" /> Start AI Procurement Analysis</Button>
          </div>
        </div>
      )}

      {step === "started" && (
        <Card>
          <CardHeader title={result ? `Request ${result.id} created` : "Running agents…"} description="Saved to the workspace. Vendor discovery and prequalification ran on the private API." />
          <CardBody className="space-y-5">
            {running && <div className="flex items-center gap-2 text-sm text-ink-500"><Loader2 className="h-4 w-4 animate-spin" /> Vendor Discovery → Prequalification…</div>}
            {result?.error && <Callout tone="warning" title="Agents could not run">{result.error}</Callout>}
            {result?.discovery && (
              <div className="rounded-xl border border-line p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="flex items-center gap-2 font-medium"><Radar className="h-4 w-4 text-brand-600" /> Vendor Discovery Agent</p>
                  <ConfidenceBadge c={result.discovery.confidence} />
                </div>
                <p className="mt-2 text-sm text-ink-700">{result.discovery.result.vendors.length} vendors and {result.discovery.result.product_matches.length} product matches found in <b>{result.discovery.result.search_mode}</b> mode.</p>
                {result.discovery.result.limitations.map((l, i) => <p key={i} className="mt-1 text-[12.5px] text-ink-500">• {l}</p>)}
                {result.discovery.result.vendors.length === 0 && (
                  <Callout tone="info" className="mt-3" title="No matching vendors in the local database">
                    The agent doesn&apos;t invent suppliers. Register vendors, or enable live discovery (not connected in this prototype).
                  </Callout>
                )}
              </div>
            )}
            {result?.prequal && (
              <div className="rounded-xl border border-line p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="flex items-center gap-2 font-medium"><BadgeCheck className="h-4 w-4 text-brand-600" /> Prequalification Agent</p>
                  <ConfidenceBadge c={result.prequal.confidence} />
                </div>
                <p className="mt-2 text-sm text-ink-700">{result.prequal.result.summary}</p>
                <div className="mt-3 flex flex-wrap gap-2">
                  {result.prequal.result.scorecards.map((s) => (
                    <span key={s.vendor_id} className="inline-flex items-center gap-1.5 rounded-lg border border-line px-2 py-1 text-[12.5px]">{s.vendor_name}<QualBadge s={s.overall_status} /></span>
                  ))}
                </div>
              </div>
            )}
            {!running && (
              <div className="flex flex-wrap gap-2">
                <ButtonLink href={`/app/projects/${draft.projectId}?tab=requests`} variant="outline">View in project</ButtonLink>
                <ButtonLink href={`/app/rfqs/new?request=${result?.id}`}>Create RFQ for shortlisted vendors <ArrowRight className="h-4 w-4" /></ButtonLink>
                <Button variant="ghost" onClick={() => { setDraft(emptyDraft()); setFiles([]); setResult(null); setStep("input"); router.replace("/app/procurement/new"); }}>Start another</Button>
              </div>
            )}
          </CardBody>
        </Card>
      )}
    </>
  );
}

function ManualForm({ draft, set, setDraft, errors, projects, onNext, review }: {
  draft: DraftRequirement;
  set: <K extends keyof DraftRequirement>(k: K, v: DraftRequirement[K]) => void;
  setDraft: React.Dispatch<React.SetStateAction<DraftRequirement>>;
  errors: Record<string, string>;
  projects: { id: string; name: string }[];
  onNext?: () => void;
  review?: boolean;
}) {
  const updateSpec = (i: number, patch: Partial<DraftRequirement["specs"][number]>) =>
    setDraft((d) => ({ ...d, specs: d.specs.map((s, j) => (j === i ? { ...s, ...patch, extractionConfidence: patch.value !== undefined ? 1 : s.extractionConfidence } : s)) }));
  return (
    <Card>
      <CardHeader title={review ? "Review & correct requirements" : "Requirement details"} description={review ? "Everything below can be edited. Source citations open the original document." : "Fields marked * are required."} />
      <CardBody className="space-y-6">
        <div className="grid gap-4 md:grid-cols-3">
          <Field label="Project" required error={errors.projectId}>
            <Select value={draft.projectId} onChange={(e) => set("projectId", e.target.value)}>
              <option value="">Select project…</option>
              {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </Select>
          </Field>
          <Field label="Product name" required error={errors.product}><Input value={draft.product} onChange={(e) => set("product", e.target.value)} placeholder="e.g. 4P MCCB 100 A" /></Field>
          <Field label="Product category" required error={errors.category} hint="Used to match vendors, e.g. 'electrical switch'"><Input value={draft.category} onChange={(e) => set("category", e.target.value)} /></Field>
          <Field label="Required quantity" required error={errors.quantity}><Input type="number" min={0} value={draft.quantity} onChange={(e) => set("quantity", e.target.value)} /></Field>
          <Field label="Unit"><Input value={draft.unit} onChange={(e) => set("unit", e.target.value)} /></Field>
          <Field label="Budget (INR)" error={errors.budget} hint="Leave empty if not yet approved"><Input type="number" min={0} value={draft.budget} onChange={(e) => set("budget", e.target.value)} /></Field>
          <Field label="Required delivery date"><Input type="date" value={draft.requiredBy} onChange={(e) => set("requiredBy", e.target.value)} /></Field>
          <Field label="…or delivery within (days of PO)"><Input type="number" min={0} value={draft.deliveryDays} onChange={(e) => set("deliveryDays", e.target.value)} /></Field>
          <Field label="Delivery location"><Input value={draft.deliveryLocation} onChange={(e) => set("deliveryLocation", e.target.value)} /></Field>
        </div>
        <Field label="Required certifications" hint="Comma separated, e.g. IEC 60947, BIS"><Input value={draft.certifications} onChange={(e) => set("certifications", e.target.value)} /></Field>

        <div>
          <div className="mb-2 flex items-center justify-between">
            <p className="text-[13px] font-medium text-ink-700">Technical specifications</p>
            <div className="flex gap-2">
              <Select className="h-8 w-52 text-[13px]" value="" onChange={(e) => {
                const k = KNOWN_PARAMS.find((p) => p.key === e.target.value);
                if (k) setDraft((d) => ({ ...d, specs: [...d.specs, { key: k.key, label: k.label, value: "", unit: k.unit ?? "", rule: k.rule, mandatory: true }] }));
              }}>
                <option value="">+ Add standard parameter…</option>
                {KNOWN_PARAMS.filter((k) => !draft.specs.some((s) => s.key === k.key)).map((k) => <option key={k.key} value={k.key}>{k.label}</option>)}
              </Select>
              <Button size="sm" variant="outline" onClick={() => setDraft((d) => ({ ...d, specs: [...d.specs, { key: "", label: "", value: "", unit: "", rule: "exact", mandatory: true }] }))}><Plus className="h-3.5 w-3.5" /> Custom</Button>
            </div>
          </div>
          {draft.specs.length === 0 ? (
            <div className="rounded-xl border border-dashed border-line-strong"><EmptyState title="No parameters yet" body="Add the parameters the compliance agent should check." /></div>
          ) : (
            <div className="overflow-hidden rounded-xl border border-line">
              <Table>
                <THead><tr><TH>Parameter</TH><TH>Rule</TH><TH>Value</TH><TH>Unit</TH><TH>Mandatory</TH>{review && <TH>Source</TH>}<TH /></tr></THead>
                <tbody>
                  {draft.specs.map((s, i) => {
                    const low = (s.extractionConfidence ?? 1) < 0.95;
                    return (
                      <TR key={i} className={low ? "bg-amber-50/60" : ""}>
                        <TD className="min-w-[180px]">
                          <Input className="h-8" value={s.label || s.key} onChange={(e) => updateSpec(i, { label: e.target.value, key: s.key && KNOWN_PARAMS.some((k) => k.key === s.key) ? s.key : e.target.value })} placeholder="Parameter" />
                          {errors[`spec_${i}`] && <p className="mt-1 text-[11.5px] text-red-600">{errors[`spec_${i}`]}</p>}
                        </TD>
                        <TD><Select className="h-8 w-28" value={s.rule} onChange={(e) => updateSpec(i, { rule: e.target.value as "exact" })}><option value="exact">equals</option><option value="min">at least</option><option value="max">at most</option></Select></TD>
                        <TD><Input className="h-8 w-24" value={s.value} onChange={(e) => updateSpec(i, { value: e.target.value })} /></TD>
                        <TD><Input className="h-8 w-20" value={s.unit} onChange={(e) => updateSpec(i, { unit: e.target.value })} /></TD>
                        <TD><Checkbox checked={s.mandatory} onChange={(v) => updateSpec(i, { mandatory: v })} /></TD>
                        {review && (
                          <TD>
                            {s.evidence ? <EvidenceChip e={s.evidence} /> : <span className="text-[12px] text-ink-400">Entered manually</span>}
                            {s.extractionConfidence !== undefined && s.evidence && <p className={cn("mt-1 text-[11.5px]", low ? "text-amber-700" : "text-ink-400")}>Extraction confidence {Math.round(s.extractionConfidence * 100)}%</p>}
                          </TD>
                        )}
                        <TD><button onClick={() => setDraft((d) => ({ ...d, specs: d.specs.filter((_, j) => j !== i) }))} className="text-ink-400 hover:text-red-600"><Trash2 className="h-4 w-4" /></button></TD>
                      </TR>
                    );
                  })}
                </tbody>
              </Table>
            </div>
          )}
        </div>
        <Field label="Additional instructions"><Textarea value={draft.instructions} onChange={(e) => set("instructions", e.target.value)} placeholder="Packing, inspection, documentation, site access…" /></Field>
        {onNext && <div className="flex justify-end"><Button onClick={onNext}>Review <ArrowRight className="h-4 w-4" /></Button></div>}
      </CardBody>
    </Card>
  );
}

function Stepper({ step }: { step: Step }) {
  const steps: [Step, string][] = [["input", "Requirement input"], ["review", "Review extracted data"], ["started", "AI analysis"]];
  const idx = steps.findIndex(([s]) => s === step);
  return (
    <ol className="mb-6 flex flex-wrap items-center gap-3 text-[13px]">
      {steps.map(([s, l], i) => (
        <li key={s} className="flex items-center gap-3">
          <span className={cn("flex items-center gap-2 font-medium", i <= idx ? "text-ink-900" : "text-ink-400")}>
            <span className={cn("flex h-6 w-6 items-center justify-center rounded-full text-[12px]", i < idx ? "bg-brand-600 text-white" : i === idx ? "bg-ink-900 text-white" : "bg-ink-900/[0.06]")}>{i < idx ? "✓" : i + 1}</span>
            {l}
          </span>
          {i < steps.length - 1 && <span className="h-px w-8 bg-line-strong" />}
        </li>
      ))}
    </ol>
  );
}

function Step({ n, t, b }: { n: number; t: string; b: string }) {
  return (
    <div className="flex gap-3">
      <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-brand-50 text-[12px] font-semibold text-brand-700">{n}</span>
      <div><p className="font-medium text-ink-900">{t}</p><p className="mt-0.5">{b}</p></div>
    </div>
  );
}

export default function NewProcurementPage() {
  return <React.Suspense><Inner /></React.Suspense>;
}
