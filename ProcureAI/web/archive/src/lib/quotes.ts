import type { PortalQuotation } from "./demo/seed";

/** Convert a supplier-portal submission into the backend Quotation schema (procureai/schemas/leveling.py). */
export function portalToQuotation(q: PortalQuotation) {
  const base = q.unitPrice * q.quantity;
  return {
    quotation_id: q.id,
    vendor_id: q.vendorId,
    vendor_name: q.vendorName,
    currency: "INR",
    unit_price: q.unitPrice,
    quantity: q.quantity,
    base_total: base,
    tax_rate_pct: q.taxRatePct,
    taxes: Math.round((base * q.taxRatePct) / 100),
    transportation: q.transportation,
    transportation_included: q.transportation === 0,
    installation: q.installationIncluded ? 0 : q.installation,
    installation_included: q.installationIncluded,
    warranty_months: q.warrantyMonths,
    payment_terms: q.paymentTerms,
    delivery_days: q.deliveryDays,
    product_model: q.productModel,
    exclusions: q.exclusions,
    conditions: q.conditions,
    source_document: null,
    evidence: [
      {
        evidence_id: `ev-${q.id}`,
        source_type: "user_input",
        record_id: q.id,
        excerpt: `Submitted via KiviAI supplier portal (revision ${q.revision}) on ${q.submittedAt.slice(0, 10)}`,
      },
    ],
  };
}
