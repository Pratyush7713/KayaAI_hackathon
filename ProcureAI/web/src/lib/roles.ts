import { LayoutDashboard, Bot, MessagesSquare, Inbox, Truck, Building2, Activity, Settings, HardHat, Store, type LucideIcon } from "lucide-react";

/** Internal staff only. Vendors never log in: each vendor is represented by its own agent on the server. */
export type Role = "admin" | "procurement_manager" | "project_manager" | "site_engineer";

export const ROLE_LABEL: Record<Role, string> = {
  admin: "System Administrator",
  procurement_manager: "Procurement Manager",
  project_manager: "Project Manager",
  site_engineer: "Site Engineer",
};

export const ROLE_NOTE: Record<Role, string> = {
  admin: "Manages users and the simulation. Cannot approve RFQs or orders.",
  procurement_manager: "Can approve sending RFQs and placing orders.",
  project_manager: "Can raise requirements and track status. Approvals go to Procurement.",
  site_engineer: "Can raise requirements and track deliveries. Approvals go to Procurement.",
};

export const canApprove = (role?: string) => role === "procurement_manager";
export const canRunClock = (role?: string) => role === "admin" || role === "procurement_manager";

export interface NavItem {
  key: string;
  label: string;
  href: string;
  icon: LucideIcon;
}

export const NAV: NavItem[] = [
  { key: "overview", label: "Overview", href: "/app", icon: LayoutDashboard },
  { key: "assistant", label: "Assistant", href: "/app/assistant", icon: Bot },
  { key: "chats", label: "Chats", href: "/app/chats", icon: MessagesSquare },
  { key: "projects", label: "Projects", href: "/app/projects", icon: HardHat },
  { key: "inquiries", label: "Inquiries", href: "/app/inquiries", icon: Inbox },
  { key: "orders", label: "Orders & deliveries", href: "/app/orders", icon: Truck },
  { key: "vendors", label: "Vendors", href: "/app/vendors", icon: Building2 },
  { key: "activity", label: "Agent activity", href: "/app/activity", icon: Activity },
  { key: "portal", label: "Vendor portal (test)", href: "/portal", icon: Store },
  { key: "settings", label: "Settings", href: "/app/settings", icon: Settings },
];
