/**
 * DEMO WORKSPACE DATA — synthetic operational records (projects, requests, RFQs, POs, deliveries).
 *
 * Every vendor referenced here exists in the backend's synthetic local vendor database
 * (data/sample/vendors/catalog.json). Prices and dates are illustrative, not market data.
 * Agent findings are NEVER seeded here: they come from the backend agents (/pipeline/latest).
 */

export type Stage =
  | "requirement_created" | "vendor_discovery" | "prequalification" | "rfq_sent"
  | "quotations_received" | "analysis" | "approval" | "purchase_order" | "delivery" | "completed";

export const STAGES: { key: Stage; label: string }[] = [
  { key: "requirement_created", label: "Requirement" },
  { key: "vendor_discovery", label: "Discovery" },
  { key: "prequalification", label: "Prequalification" },
  { key: "rfq_sent", label: "RFQ Sent" },
  { key: "quotations_received", label: "Quotations" },
  { key: "analysis", label: "Analysis" },
  { key: "approval", label: "Approval" },
  { key: "purchase_order", label: "Purchase Order" },
  { key: "delivery", label: "Delivery" },
];

export interface Project {
  id: string;
  name: string;
  location: string;
  manager: string;
  start: string;
  end: string;
  budget: number;
  status: "Planning" | "Active" | "On Hold" | "Completed";
  description: string;
  demo: true;
}

export interface SpecRow {
  parameter: string;
  value: string;
  unit?: string;
  rule: "exact" | "min" | "max";
}

export interface ProcurementRequest {
  id: string;
  projectId: string;
  product: string;
  category: string;
  quantity: number;
  unit: string;
  budget: number | null;
  requiredBy: string | null;
  deliveryLocation: string;
  certifications: string[];
  specs: SpecRow[];
  instructions?: string;
  stage: Stage;
  updatedAt: string;
  createdBy: string;
  sourceDocuments: string[];
  /** true → this request is the one the backend sample scenario / agents analysed */
  agentBacked?: boolean;
  demo: boolean;
}

export type RfqStatus = "draft" | "pending_approval" | "sent" | "viewed" | "quotation_received" | "closed" | "cancelled";

export interface RfqVendor {
  vendorId: string;
  vendorName: string;
  status: "not_sent" | "sent" | "viewed" | "responded" | "declined";
  respondedAt?: string;
}

export interface Rfq {
  id: string;
  requestId: string;
  projectId: string;
  product: string;
  quantity: number;
  unit: string;
  specs: SpecRow[];
  deliveryRequirements: string;
  deadline: string;
  paymentTerms: string;
  warranty: string;
  conditions: string;
  status: RfqStatus;
  vendors: RfqVendor[];
  createdAt: string;
  createdBy: string;
  approvedBy?: string;
  sentAt?: string;
  demo: boolean;
}

export interface PortalQuotation {
  id: string;
  rfqId: string;
  vendorId: string;
  vendorName: string;
  productModel: string;
  manufacturer: string;
  unitPrice: number;
  quantity: number;
  taxRatePct: number;
  transportation: number | null;
  installation: number | null;
  installationIncluded: boolean;
  deliveryDays: number;
  paymentTerms: string;
  warrantyMonths: number;
  exclusions: string[];
  conditions: string[];
  datasheetName?: string;
  revision: number;
  submittedAt: string;
  status: "submitted" | "revision_requested" | "superseded";
  clarificationRequest?: string;
}

export interface PurchaseOrder {
  id: string;
  projectId: string;
  requestId: string;
  rfqId: string;
  quotationRef: string;
  vendorId: string;
  vendorName: string;
  product: string;
  model?: string;
  quantity: number;
  unit: string;
  unitPrice: number;
  taxRatePct: number;
  freight: number;
  paymentTerms: string;
  warranty: string;
  deliveryLocation: string;
  expectedDelivery: string;
  status: "draft" | "pending_approval" | "approved" | "issued" | "cancelled";
  createdAt: string;
  createdBy: string;
  approvedBy?: string;
  approvedAt?: string;
  agentRunIds?: string[];
  demo: boolean;
}

