"use client";

import * as React from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Search, Globe, Database, ExternalLink, Mail, Phone, CheckCircle2, AlertTriangle, XCircle } from "lucide-react";
import { api, ApiError } from "@/lib/api/client";
import { useApi } from "@/lib/api/hooks";
import type { AgentRunResult, VendorDiscoveryOutput } from "@/lib/api/types";
import { toRequirement, emptyDraft, KNOWN_PARAMS } from "@/lib/requirement";
import { useWorkspace } from "@/lib/workspace";
import { Card, CardHeader, CardBody } from "@/components/ui/card";
import { Button, ButtonLink } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Field, Input, Select } from "@/components/ui/form";
import { Tabs } from "@/components/ui/tabs";
import { Table, THead, TH, TR, TD } from "@/components/ui/table";
import { Callout, EmptyState, SkeletonRows } from "@/components/ui/misc";
import { PageHeader, AgentRunStrip } from "@/components/app/page";
import { EvidenceList } from "@/components/app/evidence";
import { VendorRoleBadge, VerificationBadge, Unavailable } from "@/components/app/vendor-bits";
import { humanize } from "@/lib/utils";

function Inner() {
  const sp = useSearchParams();
  const [tab, setTab] = React.useState<"online" | "database">("online");
  return (
    <>
      <PageHeader
        title="Vendor Discovery"
        description="Find manufacturers, suppliers and equivalent products. Every result shows where it came from."
      />
      <Tabs
        className="mb-6"
        value={tab}
        onChange={setTab}
        tabs={[
          { value: "online", label: <span className="flex items-center gap-1.5"><Globe className="h-4 w-4" />Agent discovery</span> },
          { value: "database", label: <span className="flex items-center gap-1.5"><Database className="h-4 w-4" />Existing vendor database</span> },
        ]}
      />
      {tab === "online" ? <AgentDiscovery initialQ={sp.get("q") ?? ""} /> : <VendorDatabase />}
    </>
  );
}

