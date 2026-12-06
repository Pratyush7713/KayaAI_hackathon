"use client";

import * as React from "react";
import { CheckCircle2, XCircle, HelpCircle, UserCheck } from "lucide-react";
import { usePipeline } from "@/lib/api/hooks";
import type { VendorComplianceReport, ComplianceStatus } from "@/lib/api/types";
import { useWorkspace } from "@/lib/workspace";
import { useAuth } from "@/lib/auth";
import { can, type Role } from "@/lib/roles";
import { Card, CardHeader } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Table, THead, TH, TR, TD } from "@/components/ui/table";
import { Callout } from "@/components/ui/misc";
import { Dialog } from "@/components/ui/dialog";
import { Field, Textarea } from "@/components/ui/form";
import { PageHeader, PipelineGate, AgentRunStrip, RunAgainButton } from "@/components/app/page";
import { EvidenceList } from "@/components/app/evidence";
import { ComplianceBadge } from "@/components/app/status";
import { useToast } from "@/components/ui/toast";
import { cn, humanize, formatDate } from "@/lib/utils";

const val = (v: unknown, u?: string | null) => (v === null || v === undefined ? null : `${v}${u ? ` ${u}` : ""}`);
const ruleText = (r: string) => (r === "min" ? "≥ " : r === "max" ? "≤ " : "");

/** Overall vendor status: deviations on optional params only → Partially compliant. */
function overall(r: VendorComplianceReport): { s: ComplianceStatus; partial?: boolean } {
  const dev = r.parameters.filter((p) => p.status === "DEVIATION");
  if (dev.length && dev.every((p) => !p.mandatory)) return { s: "DEVIATION", partial: true };
  return { s: r.overall_status };
}

