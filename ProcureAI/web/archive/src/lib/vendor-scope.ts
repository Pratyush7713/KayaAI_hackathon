"use client";

import { useAuth } from "./auth";
import { useWorkspace } from "./workspace";

/** Everything a vendor user may see — strictly filtered to their own vendor_id. */
export function useVendorScope() {
  const { user } = useAuth();
  const { data } = useWorkspace();
  const vid = user?.vendor_id;
  const rfqs = vid ? data.rfqs.filter((r) => r.status !== "draft" && r.status !== "pending_approval" && r.vendors.some((v) => v.vendorId === vid && v.status !== "not_sent")) : [];
  return {
    vendorId: vid,
    linked: !!vid,
    rfqs,
    quotations: vid ? data.portalQuotations.filter((q) => q.vendorId === vid) : [],
    purchaseOrders: vid ? data.purchaseOrders.filter((p) => p.vendorId === vid && p.status === "issued") : [],
    deliveries: vid ? data.deliveries.filter((d) => d.vendorId === vid) : [],
    notifications: vid ? data.notifications.filter((n) => n.audience === vid) : [],
  };
}
