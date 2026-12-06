"use client";

import Link from "next/link";
import { useWorkspace } from "@/lib/workspace";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Table, THead, TH, TR, TD } from "@/components/ui/table";
import { EmptyState } from "@/components/ui/misc";
import { PageHeader, DemoNote } from "@/components/app/page";
import { formatDate, formatMoney, humanize } from "@/lib/utils";
import { poTone, poTotal } from "@/lib/po";

export default function PurchaseOrdersPage() {
  const { data } = useWorkspace();
  return (
    <>
      <PageHeader title="Purchase Orders" description="PO drafts are generated from approved recommendations and must be approved before issuance." />
      <Card>
        {data.purchaseOrders.length === 0 ? <EmptyState title="No purchase orders yet" body="Approve a vendor on the Recommendations page to draft a PO." /> : (
          <Table>
            <THead><tr><TH>PO number</TH><TH>Project</TH><TH>Vendor</TH><TH>Product</TH><TH className="text-right">Qty</TH><TH className="text-right">Total</TH><TH>Expected delivery</TH><TH>Status</TH></tr></THead>
            <tbody>
              {data.purchaseOrders.map((p) => (
                <TR key={p.id}>
                  <TD><Link href={`/app/purchase-orders/${p.id}`} className="font-mono text-[12.5px] font-medium hover:text-brand-600">{p.id}</Link></TD>
                  <TD className="max-w-[180px] truncate text-ink-500">{data.projects.find((x) => x.id === p.projectId)?.name}</TD>
                  <TD>{p.vendorName}</TD>
                  <TD className="max-w-[200px] truncate">{p.product}</TD>
                  <TD className="text-right tabular">{p.quantity} {p.unit}</TD>
                  <TD className="text-right tabular">{formatMoney(poTotal(p).total)}</TD>
                  <TD>{formatDate(p.expectedDelivery)}</TD>
                  <TD><Badge tone={poTone[p.status]} dot>{humanize(p.status)}</Badge></TD>
                </TR>
              ))}
            </tbody>
          </Table>
        )}
      </Card>
      <DemoNote />
    </>
  );
}
