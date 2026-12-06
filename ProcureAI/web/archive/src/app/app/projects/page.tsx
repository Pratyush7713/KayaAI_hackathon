"use client";

import * as React from "react";
import Link from "next/link";
import { MapPin, CalendarDays, User, LayoutGrid, List, Search } from "lucide-react";
import { useWorkspace } from "@/lib/workspace";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Input, Select } from "@/components/ui/form";
import { Segmented } from "@/components/ui/tabs";
import { Table, THead, TH, TR, TD } from "@/components/ui/table";
import { Progress, EmptyState } from "@/components/ui/misc";
import { PageHeader, DemoNote } from "@/components/app/page";
import { formatCompact, formatDate } from "@/lib/utils";

export default function ProjectsPage() {
  const { data } = useWorkspace();
  const [view, setView] = React.useState<"cards" | "table">("cards");
  const [q, setQ] = React.useState("");
  const [status, setStatus] = React.useState("");
  const list = data.projects.filter(
    (p) => (!q || (p.name + p.id + p.location).toLowerCase().includes(q.toLowerCase())) && (!status || p.status === status),
  );
  const reqs = (id: string) => data.requests.filter((r) => r.projectId === id);
  const timeline = (s: string, e: string) => {
    const a = new Date(s).getTime(), b = new Date(e).getTime();
    return Math.round(((Date.now() - a) / (b - a)) * 100);
  };

  return (
    <>
      <PageHeader title="Projects" description="Construction and infrastructure projects with their procurement packages." />
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div className="relative w-full max-w-xs">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-ink-400" />
          <Input className="pl-9" placeholder="Search projects…" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <Select className="w-40" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">All statuses</option>
          {["Planning", "Active", "On Hold", "Completed"].map((s) => <option key={s}>{s}</option>)}
        </Select>
        <div className="ml-auto">
          <Segmented value={view} onChange={setView} options={[{ value: "cards", label: <LayoutGrid className="h-4 w-4" /> }, { value: "table", label: <List className="h-4 w-4" /> }]} />
        </div>
      </div>

      {list.length === 0 ? (
        <Card><EmptyState title="No projects match your filters" /></Card>
      ) : view === "cards" ? (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {list.map((p) => {
            const r = reqs(p.id);
            const t = Math.max(0, Math.min(100, timeline(p.start, p.end)));
            return (
              <Link key={p.id} href={`/app/projects/${p.id}`}>
                <Card className="h-full p-5 transition hover:border-line-strong hover:shadow-[var(--shadow-pop)]">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <p className="font-mono text-[11.5px] text-ink-400">{p.id}</p>
                      <h3 className="mt-0.5 font-semibold text-ink-950">{p.name}</h3>
                    </div>
                    <Badge tone={p.status === "Active" ? "green" : p.status === "Planning" ? "blue" : "slate"} dot>{p.status}</Badge>
                  </div>
                  <p className="mt-2 line-clamp-2 text-[13px] text-ink-500">{p.description}</p>
                  <div className="mt-4 space-y-1.5 text-[12.5px] text-ink-500">
                    <p className="flex items-center gap-2"><MapPin className="h-3.5 w-3.5" />{p.location}</p>
                    <p className="flex items-center gap-2"><User className="h-3.5 w-3.5" />{p.manager}</p>
                    <p className="flex items-center gap-2"><CalendarDays className="h-3.5 w-3.5" />{formatDate(p.start)} → {formatDate(p.end)}</p>
                  </div>
                  <div className="mt-4">
                    <div className="mb-1 flex justify-between text-[11.5px] text-ink-400"><span>Schedule elapsed</span><span className="tabular">{t}%</span></div>
                    <Progress value={t} />
                  </div>
                  <div className="mt-4 flex items-center justify-between border-t border-line pt-3 text-[12.5px]">
                    <span className="text-ink-500">Budget <b className="font-semibold text-ink-900 tabular">{formatCompact(p.budget)}</b></span>
                    <span className="text-ink-500"><b className="font-semibold text-ink-900">{r.length}</b> procurement requests</span>
                  </div>
                </Card>
              </Link>
            );
          })}
        </div>
      ) : (
        <Card>
          <Table>
            <THead><tr><TH>Project</TH><TH>Location</TH><TH>Manager</TH><TH>Start</TH><TH>Completion</TH><TH className="text-right">Budget</TH><TH>Status</TH><TH className="text-right">Requests</TH></tr></THead>
            <tbody>
              {list.map((p) => (
                <TR key={p.id}>
                  <TD><Link href={`/app/projects/${p.id}`} className="font-medium hover:text-brand-600">{p.name}</Link><p className="font-mono text-[11.5px] text-ink-400">{p.id}</p></TD>
                  <TD className="text-ink-500">{p.location}</TD>
                  <TD>{p.manager}</TD>
                  <TD className="whitespace-nowrap">{formatDate(p.start)}</TD>
                  <TD className="whitespace-nowrap">{formatDate(p.end)}</TD>
                  <TD className="text-right tabular">{formatCompact(p.budget)}</TD>
                  <TD><Badge tone={p.status === "Active" ? "green" : "blue"} dot>{p.status}</Badge></TD>
                  <TD className="text-right tabular">{reqs(p.id).length}</TD>
                </TR>
              ))}
            </tbody>
          </Table>
        </Card>
      )}
      <DemoNote />
    </>
  );
}
