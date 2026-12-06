"use client";

import * as React from "react";
import { Upload, FileText, Eye, Search } from "lucide-react";
import { api, ApiError } from "@/lib/api/client";
import { useApi } from "@/lib/api/hooks";
import type { EvidenceReference } from "@/lib/api/types";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/form";
import { Tabs } from "@/components/ui/tabs";
import { Table, THead, TH, TR, TD } from "@/components/ui/table";
import { Callout, EmptyState, SkeletonRows } from "@/components/ui/misc";
import { PageHeader } from "@/components/app/page";
import { EvidenceViewer } from "@/components/app/evidence";
import { useToast } from "@/components/ui/toast";
import { formatDate, humanize } from "@/lib/utils";

export default function DocumentsPage() {
  const { data, loading, error, reload } = useApi(() => api.documents(), []);
  const toast = useToast();
  const [tab, setTab] = React.useState<"uploaded" | "sources">("uploaded");
  const [q, setQ] = React.useState("");
  const [view, setView] = React.useState<EvidenceReference | null>(null);
  const [busy, setBusy] = React.useState(false);
  const ref = React.useRef<HTMLInputElement>(null);

  const upload = async (files: FileList | null) => {
    if (!files?.length) return;
    setBusy(true);
    for (const f of Array.from(files)) {
      try {
        const r = await api.upload(f);
        toast({ kind: r.status === "parsed" ? "success" : "error", title: `${f.name}: ${r.status}`, body: r.status === "parsed" ? `${r.pages} page(s) parsed in ${r.processing_ms} ms` : r.error });
      } catch (e) {
        toast({ kind: "error", title: `${f.name} failed`, body: e instanceof ApiError ? e.message : String(e) });
      }
    }
    setBusy(false);
    reload();
  };

  const open = (file: string) => setView({ evidence_id: file, source_type: "document", file_name: file });
  const uploaded = (data?.uploaded ?? []).filter((d) => !q || d.file_name.toLowerCase().includes(q.toLowerCase()));
  const sources = (data?.sample ?? []).filter((d) => !q || (d.file_name + d.folder).toLowerCase().includes(q.toLowerCase()));

  return (
    <>
      <PageHeader
        title="Documents"
        description="Specifications, quotations, datasheets and vendor certificates, stored and parsed inside your private environment."
        actions={<><input ref={ref} type="file" multiple hidden accept=".pdf,.docx,.xlsx,.xls,.csv,.txt" onChange={(e) => { upload(e.target.files); e.target.value = ""; }} /><Button onClick={() => ref.current?.click()} loading={busy} disabled={!!error}><Upload className="h-4 w-4" /> Upload</Button></>}
      />
      {error ? (
        <Callout tone="warning" title="Document store unavailable" action={<Button size="sm" variant="outline" onClick={reload}>Retry</Button>}>{error.kind === "network" ? "The API is unreachable. Documents are stored by the backend." : error.message}</Callout>
      ) : (
        <Card>
          <div className="flex flex-wrap items-center justify-between gap-3 px-3">
            <Tabs value={tab} onChange={setTab} className="border-0" tabs={[{ value: "uploaded", label: "Uploaded", count: data?.uploaded.length }, { value: "sources", label: "Agent source documents", count: data?.sample.length }]} />
            <div className="relative w-64 py-2"><Search className="pointer-events-none absolute left-3 top-4.5 h-4 w-4 text-ink-400" /><Input className="h-8 pl-9" placeholder="Filter…" value={q} onChange={(e) => setQ(e.target.value)} /></div>
          </div>
          <div className="border-t border-line" />
          {loading ? <SkeletonRows rows={5} /> : tab === "uploaded" ? (
            uploaded.length === 0 ? <EmptyState icon={<FileText className="h-5 w-5" />} title="No uploaded documents" body="Upload specifications or quotations here, or from New Procurement." /> : (
              <Table>
                <THead><tr><TH>File</TH><TH>Type</TH><TH>Size</TH><TH>Uploaded</TH><TH>Pages</TH><TH>Status</TH><TH /></tr></THead>
                <tbody>
                  {uploaded.map((d) => (
                    <TR key={d.document_id}>
                      <TD><span className="flex items-center gap-2 font-medium"><FileText className="h-4 w-4 text-ink-400" />{d.file_name}</span><p className="font-mono text-[11px] text-ink-400">{d.document_id}</p></TD>
                      <TD className="uppercase text-ink-500">{d.file_type}</TD>
                      <TD className="tabular text-ink-500">{(d.size_bytes / 1024).toFixed(1)} KB</TD>
                      <TD className="text-ink-500">{formatDate(d.uploaded_at, true)}</TD>
                      <TD className="tabular">{d.pages ?? "—"}</TD>
                      <TD>{d.status === "parsed" ? <Badge tone="green">Parsed</Badge> : <Badge tone="red" >Failed</Badge>}{d.error && <p className="mt-1 text-[11.5px] text-red-600">{d.error}</p>}</TD>
                      <TD className="text-right">{d.status === "parsed" && <Button size="sm" variant="ghost" onClick={() => open(d.stored_as)}><Eye className="h-3.5 w-3.5" />View</Button>}</TD>
                    </TR>
                  ))}
                </tbody>
              </Table>
            )
          ) : (
            <>
              <div className="px-5 py-3 text-[12.5px] text-ink-500">These are the documents the agents cite. They are synthetic, generated by <code className="font-mono">scripts/build_sample_documents.py</code>, and a test verifies that every cited excerpt appears on its cited page.</div>
              <Table>
                <THead><tr><TH>File</TH><TH>Folder</TH><TH>Size</TH><TH>Provenance</TH><TH /></tr></THead>
                <tbody>
                  {sources.map((d) => (
                    <TR key={d.path}>
                      <TD><span className="flex items-center gap-2 font-medium"><FileText className="h-4 w-4 text-ink-400" />{d.file_name}</span><p className="font-mono text-[11px] text-ink-400">{d.path}</p></TD>
                      <TD><Badge>{humanize(d.folder)}</Badge></TD>
                      <TD className="tabular text-ink-500">{(d.size_bytes / 1024).toFixed(1)} KB</TD>
                      <TD><Badge tone="slate">Synthetic sample</Badge></TD>
                      <TD className="text-right"><Button size="sm" variant="ghost" onClick={() => open(d.path.replace(/^data\//, ""))}><Eye className="h-3.5 w-3.5" />View</Button></TD>
                    </TR>
                  ))}
                </tbody>
              </Table>
            </>
          )}
        </Card>
      )}
      {view && <EvidenceViewer open onClose={() => setView(null)} evidence={view} />}
    </>
  );
}
