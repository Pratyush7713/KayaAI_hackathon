import type { EvidenceReference, ProcurementRequirement } from "./api/types";

/** Canonical parameter keys understood by the compliance + discovery agents. */
export const KNOWN_PARAMS: { key: string; label: string; unit?: string; rule: "exact" | "min" | "max" }[] = [
  { key: "voltage", label: "Rated voltage", unit: "V", rule: "exact" },
  { key: "current_rating", label: "Rated current", unit: "A", rule: "exact" },
  { key: "poles", label: "Number of poles", rule: "exact" },
  { key: "breaking_capacity", label: "Breaking capacity (Icu)", unit: "kA", rule: "min" },
];

export interface DraftSpec {
  key: string;
  label: string;
  value: string;
  unit: string;
  rule: "exact" | "min" | "max";
  mandatory: boolean;
  extractionConfidence?: number;
  evidence?: EvidenceReference | null;
  raw?: string | null;
}

export interface DraftRequirement {
  projectId: string;
  product: string;
  category: string;
  quantity: string;
  unit: string;
  budget: string;
  requiredBy: string;
  deliveryDays: string;
  deliveryLocation: string;
  certifications: string;
  instructions: string;
  specs: DraftSpec[];
  sourceDocuments: string[];
  evidence: EvidenceReference[];
}

export const emptyDraft = (projectId = ""): DraftRequirement => ({
  projectId, product: "", category: "", quantity: "", unit: "units", budget: "", requiredBy: "", deliveryDays: "",
  deliveryLocation: "", certifications: "", instructions: "",
  specs: [], sourceDocuments: [], evidence: [],
});

export const slug = (s: string) => s.toLowerCase().trim().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "");

export function fromExtracted(r: ProcurementRequirement, projectId: string): DraftRequirement {
  return {
    projectId,
    product: r.product ?? "",
    category: r.product_category ?? "",
    quantity: r.quantity ? String(r.quantity) : "",
    unit: r.unit || "units",
    budget: r.budget ? String(r.budget) : "",
    requiredBy: r.required_on_site_date ?? "",
    deliveryDays: r.delivery_deadline_days ? String(r.delivery_deadline_days) : "",
    deliveryLocation: r.delivery_location ?? "",
    certifications: r.required_certifications.join(", "),
    instructions: r.additional_instructions ?? "",
    specs: Object.entries(r.specifications).map(([key, sp]) => ({
      key,
      label: sp.display_name || KNOWN_PARAMS.find((k) => k.key === key)?.label || key,
      value: String(sp.value.value ?? ""),
      unit: sp.value.unit ?? "",
      rule: (["exact", "min", "max"].includes(sp.comparison_rule) ? sp.comparison_rule : "exact") as DraftSpec["rule"],
      mandatory: sp.mandatory,
      extractionConfidence: sp.value.extraction_confidence,
      evidence: sp.value.evidence ?? null,
      raw: sp.value.raw_text,
    })),
    sourceDocuments: r.source_documents,
    evidence: r.evidence,
  };
}

export function validateDraft(d: DraftRequirement): Record<string, string> {
  const e: Record<string, string> = {};
  if (!d.projectId) e.projectId = "Select a project";
  if (!d.product.trim()) e.product = "Product name is required";
  if (!d.category.trim()) e.category = "Category is required (used to match vendors)";
  if (!(Number(d.quantity) > 0)) e.quantity = "Enter a quantity greater than 0";
  if (d.budget && !(Number(d.budget) >= 0)) e.budget = "Budget must be a number";
  d.specs.forEach((s, i) => {
    if (!s.key.trim()) e[`spec_${i}`] = "Parameter name required";
    else if (!s.value.trim()) e[`spec_${i}`] = "Value required";
  });
  return e;
}

export function toRequirement(d: DraftRequirement, id: string, projectName?: string): ProcurementRequirement {
  const num = (v: string) => (v.trim() !== "" && !Number.isNaN(Number(v)) ? Number(v) : v);
  return {
    requirement_id: id,
    project_id: d.projectId,
    project_name: projectName ?? null,
    product: d.product.trim(),
    product_category: d.category.trim().toLowerCase(),
    quantity: Number(d.quantity),
    unit: d.unit || "units",
    specifications: Object.fromEntries(
      d.specs.map((s) => [
        slug(s.key),
        {
          name: slug(s.key),
          display_name: s.label || s.key,
          value: {
            value: num(s.value),
            unit: s.unit || null,
            raw_text: s.raw ?? `${s.value} ${s.unit}`.trim(),
            evidence: s.evidence ?? null,
            extraction_confidence: s.extractionConfidence ?? 1,
            validated: true, // a person reviewed this value before submission
          },
          comparison_rule: s.rule,
          tolerance: null,
          mandatory: s.mandatory,
        },
      ]),
    ),
    required_certifications: d.certifications.split(",").map((c) => c.trim()).filter(Boolean),
    delivery_deadline_days: d.deliveryDays ? Number(d.deliveryDays) : null,
    required_on_site_date: d.requiredBy || null,
    budget: d.budget ? Number(d.budget) : null,
    currency: "INR",
    delivery_location: d.deliveryLocation || null,
    additional_instructions: d.instructions || null,
    human_confirmation_required: false,
    evidence: d.evidence,
    source_documents: d.sourceDocuments,
  };
}