function Content() {
  const { data } = usePipeline();
  const { data: ws, decide } = useWorkspace();
  const { user } = useAuth();
  const toast = useToast();
  const run = data!.steps.technical_compliance;
  const reports = run.result.reports;
  const [sel, setSel] = React.useState(reports[0]?.vendor_id);
  const [dlg, setDlg] = React.useState<null | "approved" | "rejected">(null);
  const [note, setNote] = React.useState("");
  const r = reports.find((x) => x.vendor_id === sel) ?? reports[0];
  const params = Array.from(new Set(reports.flatMap((x) => x.parameters.map((p) => p.parameter))));
  const approval = ws.approvals.find((a) => a.type === "technical_assessment" && a.subjectId === data!.requirement_id);

  const icon = (s?: ComplianceStatus) =>
    s === "COMPLIANT" ? <CheckCircle2 className="mx-auto h-4 w-4 text-emerald-600" /> : s === "DEVIATION" ? <XCircle className="mx-auto h-4 w-4 text-red-600" /> : s ? <HelpCircle className="mx-auto h-4 w-4 text-amber-600" /> : <span className="text-ink-300">—</span>;

  return (
    <>
      <AgentRunStrip run={run} label="Specification Compliance Agent" />
      <Callout tone="info" className="mb-5">{run.result.summary}</Callout>

      {/* matrix */}
      <Card className="mb-6">
        <CardHeader title="Compliance matrix" description="Every vendor against every specified parameter. Click a vendor to see the line-by-line evidence." />
        <Table>
          <THead>
            <tr>
              <TH>Vendor</TH><TH>Offered model</TH>
              {params.map((p) => <TH key={p} className="text-center">{humanize(p)}</TH>)}
              <TH>Overall</TH><TH>Eligible</TH>
            </tr>
          </THead>
          <tbody>
            {reports.map((x) => {
              const o = overall(x);
              return (
                <TR key={x.vendor_id} className={cn("cursor-pointer", sel === x.vendor_id && "bg-brand-50/50")} onClick={() => setSel(x.vendor_id)}>
                  <TD className="font-medium">{x.vendor_name}</TD>
                  <TD className="font-mono text-[12.5px]">{x.product_model ?? "—"}</TD>
                  {params.map((p) => <TD key={p} className="text-center">{icon(x.parameters.find((q) => q.parameter === p)?.status)}</TD>)}
                  <TD><ComplianceBadge s={o.s} partial={o.partial} /></TD>
                  <TD>{x.eligible ? <Badge tone="green">Yes</Badge> : <Badge tone="red">No</Badge>}</TD>
                </TR>
              );
            })}
          </tbody>
        </Table>
      </Card>

      {r && (
        <Card>
          <CardHeader
            title={`${r.vendor_name} — line-by-line`}
            description={`Offered model ${r.product_model ?? "not stated"}`}
            action={<ComplianceBadge {...(() => { const o = overall(r); return { s: o.s, partial: o.partial }; })()} />}
          />
          {r.mandatory_failures.length > 0 && <Callout tone="danger" className="mx-5 mt-4" title="Mandatory requirement not met">{r.mandatory_failures.map(humanize).join(", ")}. This vendor is not technically eligible.</Callout>}
          {r.missing_parameters.length > 0 && <Callout tone="warning" className="mx-5 mt-4" title="Information missing from submittal">{r.missing_parameters.map(humanize).join(", ")}: request the datasheet page that states these values.</Callout>}
          <Table className="mt-2">
            <THead><tr><TH>Requirement parameter</TH><TH>Required value</TH><TH>Vendor-provided value</TH><TH>Status</TH><TH>Evidence reference</TH><TH>Explanation</TH></tr></THead>
            <tbody>
              {r.parameters.map((p) => (
                <TR key={p.parameter}>
                  <TD className="font-medium">{humanize(p.parameter)}{!p.mandatory && <span className="ml-1 text-[11.5px] text-ink-400">(optional)</span>}</TD>
                  <TD className="tabular">{ruleText(p.comparison_rule)}{val(p.required_value, p.required_unit)}</TD>
                  <TD className={cn("tabular", p.status === "DEVIATION" && "font-semibold text-red-600")}>{val(p.offered_value, p.offered_unit) ?? <span className="italic text-ink-400">Not stated</span>}</TD>
                  <TD><ComplianceBadge s={p.status} /></TD>
                  <TD><EvidenceList items={p.evidence} /></TD>
                  <TD className="max-w-[300px] text-[12.5px] text-ink-700">{p.explanation}</TD>
                </TR>
              ))}
            </tbody>
          </Table>
        </Card>
      )}

      <Card className="mt-6">
        <CardHeader title="Technical sign-off" description="A technical reviewer confirms the agent's assessment before the award." icon={<UserCheck className="h-4 w-4" />} />
        <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
          {approval && approval.status !== "pending" ? (
            <p className="text-sm">
              <Badge tone={approval.status === "approved" ? "green" : "red"}>{humanize(approval.status)}</Badge>{" "}
              by {approval.decidedBy} on {formatDate(approval.decidedAt, true)}{approval.comment && <> · “{approval.comment}”</>}
            </p>
          ) : (
            <p className="text-sm text-ink-500">Pending technical review.</p>
          )}
          {can(user?.role as Role, "technical:approve") ? (
            <div className="flex gap-2">
              <Button variant="outline" onClick={() => setDlg("rejected")}>Reject assessment</Button>
              <Button onClick={() => setDlg("approved")}>Approve technical assessment</Button>
            </div>
          ) : <p className="text-[12.5px] text-ink-400">Only Technical Reviewers can sign off.</p>}
        </div>
      </Card>

      <Dialog open={!!dlg} onClose={() => setDlg(null)} title={dlg === "approved" ? "Approve technical assessment" : "Reject technical assessment"}
        footer={<><Button variant="outline" onClick={() => setDlg(null)}>Cancel</Button><Button variant={dlg === "rejected" ? "danger" : "primary"} disabled={dlg === "rejected" && !note.trim()} onClick={async () => {
          const res = await decide({ approvalId: approval?.id, subjectType: "technical_assessment", subjectId: data!.requirement_id, decision: dlg!, comment: note, agentRunIds: [run.run_id] });
          toast({ kind: "success", title: "Decision recorded", body: res.auditLogged ? "Written to the backend audit log." : "API offline – stored locally only." });
          setDlg(null); setNote("");
        }}>Confirm</Button></>}>
        <Field label={dlg === "rejected" ? "Reason (required)" : "Comment (optional)"}><Textarea value={note} onChange={(e) => setNote(e.target.value)} /></Field>
        <p className="mt-3 text-[12.5px] text-ink-500">Linked agent run: <span className="font-mono">{run.run_id}</span></p>
      </Dialog>
    </>
  );
}

export default function CompliancePage() {
  return (
    <>
      <PageHeader title="Technical Compliance" description="Project specification vs. vendor datasheets, checked parameter by parameter with page-level citations." actions={<RunAgainButton />} />
      <PipelineGate><Content /></PipelineGate>
    </>
  );
}
