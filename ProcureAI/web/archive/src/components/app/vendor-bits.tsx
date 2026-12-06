import { Badge } from "@/components/ui/badge";
import type { VendorProfile } from "@/lib/api/types";

/** We only claim what the record says: "distributor" is never upgraded to "authorized distributor". */
export function VendorRoleBadge({ role }: { role: VendorProfile["role"] }) {
  switch (role) {
    case "manufacturer":
      return <Badge tone="brand">Manufacturer</Badge>;
    case "distributor":
      return <Badge tone="blue" >Distributor <span className="opacity-60">· authorization not verified</span></Badge>;
    case "both":
      return <Badge tone="violet">Manufacturer &amp; distributor</Badge>;
    default:
      return <Badge tone="slate">Supplier – role unverified</Badge>;
  }
}

export function VerificationBadge({ s }: { s: VendorProfile["verification_status"] | string }) {
  if (s === "verified") return <Badge tone="green" dot>Independently verified</Badge>;
  if (s === "local_db") return <Badge tone="neutral" dot>Local database record</Badge>;
  return <Badge tone="amber" dot>Not verified</Badge>;
}

export function Unavailable({ children = "Information unavailable" }: { children?: React.ReactNode }) {
  return <span className="text-[12.5px] italic text-ink-400">{children}</span>;
}
