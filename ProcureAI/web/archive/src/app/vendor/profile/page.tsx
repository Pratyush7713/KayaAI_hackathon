"use client";

import * as React from "react";
import { useAuth } from "@/lib/auth";
import { api } from "@/lib/api/client";
import { useApi } from "@/lib/api/hooks";
import { useLocal } from "@/lib/use-local";
import { Card, CardHeader, CardBody } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Field, Input, Textarea } from "@/components/ui/form";
import { Callout, KV, SkeletonRows } from "@/components/ui/misc";
import { PageHeader } from "@/components/app/page";
import { SourceTag } from "@/components/app/status";
import { VendorRoleBadge } from "@/components/app/vendor-bits";
import { useToast } from "@/components/ui/toast";
import { formatDate } from "@/lib/utils";

export default function VendorProfile() {
  const { user } = useAuth();
  const toast = useToast();
  const vid = user?.vendor_id;
  const rec = useApi(() => (vid ? api.vendor(vid) : Promise.reject(new Error("unlinked"))), [vid]);
  const [edit, setEdit] = useLocal(`kivi.vendorprofile.${user?.id}`, { email: "", phone: "", address: "", website: "", gst: "", about: "", submittedAt: "" });
  const [f, setF] = React.useState(edit);
  React.useEffect(() => setF(edit), [edit]);

  return (
    <>
      <PageHeader title="Company profile" description="Information procurement teams see about your company." />
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title="Record held by the buyer" action={<SourceTag kind="local_db" />} />
          {!vid ? <Callout tone="warning" className="m-5">Your account isn&apos;t linked to a vendor record yet. Submit your details on the right; procurement will verify them.</Callout>
            : rec.loading ? <SkeletonRows rows={5} /> : rec.error ? <Callout tone="warning" className="m-5">Couldn&apos;t load your record (API unreachable).</Callout> : rec.data && (
              <CardBody className="divide-y divide-line py-2">
                <KV k="Company" v={rec.data.company_name} />
                <KV k="Vendor ID" v={<span className="font-mono">{rec.data.vendor_id}</span>} />
                <KV k="Type" v={<VendorRoleBadge role={rec.data.role} />} />
                <KV k="Location" v={rec.data.location} />
                <KV k="Website" v={rec.data.website} />
                <KV k="Contact email" v={rec.data.contact_email} />
                <KV k="Phone" v={rec.data.contact_phone} />
                <KV k="Categories" v={rec.data.categories.join(", ")} />
                <KV k="Certifications (claimed)" v={rec.data.certifications.join(", ") || "—"} />
              </CardBody>
            )}
        </Card>
        <Card>
          <CardHeader title="Submit updates" description="Changes are vendor-provided and must be verified by procurement before they replace the record." action={<SourceTag kind="vendor" />} />
          <CardBody className="space-y-4">
            {edit.submittedAt && <Callout tone="info">Update submitted {formatDate(edit.submittedAt, true)} – pending verification.</Callout>}
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Contact email"><Input value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field>
              <Field label="Phone"><Input value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} /></Field>
              <Field label="Website"><Input value={f.website} onChange={(e) => setF({ ...f, website: e.target.value })} /></Field>
              <Field label="GST / registration no."><Input value={f.gst} onChange={(e) => setF({ ...f, gst: e.target.value })} /></Field>
            </div>
            <Field label="Registered address"><Textarea value={f.address} onChange={(e) => setF({ ...f, address: e.target.value })} /></Field>
            <Field label="About the company"><Textarea value={f.about} onChange={(e) => setF({ ...f, about: e.target.value })} /></Field>
            <Button onClick={() => { setEdit({ ...f, submittedAt: new Date().toISOString() }); toast({ kind: "success", title: "Profile update submitted", body: "Pending verification by procurement." }); }}>Submit for verification</Button>
          </CardBody>
        </Card>
      </div>
    </>
  );
}
