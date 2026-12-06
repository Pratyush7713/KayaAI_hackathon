"use client";

import * as React from "react";
import { FileText, Database, Globe, Calculator, ExternalLink, Quote } from "lucide-react";
import type { EvidenceReference, EvidenceDocument } from "@/lib/api/types";
import { api, ApiError } from "@/lib/api/client";
import { Dialog } from "@/components/ui/dialog";
import { Callout, SkeletonRows } from "@/components/ui/misc";
import { cn } from "@/lib/utils";

const icon = (t: EvidenceReference["source_type"]) =>
  t === "document" ? FileText : t === "website" ? Globe : t === "calculation" ? Calculator : Database;

function label(e: EvidenceReference) {
  const name = e.file_name ? e.file_name.split("/").pop() : e.page_title || e.record_id || e.source_type;
  return `${name}${e.page ? ` · p.${e.page}` : ""}${e.table_or_row ? ` · ${e.table_or_row}` : ""}`;
}

export function EvidenceChip({ e, className }: { e: EvidenceReference; className?: string }) {
  const [open, setOpen] = React.useState(false);
  const Icon = icon(e.source_type);
  return (
    <>
      <button
        onClick={() => setOpen(true)}
        title={e.excerpt ?? undefined}
        className={cn(
          "inline-flex max-w-full items-center gap-1 rounded-md border border-line bg-canvas px-1.5 py-0.5 text-[11.5px] font-medium text-ink-700 transition hover:border-brand-200 hover:bg-brand-50 hover:text-brand-700",
          className,
        )}
      >
        <Icon className="h-3 w-3 shrink-0" />
        <span className="truncate">{label(e)}</span>
      </button>
      <EvidenceViewer open={open} onClose={() => setOpen(false)} evidence={e} />
    </>
  );
}

export function EvidenceList({ items, max = 3 }: { items: (EvidenceReference | null | undefined)[]; max?: number }) {
  const list = items.filter(Boolean) as EvidenceReference[];
  const [all, setAll] = React.useState(false);
  if (!list.length) return <span className="text-xs text-ink-400">No source cited</span>;
  const shown = all ? list : list.slice(0, max);
  return (
    <div className="flex flex-wrap gap-1">
      {shown.map((e, i) => (
        <EvidenceChip key={e.evidence_id + i} e={e} />
      ))}
      {list.length > max && !all && (
        <button onClick={() => setAll(true)} className="text-[11.5px] text-brand-600 hover:underline">
          +{list.length - max} more
        </button>
      )}
    </div>
  );
}

function Highlight({ text, needle }: { text: string; needle?: string | null }) {
  if (!needle || !text.includes(needle)) return <>{text}</>;
  const i = text.indexOf(needle);
  return (
    <>
      {text.slice(0, i)}
      <mark className="rounded bg-amber-200/80 px-0.5 text-ink-950">{needle}</mark>
      {text.slice(i + needle.length)}
    </>
  );
}

export function EvidenceViewer({ open, onClose, evidence }: { open: boolean; onClose: () => void; evidence: EvidenceReference }) {
  const [doc, setDoc] = React.useState<EvidenceDocument | null>(null);
  const [err, setErr] = React.useState<ApiError | null>(null);
  const [page, setPage] = React.useState<number>(evidence.page ?? 1);

  React.useEffect(() => {
    if (!open || evidence.source_type !== "document" || !evidence.file_name) return;
    setDoc(null);
    setErr(null);
    api
      .evidence(evidence.file_name)
      .then((d) => {
        setDoc(d);
        if (!evidence.page && evidence.excerpt) {
          const hit = d.pages.find((p) => p.text.includes(evidence.excerpt!));
          if (hit) setPage(hit.page);
        }
      })
      .catch((e) => setErr(e));
  }, [open, evidence]);

  const current = doc?.pages.find((p) => p.page === page);
  const excerptFound = !!(evidence.excerpt && current?.text.includes(evidence.excerpt));

  return (
    <Dialog open={open} onClose={onClose} size="lg" title="Evidence viewer" description={label(evidence)}>
      <div className="space-y-4">
        <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-[13px] sm:grid-cols-3">
          <Meta k="Source type" v={evidence.source_type} />
          <Meta k="Document" v={evidence.file_name} />
          <Meta k="Page" v={evidence.page} />
          <Meta k="Record" v={evidence.record_id} />
          <Meta k="Section" v={evidence.section} />
          <Meta k="Retrieved" v={evidence.retrieved_at?.slice(0, 19).replace("T", " ")} />
        </dl>

        {evidence.excerpt && (
          <div className="flex gap-2 rounded-lg border border-line bg-canvas p-3 text-[13px] text-ink-700">
            <Quote className="mt-0.5 h-3.5 w-3.5 shrink-0 text-ink-400" />
            <span>{evidence.excerpt}</span>
          </div>
        )}

        {evidence.url && (
          <a href={evidence.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-[13px] text-brand-600 hover:underline">
            {evidence.url} <ExternalLink className="h-3 w-3" />
          </a>
        )}

        {evidence.source_type === "document" && evidence.file_name ? (
          err ? (
            <Callout tone={err.kind === "network" ? "warning" : "danger"} title={err.kind === "network" ? "Backend unreachable" : "Source not available"}>
              {err.kind === "network"
                ? "Start the KiviAI API to open the original document. The citation above is what the agent recorded."
                : err.message}
            </Callout>
          ) : !doc ? (
            <SkeletonRows rows={3} />
          ) : (
            <div className="rounded-xl border border-line">
              <div className="flex items-center justify-between border-b border-line px-3 py-2 text-[12px] text-ink-500">
                <span className="font-mono">{doc.resolved_path}</span>
                <div className="flex gap-1">
                  {doc.pages.map((p) => (
                    <button
                      key={p.page}
                      onClick={() => setPage(p.page)}
                      className={cn(
                        "h-6 min-w-6 rounded px-1.5 font-medium",
                        p.page === page ? "bg-ink-900 text-white" : "hover:bg-ink-900/5",
                        p.page === evidence.page && p.page !== page && "ring-1 ring-amber-400",
                      )}
                    >
                      {p.page}
                    </button>
                  ))}
                </div>
              </div>
              <pre className="max-h-[360px] overflow-auto whitespace-pre-wrap p-4 font-mono text-[12.5px] leading-relaxed text-ink-900">
                <Highlight text={current?.text ?? ""} needle={evidence.excerpt} />
              </pre>
              {evidence.excerpt && (
                <div className={cn("border-t border-line px-3 py-2 text-[12px]", excerptFound ? "text-emerald-700" : "text-amber-700")}>
                  {excerptFound
                    ? `✓ Cited excerpt found on page ${page}.`
                    : `Cited excerpt not found verbatim on page ${page}. Check other pages or treat this citation with caution.`}
                </div>
              )}
            </div>
          )
        ) : (
          <Callout tone="info">
            {evidence.source_type === "database"
              ? "This finding comes from a record in the local database (not a document)."
              : evidence.source_type === "calculation"
                ? "This value was calculated by the agent from the cited inputs."
                : "No document attached to this reference."}
          </Callout>
        )}
      </div>
    </Dialog>
  );
}

function Meta({ k, v }: { k: string; v: React.ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-ink-500">{k}</dt>
      <dd className="truncate font-medium text-ink-900">{v ?? "—"}</dd>
    </div>
  );
}
