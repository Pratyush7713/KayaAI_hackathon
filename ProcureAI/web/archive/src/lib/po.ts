import type { Tone } from "@/components/ui/badge";
import { addDays } from "./utils";
import type { PurchaseOrder, Delivery } from "./demo/seed";

export const poTone: Record<PurchaseOrder["status"], Tone> = { draft: "slate", pending_approval: "amber", approved: "blue", issued: "green", cancelled: "red" };

export const poTotal = (p: PurchaseOrder) => {
  const sub = p.unitPrice * p.quantity;
  const tax = (sub * p.taxRatePct) / 100;
  return { sub, tax, total: sub + tax + p.freight };
};

export function deliveryFlags(d: Delivery) {
  const late = new Date(d.expectedArrival) > new Date(d.requiredOnSite);
  const slipped = d.expectedArrival !== d.originalExpectedArrival;
  return { late, slipped, partial: d.receivedQty > 0 && d.receivedQty < d.orderedQty, damaged: d.damagedQty > 0 };
}


/** Delivery record started when a PO is issued (used by the PO page and the Copilot). */
export function buildDelivery(p: PurchaseOrder): Delivery {
  const now = new Date().toISOString();
  return {
    id: `DLV-${p.id.split("-").pop()}`, poId: p.id, projectId: p.projectId, vendorId: p.vendorId, vendorName: p.vendorName, product: p.product,
    orderedQty: p.quantity, receivedQty: 0, damagedQty: 0, requiredOnSite: p.expectedDelivery, expectedArrival: p.expectedDelivery, originalExpectedArrival: p.expectedDelivery,
    events: [
      { key: "order_confirmed", label: "Order confirmed", planned: addDays(now, 2).slice(0, 10) },
      { key: "manufacturing", label: "Manufacturing", planned: addDays(p.expectedDelivery, -6).slice(0, 10) },
      { key: "dispatch", label: "Dispatch", planned: addDays(p.expectedDelivery, -4).slice(0, 10) },
      { key: "in_transit", label: "In transit", planned: addDays(p.expectedDelivery, -3).slice(0, 10) },
      { key: "arrived", label: "Arrived on site", planned: p.expectedDelivery },
      { key: "inspected", label: "Inspected & accepted", planned: addDays(p.expectedDelivery, 2).slice(0, 10) },
    ],
    issues: [], updatedAt: now, demo: false,
  };
}