export interface DeliveryEvent {
  key: "order_confirmed" | "manufacturing" | "dispatch" | "in_transit" | "arrived" | "inspected";
  label: string;
  planned?: string;
  actual?: string;
  note?: string;
}

export interface Delivery {
  id: string;
  poId: string;
  projectId: string;
  vendorId: string;
  vendorName: string;
  product: string;
  orderedQty: number;
  receivedQty: number;
  damagedQty: number;
  requiredOnSite: string;
  expectedArrival: string;
  originalExpectedArrival: string;
  events: DeliveryEvent[];
  issues: { type: "delay" | "partial" | "missing" | "damaged" | "date_change"; text: string; at: string }[];
  updatedAt: string;
  demo: boolean;
}

export interface Notification {
  id: string;
  kind: "quotation" | "vendor" | "compliance" | "delivery" | "approval" | "system";
  title: string;
  body: string;
  at: string;
  read: boolean;
  href?: string;
  audience: "internal" | string; // "internal" or a vendor_id
  demo: boolean;
}

export interface ApprovalItem {
  id: string;
  type: "vendor_selection" | "rfq_distribution" | "purchase_order" | "technical_assessment";
  subjectId: string;
  projectId: string;
  title: string;
  requestedBy: string;
  requestedAt: string;
  status: "pending" | "approved" | "rejected" | "clarification_requested";
  decidedBy?: string;
  decidedAt?: string;
  comment?: string;
  demo: boolean;
}

