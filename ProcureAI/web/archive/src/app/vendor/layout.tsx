"use client";

import { AppShell, useRequireAuth } from "@/components/app/shell";
import type { NavItem } from "@/lib/roles";
import { LayoutDashboard, Building2, Inbox, Package, FileBadge, Truck, Bell } from "lucide-react";
import { Loader2 } from "lucide-react";

const VENDOR_NAV: NavItem[] = [
  { key: "v-dash", label: "Dashboard", href: "/vendor", icon: LayoutDashboard, roles: ["vendor"], group: "Overview" },
  { key: "v-rfqs", label: "Received RFQs", href: "/vendor/rfqs", icon: Inbox, roles: ["vendor"], group: "Sourcing" },
  { key: "v-profile", label: "Company Profile", href: "/vendor/profile", icon: Building2, roles: ["vendor"], group: "Overview" },
  { key: "v-catalogue", label: "Product Catalogue", href: "/vendor/catalogue", icon: Package, roles: ["vendor"], group: "Sourcing" },
  { key: "v-docs", label: "Documents & Certifications", href: "/vendor/documents", icon: FileBadge, roles: ["vendor"], group: "Sourcing" },
  { key: "v-delivery", label: "Delivery Updates", href: "/vendor/deliveries", icon: Truck, roles: ["vendor"], group: "Execution" },
  { key: "v-notif", label: "Notifications", href: "/vendor/notifications", icon: Bell, roles: ["vendor"], group: "Execution" },
];

export default function VendorLayout({ children }: { children: React.ReactNode }) {
  const { ready } = useRequireAuth("vendor");
  if (!ready)
    return (
      <div className="flex min-h-screen items-center justify-center text-ink-400">
        <Loader2 className="h-5 w-5 animate-spin" />
      </div>
    );
  return (
    <AppShell area="vendor" items={VENDOR_NAV}>
      {children}
    </AppShell>
  );
}
