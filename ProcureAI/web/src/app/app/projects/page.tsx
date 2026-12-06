"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { Plus } from "lucide-react";
import { useLive, useLiveQuery } from "@/lib/live";
import { kaya, inrShort, type Project } from "@/lib/kaya";
import { PageHeader } from "@/components/app/page-header";
import { Segmented } from "@/components/ui/tabs";
import { Button } from "@/components/ui/button";
import { Callout, SkeletonRows } from "@/components/ui/misc";
import { ProjectTile } from "@/components/kaya/projects";
import { EDITOR_ROLES, NewProjectDialog } from "@/components/kaya/project-form";

type Filter = "Active" | "Running" | "Planned" | "On hold" | "Completed" | "All";

export default function Projects() {
  const { actor, refresh } = useLive();
  const router = useRouter();
  const { data, error } = useLiveQuery(() => kaya.projects());
  const [f, setF] = React.useState<Filter>("Active");
  const [adding, setAdding] = React.useState(false);
  if (error) return <Callout tone="danger">{error}</Callout>;
  if (!data) return <SkeletonRows rows={6} />;
  const isActive = (p: Project) => p.status === "Running" || p.status === "Planned";
  const show = data.filter((p: Project) => (f === "All" ? true : f === "Active" ? isActive(p) : p.status === f));
  const active = data.filter(isActive);
  const held = data.filter((p) => p.status === "On hold").length;
  const canEdit = !!actor && EDITOR_ROLES.includes(actor.role);
  return (
    <div>
      <PageHeader
        title="Projects"
        description={`${active.length} running or planned sites${held ? ` · ${held} on hold` : ""} · ${inrShort(active.reduce((s, p) => s + p.budget_inr, 0))} total budget. Deliveries for a project go to its site address.`}
        actions={<div className="flex flex-wrap items-center gap-2">
          <Segmented<Filter> value={f} onChange={setF} options={(["Active", "Running", "Planned", "On hold", "Completed", "All"] as Filter[]).map((x) => ({ value: x, label: x }))} />
          {canEdit && <Button onClick={() => setAdding(true)}><Plus className="h-4 w-4" /> New project</Button>}
        </div>}
      />
      {show.length === 0 && <Callout tone="info">No {f === "All" ? "" : f.toLowerCase()} projects.</Callout>}
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {show.map((p) => <ProjectTile key={p.id} p={p} />)}
      </div>
      <NewProjectDialog open={adding} onClose={() => setAdding(false)}
        onCreated={async (p) => { setAdding(false); await refresh(); router.push(`/app/projects/${p.id}`); }} />
    </div>
  );
}