export const SEED = {
  projects: [
    {
      id: "PRJ-DATACENTER-01", name: "Demo Data Center Phase 1", location: "Pune, Maharashtra (synthetic site)",
      manager: "Rohan Iyer", start: "2026-09-01", end: "2027-06-30", budget: 480000000, status: "Active",
      description: "Tier III colocation hall, 6 MW IT load. LV distribution, UPS and cabling packages.", demo: true,
    },
    {
      id: "PRJ-SUBSTN-02", name: "Demo 33/11 kV Substation Upgrade", location: "Chennai, Tamil Nadu (synthetic site)",
      manager: "Rohan Iyer", start: "2026-07-15", end: "2027-03-31", budget: 125000000, status: "Active",
      description: "Replacement of incomer breakers and LV distribution boards.", demo: true,
    },
    {
      id: "PRJ-COOL-03", name: "Demo Campus Cooling Retrofit", location: "Bengaluru, Karnataka (synthetic site)",
      manager: "Rohan Iyer", start: "2026-11-01", end: "2027-09-30", budget: 82000000, status: "Planning",
      description: "Chiller plant retrofit with new MCC panels.", demo: true,
    },
  ] as Project[],

  requests: [
    {
      id: "REQ-DC-SW-100", projectId: "PRJ-DATACENTER-01", product: "Electrical Switch (4P MCCB)", category: "electrical switch",
      quantity: 100, unit: "units", budget: 650000, requiredBy: "2027-01-05", deliveryLocation: "Project Site – Demo DC",
      certifications: ["IEC 60947"],
      specs: [
        { parameter: "Rated voltage", value: "415", unit: "V", rule: "exact" },
        { parameter: "Rated current", value: "100", unit: "A", rule: "exact" },
        { parameter: "Number of poles", value: "4", rule: "exact" },
        { parameter: "Breaking capacity (Icu)", value: "25", unit: "kA", rule: "min" },
      ],
      stage: "analysis", updatedAt: "2026-12-03T10:20:00Z", createdBy: "Arjun Rao",
      sourceDocuments: ["switch_spec.txt"], agentBacked: true, demo: false,
    },
    {
      id: "REQ-DC-CBL-450", projectId: "PRJ-DATACENTER-01", product: "LT power cable 4C × 240 mm² XLPE", category: "cables",
      quantity: 4500, unit: "m", budget: 5200000, requiredBy: "2027-02-15", deliveryLocation: "Project Site – Demo DC",
      certifications: ["IS 7098"], specs: [{ parameter: "Conductor", value: "Aluminium, 4 core, 240", unit: "mm²", rule: "exact" }],
      stage: "rfq_sent", updatedAt: "2026-12-01T08:00:00Z", createdBy: "Arjun Rao", sourceDocuments: [], demo: true,
    },
    {
      id: "REQ-DC-UPS-012", projectId: "PRJ-DATACENTER-01", product: "Modular UPS 500 kVA", category: "ups",
      quantity: 4, unit: "units", budget: 36000000, requiredBy: "2027-04-01", deliveryLocation: "Project Site – Demo DC",
      certifications: ["IEC 62040"], specs: [{ parameter: "Rating", value: "500", unit: "kVA", rule: "min" }],
      stage: "vendor_discovery", updatedAt: "2026-12-02T12:00:00Z", createdBy: "Arjun Rao", sourceDocuments: [], demo: true,
    },
    {
      id: "REQ-SS-ACB-006", projectId: "PRJ-SUBSTN-02", product: "Air circuit breaker 1600 A, 4P", category: "acb",
      quantity: 6, unit: "units", budget: 2500000, requiredBy: "2026-12-20", deliveryLocation: "Substation Site – Chennai",
      certifications: ["IEC 60947-2"], specs: [{ parameter: "Rated current", value: "1600", unit: "A", rule: "exact" }],
      stage: "delivery", updatedAt: "2026-11-30T09:00:00Z", createdBy: "Arjun Rao", sourceDocuments: [], demo: true,
    },
    {
      id: "REQ-SS-DB-020", projectId: "PRJ-SUBSTN-02", product: "LV distribution board, 12-way TPN", category: "distribution boards",
      quantity: 20, unit: "units", budget: 2000000, requiredBy: "2026-11-25", deliveryLocation: "Substation Site – Chennai",
      certifications: ["IEC 61439"], specs: [{ parameter: "Ways", value: "12", rule: "exact" }],
      stage: "delivery", updatedAt: "2026-11-29T16:00:00Z", createdBy: "Arjun Rao", sourceDocuments: [], demo: true,
    },
    {
      id: "REQ-CL-MCCB-040", projectId: "PRJ-COOL-03", product: "MCCB 250 A, 3P", category: "mccb",
      quantity: 40, unit: "units", budget: 1400000, requiredBy: "2027-03-10", deliveryLocation: "Campus Plant Room – Bengaluru",
      certifications: ["IEC 60947-2"], specs: [{ parameter: "Rated current", value: "250", unit: "A", rule: "exact" }, { parameter: "Breaking capacity", value: "36", unit: "kA", rule: "min" }],
      stage: "rfq_sent", updatedAt: "2026-12-03T14:30:00Z", createdBy: "Arjun Rao", sourceDocuments: [], demo: true,
    },
  ] as ProcurementRequest[],

  rfqs: [
    {
      id: "RFQ-2026-0141", requestId: "REQ-DC-SW-100", projectId: "PRJ-DATACENTER-01", product: "Electrical Switch (4P MCCB)",
      quantity: 100, unit: "units",
      specs: [
        { parameter: "Rated voltage", value: "415", unit: "V", rule: "exact" },
        { parameter: "Rated current", value: "100", unit: "A", rule: "exact" },
        { parameter: "Number of poles", value: "4", rule: "exact" },
        { parameter: "Breaking capacity (Icu)", value: "25", unit: "kA", rule: "min" },
      ],
      deliveryRequirements: "Within 30 days of PO to Project Site – Demo DC", deadline: "2026-11-28",
      paymentTerms: "30/70 against delivery preferred", warranty: "Minimum 24 months", conditions: "Datasheet with IEC 60947 test evidence mandatory.",
      status: "quotation_received",
      vendors: [
        { vendorId: "VEN-ALPHA", vendorName: "Nexus Switchgear Pvt Ltd", status: "responded", respondedAt: "2026-11-24T10:00:00Z" },
        { vendorId: "VEN-BETA", vendorName: "VoltEdge Distributors", status: "responded", respondedAt: "2026-11-25T15:00:00Z" },
        { vendorId: "VEN-GAMMA", vendorName: "Aether Power Components", status: "responded", respondedAt: "2026-11-26T09:30:00Z" },
        { vendorId: "VEN-EPSILON", vendorName: "GridSafe Controls Ltd", status: "responded", respondedAt: "2026-11-27T11:45:00Z" },
      ],
      createdAt: "2026-11-14T09:00:00Z", createdBy: "Arjun Rao", approvedBy: "Arjun Rao", sentAt: "2026-11-15T09:00:00Z", demo: false,
    },
    {
      id: "RFQ-2026-0152", requestId: "REQ-DC-CBL-450", projectId: "PRJ-DATACENTER-01", product: "LT power cable 4C × 240 mm² XLPE",
      quantity: 4500, unit: "m", specs: [{ parameter: "Conductor", value: "Aluminium, 4 core, 240", unit: "mm²", rule: "exact" }],
      deliveryRequirements: "Staggered: 50% by 15 Jan 2027, balance by 15 Feb 2027", deadline: "2026-12-12",
      paymentTerms: "Net 45", warranty: "12 months", conditions: "Drum lengths ≥ 500 m.",
      status: "sent", vendors: [{ vendorId: "VEN-DELTA", vendorName: "CopperLine Electrical Supplies", status: "viewed" }],
      createdAt: "2026-11-29T09:00:00Z", createdBy: "Arjun Rao", approvedBy: "Arjun Rao", sentAt: "2026-12-01T08:00:00Z", demo: true,
    },
    {
      id: "RFQ-2026-0156", requestId: "REQ-CL-MCCB-040", projectId: "PRJ-COOL-03", product: "MCCB 250 A, 3P",
      quantity: 40, unit: "units", specs: [{ parameter: "Rated current", value: "250", unit: "A", rule: "exact" }, { parameter: "Breaking capacity", value: "36", unit: "kA", rule: "min" }],
      deliveryRequirements: "By 10 Mar 2027 to Campus Plant Room", deadline: "2026-12-18",
      paymentTerms: "Net 30", warranty: "24 months", conditions: "Include type-test certificates.",
      status: "sent",
      vendors: [
        { vendorId: "VEN-ALPHA", vendorName: "Nexus Switchgear Pvt Ltd", status: "sent" },
        { vendorId: "VEN-GAMMA", vendorName: "Aether Power Components", status: "viewed" },
      ],
      createdAt: "2026-12-02T09:00:00Z", createdBy: "Arjun Rao", approvedBy: "Arjun Rao", sentAt: "2026-12-03T14:30:00Z", demo: true,
    },
    {
      id: "RFQ-2026-0118", requestId: "REQ-SS-ACB-006", projectId: "PRJ-SUBSTN-02", product: "Air circuit breaker 1600 A, 4P",
      quantity: 6, unit: "units", specs: [{ parameter: "Rated current", value: "1600", unit: "A", rule: "exact" }],
      deliveryRequirements: "By 20 Dec 2026", deadline: "2026-10-10", paymentTerms: "Net 30", warranty: "24 months", conditions: "",
      status: "closed", vendors: [{ vendorId: "VEN-GAMMA", vendorName: "Aether Power Components", status: "responded", respondedAt: "2026-10-08T10:00:00Z" }],
      createdAt: "2026-09-28T09:00:00Z", createdBy: "Arjun Rao", approvedBy: "Arjun Rao", sentAt: "2026-09-29T09:00:00Z", demo: true,
    },
    {
      id: "RFQ-2026-0109", requestId: "REQ-SS-DB-020", projectId: "PRJ-SUBSTN-02", product: "LV distribution board, 12-way TPN",
      quantity: 20, unit: "units", specs: [{ parameter: "Ways", value: "12", rule: "exact" }],
      deliveryRequirements: "By 25 Nov 2026", deadline: "2026-09-30", paymentTerms: "Net 30", warranty: "12 months", conditions: "",
      status: "closed", vendors: [{ vendorId: "VEN-BETA", vendorName: "VoltEdge Distributors", status: "responded", respondedAt: "2026-09-27T10:00:00Z" }],
      createdAt: "2026-09-18T09:00:00Z", createdBy: "Arjun Rao", approvedBy: "Arjun Rao", sentAt: "2026-09-19T09:00:00Z", demo: true,
    },
  ] as Rfq[],

  portalQuotations: [] as PortalQuotation[],

  purchaseOrders: [
    {
      id: "PO-2026-0087", projectId: "PRJ-SUBSTN-02", requestId: "REQ-SS-ACB-006", rfqId: "RFQ-2026-0118", quotationRef: "Q-AE-ACB-0921",
      vendorId: "VEN-GAMMA", vendorName: "Aether Power Components", product: "Air circuit breaker 1600 A, 4P", quantity: 6, unit: "units",
      unitPrice: 385000, taxRatePct: 18, freight: 24000, paymentTerms: "Net 30", warranty: "24 months",
      deliveryLocation: "Substation Site – Chennai", expectedDelivery: "2026-12-16", status: "issued",
      createdAt: "2026-10-14T09:00:00Z", createdBy: "Arjun Rao", approvedBy: "Arjun Rao", approvedAt: "2026-10-15T09:00:00Z", demo: true,
    },
    {
      id: "PO-2026-0079", projectId: "PRJ-SUBSTN-02", requestId: "REQ-SS-DB-020", rfqId: "RFQ-2026-0109", quotationRef: "Q-VE-DB-0927",
      vendorId: "VEN-BETA", vendorName: "VoltEdge Distributors", product: "LV distribution board, 12-way TPN", quantity: 20, unit: "units",
      unitPrice: 92000, taxRatePct: 18, freight: 30000, paymentTerms: "Net 30", warranty: "12 months",
      deliveryLocation: "Substation Site – Chennai", expectedDelivery: "2026-11-20", status: "issued",
      createdAt: "2026-10-01T09:00:00Z", createdBy: "Arjun Rao", approvedBy: "Arjun Rao", approvedAt: "2026-10-02T09:00:00Z", demo: true,
    },
  ] as PurchaseOrder[],

  deliveries: [
    {
      id: "DLV-0087", poId: "PO-2026-0087", projectId: "PRJ-SUBSTN-02", vendorId: "VEN-GAMMA", vendorName: "Aether Power Components",
      product: "Air circuit breaker 1600 A, 4P", orderedQty: 6, receivedQty: 0, damagedQty: 0,
      requiredOnSite: "2026-12-20", expectedArrival: "2026-12-16", originalExpectedArrival: "2026-12-16",
      events: [
        { key: "order_confirmed", label: "Order confirmed", planned: "2026-10-16", actual: "2026-10-16" },
        { key: "manufacturing", label: "Manufacturing", planned: "2026-11-30", note: "Vendor reports 70% complete (demo update)" },
        { key: "dispatch", label: "Dispatch", planned: "2026-12-10" },
        { key: "in_transit", label: "In transit", planned: "2026-12-12" },
        { key: "arrived", label: "Arrived on site", planned: "2026-12-16" },
        { key: "inspected", label: "Inspected & accepted", planned: "2026-12-18" },
      ],
      issues: [], updatedAt: "2026-11-30T09:00:00Z", demo: true,
    },
    {
      id: "DLV-0079", poId: "PO-2026-0079", projectId: "PRJ-SUBSTN-02", vendorId: "VEN-BETA", vendorName: "VoltEdge Distributors",
      product: "LV distribution board, 12-way TPN", orderedQty: 20, receivedQty: 14, damagedQty: 1,
      requiredOnSite: "2026-11-25", expectedArrival: "2026-12-08", originalExpectedArrival: "2026-11-20",
      events: [
        { key: "order_confirmed", label: "Order confirmed", planned: "2026-10-03", actual: "2026-10-04" },
        { key: "manufacturing", label: "Manufacturing", planned: "2026-11-05", actual: "2026-11-12" },
        { key: "dispatch", label: "Dispatch", planned: "2026-11-14", actual: "2026-11-24" },
        { key: "in_transit", label: "In transit", planned: "2026-11-16", actual: "2026-11-25" },
        { key: "arrived", label: "Arrived on site", planned: "2026-11-20", actual: "2026-11-29", note: "14 of 20 received" },
        { key: "inspected", label: "Inspected & accepted", planned: "2026-11-22" },
      ],
      issues: [
        { type: "date_change", text: "Vendor revised arrival from 20 Nov to 29 Nov (first lot).", at: "2026-11-18T10:00:00Z" },
        { type: "partial", text: "Partial delivery: 14 of 20 units received; balance promised by 08 Dec.", at: "2026-11-29T16:00:00Z" },
        { type: "damaged", text: "1 unit received with a cracked door hinge – replacement requested.", at: "2026-11-29T17:00:00Z" },
      ],
      updatedAt: "2026-11-29T17:00:00Z", demo: true,
    },
  ] as Delivery[],

  notifications: [
    { id: "N-1", kind: "quotation", title: "Quotation received", body: "GridSafe Controls Ltd responded to RFQ-2026-0141.", at: "2026-11-27T11:45:00Z", read: false, href: "/app/quotations", audience: "internal", demo: true },
    { id: "N-2", kind: "delivery", title: "Partial delivery recorded", body: "PO-2026-0079: 14 of 20 distribution boards received, 1 damaged.", at: "2026-11-29T17:00:00Z", read: false, href: "/app/deliveries", audience: "internal", demo: true },
    { id: "N-3", kind: "vendor", title: "RFQ viewed", body: "CopperLine Electrical Supplies opened RFQ-2026-0152.", at: "2026-12-02T09:10:00Z", read: true, href: "/app/rfqs/RFQ-2026-0152", audience: "internal", demo: true },
    { id: "N-4", kind: "system", title: "New RFQ received", body: "RFQ-2026-0156 – MCCB 250 A, 3P × 40. Deadline 18 Dec 2026.", at: "2026-12-03T14:30:00Z", read: false, href: "/vendor/rfqs/RFQ-2026-0156", audience: "VEN-ALPHA", demo: true },
    { id: "N-5", kind: "approval", title: "Quotation acknowledged", body: "Your quotation QUO-ALPHA-001 for RFQ-2026-0141 was received and is under evaluation.", at: "2026-12-03T10:00:00Z", read: true, audience: "VEN-ALPHA", demo: true },
  ] as Notification[],

  approvals: [
    { id: "APP-1", type: "vendor_selection", subjectId: "REQ-DC-SW-100", projectId: "PRJ-DATACENTER-01", title: "Award – Electrical Switch (4P MCCB) × 100", requestedBy: "Recommendation Engine", requestedAt: "2026-12-03T10:20:00Z", status: "pending", demo: false },
    { id: "APP-2", type: "technical_assessment", subjectId: "REQ-DC-SW-100", projectId: "PRJ-DATACENTER-01", title: "Technical sign-off – submittals for RFQ-2026-0141", requestedBy: "Specification Compliance Agent", requestedAt: "2026-12-03T10:20:00Z", status: "pending", demo: false },
  ] as ApprovalItem[],
};

export type WorkspaceData = typeof SEED;