function AgentDiscovery({ initialQ }: { initialQ: string }) {
  const { data: ws } = useWorkspace();
  const [f, setF] = React.useState({ product: initialQ, category: initialQ, manufacturer: "", location: "", unavailable: "", mode: "online" as "online" | "offline" });
  const [specs, setSpecs] = React.useState<Record<string, string>>({});
  const [loading, setLoading] = React.useState(false);
  const [err, setErr] = React.useState<string | null>(null);
  const [res, setRes] = React.useState<AgentRunResult<VendorDiscoveryOutput> | null>(null);

  const run = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setErr(null);
    const d = emptyDraft("ADHOC");
    d.product = f.product || f.category;
    d.category = f.category || f.product;
    d.quantity = "1";
    d.specs = Object.entries(specs).filter(([, v]) => v).map(([key, value]) => {
      const k = KNOWN_PARAMS.find((x) => x.key === key)!;
      return { key, label: k.label, value, unit: k.unit ?? "", rule: k.rule, mandatory: true };
    });
    try {
      const r = await api.discovery({ requirement: toRequirement(d, "ADHOC-SEARCH"), mode: f.mode, unavailable_model: f.unavailable || null });
      setRes(r);
    } catch (e) {
      setErr(e instanceof ApiError && e.kind === "network" ? "The agent API is unreachable. Start the backend to run discovery." : (e as Error).message);
    } finally {
      setLoading(false);
    }
  };

  const out = res?.result;
  const loc = f.location.toLowerCase();
  const man = f.manufacturer.toLowerCase();
  const vendors = (out?.vendors ?? []).filter((v) => (!loc || (v.location ?? "").toLowerCase().includes(loc)));
  const matches = (out?.product_matches ?? []).filter((m) => !man || (m.product.manufacturer ?? "").toLowerCase().includes(man));

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader title="Search suppliers & products" description="Runs the Vendor & Product Discovery Agent on the private API." />
        <CardBody>
          <form onSubmit={run} className="space-y-4">
            <div className="grid gap-4 md:grid-cols-4">
              <Field label="Product name"><Input value={f.product} onChange={(e) => setF({ ...f, product: e.target.value })} placeholder="e.g. MCCB" required /></Field>
              <Field label="Product category"><Input value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })} placeholder="e.g. electrical switch" /></Field>
              <Field label="Manufacturer"><Input value={f.manufacturer} onChange={(e) => setF({ ...f, manufacturer: e.target.value })} placeholder="Any" /></Field>
              <Field label="Location"><Input value={f.location} onChange={(e) => setF({ ...f, location: e.target.value })} placeholder="Any" /></Field>
            </div>
            <div className="grid gap-4 md:grid-cols-5">
              {KNOWN_PARAMS.map((k) => (
                <Field key={k.key} label={`${k.label}${k.unit ? ` (${k.unit})` : ""}`} hint={k.rule === "min" ? "minimum" : undefined}>
                  <Input value={specs[k.key] ?? ""} onChange={(e) => setSpecs({ ...specs, [k.key]: e.target.value })} />
                </Field>
              ))}
              <Field label="Unavailable model (find equivalents)"><Input value={f.unavailable} onChange={(e) => setF({ ...f, unavailable: e.target.value })} placeholder="Model no." /></Field>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2 text-[13px]">
                <span className="text-ink-500">Source:</span>
                <Select className="h-8 w-64" value={f.mode} onChange={(e) => setF({ ...f, mode: e.target.value as "online" })}>
                  <option value="online">Live online + local database</option>
                  <option value="offline">Local database only (offline)</option>
                </Select>
              </div>
              <Button type="submit" loading={loading}><Search className="h-4 w-4" /> Discover</Button>
            </div>
          </form>
        </CardBody>
      </Card>

      {err && <Callout tone="warning" title="Discovery could not run">{err}</Callout>}
      {loading && <Card><SkeletonRows rows={5} /></Card>}

      {res && out && !loading && (
        <>
          <AgentRunStrip run={res} label="Vendor & Product Discovery Agent" />
          <Callout tone={out.search_mode === "offline" ? "info" : "warning"} title={`Search mode: ${out.search_mode}`}>
            <ul className="list-disc pl-4">
              {out.limitations.map((l, i) => <li key={i}>{l}</li>)}
              {f.mode === "online" && out.search_mode === "offline" && (
                <li>Live online discovery is <b>not connected</b> in this deployment (private mode). No public web pages were searched, so no public prices are shown.</li>
              )}
            </ul>
          </Callout>

          <Card>
            <CardHeader title="Suppliers" description={`${vendors.length} result(s). Results come only from records with a cited source.`} />
            {vendors.length === 0 ? (
              <EmptyState title="No suppliers found" body={out.missing_information.join(" · ") || "Try a broader category."} />
            ) : (
              <Table>
                <THead><tr><TH>Company</TH><TH>Type</TH><TH>Location</TH><TH>Products & specs</TH><TH>Public price</TH><TH>Contact</TH><TH>Verification</TH><TH>Source</TH></tr></THead>
                <tbody>
                  {vendors.map((v) => {
                    const prods = out.products.filter((p) => p.vendor_id === v.vendor_id);
                    const known = ws.rfqs.some((r) => r.vendors.some((x) => x.vendorId === v.vendor_id));
                    return (
                      <TR key={v.vendor_id}>
                        <TD className="min-w-[180px]">
                          <Link href={`/app/vendors/${v.vendor_id}`} className="font-medium hover:text-brand-600">{v.company_name}</Link>
                          {v.website ? <a href={v.website} target="_blank" rel="noreferrer" className="mt-0.5 flex items-center gap-1 text-[12px] text-ink-500 hover:text-brand-600">{v.website.replace(/^https?:\/\//, "")}<ExternalLink className="h-3 w-3" /></a> : <Unavailable>No website</Unavailable>}
                          {known && <Badge className="mt-1">Previous transactions</Badge>}
                        </TD>
                        <TD><VendorRoleBadge role={v.role} /></TD>
                        <TD className="text-ink-500">{v.location ?? <Unavailable />}</TD>
                        <TD className="min-w-[220px]">
                          {prods.length === 0 ? <Unavailable>No products listed</Unavailable> : prods.map((p) => (
                            <div key={p.product_id} className="mb-1 text-[12.5px]">
                              <span className="font-medium">{p.model_number}</span> <span className="text-ink-500">· {p.manufacturer}</span>
                              <p className="text-ink-400">{Object.entries(p.specifications).map(([k, val]) => `${humanize(k)} ${val}`).join(" · ")}</p>
                            </div>
                          ))}
                        </TD>
                        <TD><Unavailable>Not available</Unavailable></TD>
                        <TD className="text-[12.5px]">
                          {v.contact_email ? <p className="flex items-center gap-1"><Mail className="h-3 w-3 text-ink-400" />{v.contact_email}</p> : <Unavailable />}
                          {v.contact_phone && <p className="flex items-center gap-1"><Phone className="h-3 w-3 text-ink-400" />{v.contact_phone}</p>}
                        </TD>
                        <TD><VerificationBadge s={v.verification_status} /></TD>
                        <TD><EvidenceList items={v.sources} max={1} /></TD>
                      </TR>
                    );
                  })}
                </tbody>
              </Table>
            )}
          </Card>

          <Card>
            <CardHeader title="Product equivalence" description="Why each product matches or falls short of the requested parameters." />
            {matches.length === 0 ? (
              <EmptyState title="No product matches" body="Add technical parameters above to evaluate equivalents." />
            ) : (
              <Table>
                <THead><tr><TH>Product</TH><TH>Manufacturer</TH><TH>Match</TH><TH>Matched</TH><TH>Shortfalls</TH><TH>Explanation</TH><TH>Source</TH></tr></THead>
                <tbody>
                  {matches.map((m, i) => (
                    <TR key={i}>
                      <TD><span className="font-medium">{m.product.model_number}</span><p className="text-[12px] text-ink-500">{m.product.product_name}</p></TD>
                      <TD>{m.product.manufacturer ?? <Unavailable />}</TD>
                      <TD>
                        {m.match_level === "EQUIVALENT" ? <Badge tone="green"><CheckCircle2 className="h-3 w-3" />Equivalent</Badge>
                          : m.match_level === "PARTIAL" ? <Badge tone="amber"><AlertTriangle className="h-3 w-3" />Partial</Badge>
                          : m.match_level === "UNSUITABLE" ? <Badge tone="red"><XCircle className="h-3 w-3" />Unsuitable</Badge>
                          : <Badge tone="slate">Unknown</Badge>}
                      </TD>
                      <TD className="text-[12.5px]">{m.matched_parameters.map(humanize).join(", ") || "—"}</TD>
                      <TD className="text-[12.5px] text-red-600">{m.shortfalls.join("; ") || <span className="text-ink-400">None</span>}</TD>
                      <TD className="max-w-[320px] text-[12.5px] text-ink-700">{m.explanation}</TD>
                      <TD><EvidenceList items={[...m.evidence, ...m.product.sources]} max={1} /></TD>
                    </TR>
                  ))}
                </tbody>
              </Table>
            )}
          </Card>
        </>
      )}
      {!res && !loading && !err && (
        <Card><EmptyState icon={<Search className="h-5 w-5" />} title="Search to discover vendors" body="Try product “MCCB”, category “electrical switch”, breaking capacity 25." /></Card>
      )}
    </div>
  );
}

function VendorDatabase() {
  const { data: ws } = useWorkspace();
  const { data, loading, error, reload } = useApi(() => api.vendors(), []);
  const [f, setF] = React.useState({ q: "", category: "", location: "", role: "", verification: "", tx: "" });
  if (loading) return <Card><SkeletonRows rows={5} /></Card>;
  if (error)
    return <Callout tone="warning" title="Vendor database unavailable" action={<Button size="sm" variant="outline" onClick={reload}>Retry</Button>}>{error.kind === "network" ? "The API is unreachable. Start the backend to search the local vendor database." : error.message}</Callout>;
  const all = data?.vendors ?? [];
  const cats = Array.from(new Set(all.flatMap((v) => v.categories))).sort();
  const hasTx = (id: string) => ws.rfqs.some((r) => r.vendors.some((v) => v.vendorId === id)) || ws.purchaseOrders.some((p) => p.vendorId === id);
  const rows = all.filter((v) =>
    (!f.q || (v.company_name + v.categories.join(" ")).toLowerCase().includes(f.q.toLowerCase())) &&
    (!f.category || v.categories.includes(f.category)) &&
    (!f.location || (v.location ?? "").toLowerCase().includes(f.location.toLowerCase())) &&
    (!f.role || v.role === f.role) &&
    (!f.verification || (f.verification === "verified" ? v.documents.some((d) => d.status === "VERIFIED") : !v.documents.some((d) => d.status === "VERIFIED"))) &&
    (!f.tx || (f.tx === "yes" ? hasTx(v.vendor_id) : !hasTx(v.vendor_id))),
  );
  return (
    <Card>
      <CardHeader title="Registered vendors" description={`${data?.dataset} · ${data?.limitations.join(" ")}`} />
      <div className="flex flex-wrap gap-2 border-b border-line px-5 py-3">
        <Input className="h-8 w-56" placeholder="Search…" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} />
        <Select className="h-8 w-48" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })}><option value="">All categories</option>{cats.map((c) => <option key={c}>{c}</option>)}</Select>
        <Input className="h-8 w-40" placeholder="Location" value={f.location} onChange={(e) => setF({ ...f, location: e.target.value })} />
        <Select className="h-8 w-48" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}><option value="">Manufacturer / distributor</option><option value="manufacturer">Manufacturer</option><option value="distributor">Distributor</option><option value="both">Both</option></Select>
        <Select className="h-8 w-44" value={f.verification} onChange={(e) => setF({ ...f, verification: e.target.value })}><option value="">Any verification</option><option value="verified">Has verified documents</option><option value="unverified">No verified documents</option></Select>
        <Select className="h-8 w-48" value={f.tx} onChange={(e) => setF({ ...f, tx: e.target.value })}><option value="">Any transaction history</option><option value="yes">Previous transactions</option><option value="no">No transactions</option></Select>
      </div>
      {rows.length === 0 ? <EmptyState title="No vendors match these filters" /> : (
        <Table>
          <THead><tr><TH>Vendor</TH><TH>Type</TH><TH>Categories</TH><TH>Location</TH><TH>Certifications (claimed)</TH><TH>Verified docs</TH><TH>History</TH></tr></THead>
          <tbody>
            {rows.map((v) => (
              <TR key={v.vendor_id}>
                <TD><Link href={`/app/vendors/${v.vendor_id}`} className="font-medium hover:text-brand-600">{v.company_name}</Link><p className="font-mono text-[11.5px] text-ink-400">{v.vendor_id}</p></TD>
                <TD><VendorRoleBadge role={v.role} /></TD>
                <TD className="text-[12.5px] text-ink-500">{v.categories.join(", ")}</TD>
                <TD className="text-ink-500">{v.location}</TD>
                <TD className="text-[12.5px]">{v.certifications.join(", ") || <Unavailable>None listed</Unavailable>}</TD>
                <TD className="tabular">{v.documents.filter((d) => d.status === "VERIFIED").length}/{v.documents.length}</TD>
                <TD>{hasTx(v.vendor_id) ? <Badge tone="blue">Transactions</Badge> : <span className="text-[12px] text-ink-400">None</span>}</TD>
              </TR>
            ))}
          </tbody>
        </Table>
      )}
      <p className="border-t border-line px-5 py-3 text-[12px] text-ink-400">
        The local database stores vendor profiles, quotations, certifications and history so the platform works offline and avoids repeat searches. It does not replace live discovery.{" "}
        <ButtonLink href="/app/vendors" variant="ghost" size="sm">Open Vendor Management</ButtonLink>
      </p>
    </Card>
  );
}

export default function DiscoveryPage() {
  return <React.Suspense><Inner /></React.Suspense>;
}

