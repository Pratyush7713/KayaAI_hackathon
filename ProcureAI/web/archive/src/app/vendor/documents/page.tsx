"use client";

import * as React from "react";
import { Upload } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { api } from "@/lib/api/client";
import { useApi } from "@/lib/api/hooks";
import type { QualificationStatus } from "@/lib/api/types";
import { useLocal } from "@/lib/use-local";
import { Card, CardHeader } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Select } from "@/components/ui/form";
import { EmptyState, SkeletonRows } from "@/components/ui/misc";
import { Table, THead, TH, TR, TD } from "@/components/ui/table";
import { PageHeader } from "@/components/app/page";
import { EvidenceChip } from "@/components/app/evidence";
import { QualBadge } from "@/components/app/status";
import { useToast } from "@/components/ui/toast";
import { formatDate, humanize } from "@/lib/utils";

interface Up { name: string; type: string; at: string; status: "parsed" | "failed" | "stored_locally"; documentId?: string }

export default function VendorDocuments() {
  const { user } = useAuth();
  const toast = useToast();
  const vid = user?.vendor_id;
  const rec = useApi(() => (vid ? api.vendor(vid) : Promise.reject(new Error("unlinked"))), [vid]);
  const [ups, setUps] = useLocal<Up[]>(`kivi.vendordocs.${user?.id}`, []);
  const [type, setType] = React.useState("certification");
  const [busy, setBusy] = React.useState(false);
  const ref = React.useRef<HTMLInputElement>(null);

  const upload = async (file?: File) => {
    if (!file) return;
    setBusy(true);
    try {
      const r = await api.upload(file);
      setUps([{ name: file.name, type, at: new Date().toISOString(), status: r.status, documentId: r.document_id }, ...ups]);
      toast({ kind: "success", title: "Document uploaded", body: "Pending verification by the procurement team." });
    } catch {
      toast({ kind: "error", title: "Upload failed", body: "The buyer's document service is unreachable. Try again later." });
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <PageHeader title="Documents & certifications" description="Registration, certifications, safety and financial documents."
        actions={<><Select className="w-44" value={type} onChange={(e) => setType(e.target.value)}>{["registration", "certification", "safety", "financial", "experience", "datasheet"].map((t) => <option key={t} value={t}>{humanize(t)}</option>)}</Select><input ref={ref} type="file" hidden accept=".pdf,.docx,.txt" onChange={(e) => { upload(e.target.files?.[0]); e.target.value = ""; }} /><Button loading={busy} onClick={() => ref.current?.click()}><Upload className="h-4 w-4" /> Upload</Button></>} />
      <div className="space-y-6">
        {ups.length > 0 && (
          <Card>
            <CardHeader title="Your recent uploads" />
            <Table><THead><tr><TH>File</TH><TH>Type</TH><TH>Uploaded</TH><TH>Status</TH></tr></THead>
              <tbody>{ups.map((u, i) => <TR key={i}><TD>{u.name}</TD><TD><Badge>{humanize(u.type)}</Badge></TD><TD>{formatDate(u.at, true)}</TD><TD><Badge tone="amber">Pending verification</Badge></TD></TR>)}</tbody>
            </Table>
          </Card>
        )}
        <Card>
          <CardHeader title="Documents on file with the buyer" />
          {rec.loading && vid ? <SkeletonRows /> : !(rec.data?.documents.length) ? <EmptyState title="No documents on file" body="Upload your certificate of incorporation and product certifications." /> : (
            <Table><THead><tr><TH>Type</TH><TH>Document</TH><TH>Issuer</TH><TH>Status</TH><TH>File</TH></tr></THead>
              <tbody>{rec.data.documents.map((d) => (
                <TR key={d.doc_id}><TD><Badge>{humanize(d.doc_type)}</Badge></TD><TD>{d.title}</TD><TD>{d.issuer ?? "—"}</TD><TD><QualBadge s={d.status as QualificationStatus} /></TD>
                  <TD><EvidenceChip e={{ evidence_id: d.doc_id, source_type: "document", file_name: d.source_file, page: d.page ?? null, excerpt: d.excerpt ?? null }} /></TD></TR>
              ))}</tbody>
            </Table>
          )}
        </Card>
      </div>
    </>
  );
}
