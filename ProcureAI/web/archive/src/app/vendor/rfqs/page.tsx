"use client";

import Link from "next/link";
import { useVendorScope } from "@/lib/vendor-scope";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { EmptyState } from "@/components/ui/misc";
import { Table, THead, TH, TR, TD } from "@/components/ui/table";
import { PageHeader } from "@/components/app/page";
import { formatDate, humanize } from "@/lib/utils";

export default function VendorRfqs() {
  const s = useVendorScope();
  return (
    <>
      <PageHeader title="Received RFQs" description="Requests for quotation addressed to your company." />
      <Card>
        {s.rfqs.length === 0 ? <EmptyState title="No RFQs received yet" /> : (
          <Table>
            <THead><tr><TH>RFQ</TH><TH>Product</TH><TH className="text-right">Qty</TH><TH>Deadline</TH><TH>Your status</TH></tr></THead>
            <tbody>{s.rfqs.map((r) => {
              const q = s.quotations.find((x) => x.rfqId === r.id && x.status !== "superseded");
              const mine = r.vendors.find((v) => v.vendorId === s.vendorId);
              const st = q ? q.status : mine?.status === "responded" ? "submitted" : ["closed", "cancelled"].includes(r.status) ? r.status : "awaiting_quotation";
              return (
                <TR key={r.id}>
                  <TD><Link href={`/vendor/rfqs/${r.id}`} className="font-mono text-[12.5px] font-medium hover:text-brand-600">{r.id}</Link></TD>
                  <TD>{r.product}</TD><TD className="text-right tabular">{r.quantity} {r.unit}</TD><TD>{formatDate(r.deadline)}</TD>
                  <TD><Badge tone={st === "submitted" ? "green" : st === "revision_requested" ? "amber" : st === "awaiting_quotation" ? "blue" : "slate"} dot>{humanize(st)}</Badge></TD>
                </TR>
              );
            })}</tbody>
          </Table>
        )}
      </Card>
    </>
  );
}
