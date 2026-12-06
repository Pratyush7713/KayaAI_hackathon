// TypeScript mirrors of the Pydantic schemas in procureai/schemas/*.
// Keep in sync: these are the shared data formats every specialist emits.

export interface EvidenceReference {
  evidence_id: string;
  source_type: "document" | "website" | "database" | "calculation" | "user_input" | "schedule";
  document_id?: string | null;
  file_name?: string | null;
  page?: number | null;
  section?: string | null;
  table_or_row?: string | null;
  url?: string | null;
  page_title?: string | null;
  retrieved_at?: string | null;
  record_id?: string | null;
  excerpt?: string | null;
  notes?: string | null;
}

export type ConfidenceLevel = "HIGH" | "MEDIUM" | "LOW" | "INSUFFICIENT";

export interface AgentConfidence {
  score: number;
  level: ConfidenceLevel;
  human_review_required: boolean;
  reasons: string[];
}

export interface HumanReviewRequest {
  reason: string;
  fields: string[];
  severity: "low" | "medium" | "high" | "critical";
  suggested_action?: string | null;
}

export interface AgentMeta {
  agent: string;
  agent_version: string;
  model_name?: string | null;
  model_runtime?: string | null;
  started_at: string;
  completed_at?: string | null;
  duration_ms?: number | null;
  offline: boolean;
  tool_calls: Record<string, unknown>[];
}

export interface AgentRunResult<R = unknown> {
  run_id: string;
  status: "completed" | "needs_human_review" | "failed" | "insufficient_data";
  meta: AgentMeta;
  confidence: AgentConfidence;
  evidence: EvidenceReference[];
  human_review: HumanReviewRequest[];
  missing_information: string[];
  errors: string[];
  result: R;
}

// ---------- requirement
export interface SpecValue {
  value: unknown;
  unit?: string | null;
  raw_text?: string | null;
  evidence?: EvidenceReference | null;
  extraction_confidence: number;
  validated: boolean;
}
export interface SpecParameter {
  name: string;
  display_name?: string | null;
  value: SpecValue;
  comparison_rule: string;
  tolerance?: number | null;
  mandatory: boolean;
}
export interface ProcurementRequirement {
  requirement_id: string;
  project_id?: string | null;
  project_name?: string | null;
  product: string;
  product_category?: string | null;
  quantity: number;
  unit: string;
  specifications: Record<string, SpecParameter>;
  required_certifications: string[];
  delivery_deadline_days?: number | null;
  required_on_site_date?: string | null;
  budget?: number | null;
  currency: string;
  delivery_location?: string | null;
  additional_instructions?: string | null;
  human_confirmation_required: boolean;
  evidence: EvidenceReference[];
  source_documents: string[];
}

// ---------- leveling
export interface LeveledBid {
  vendor_id: string;
  vendor_name: string;
  quotation_id: string;
  currency: string;
  unit_price?: number | null;
  quantity?: number | null;
  base_total?: number | null;
  taxes?: number | null;
  transportation?: number | null;
  installation?: number | null;
  comparable_total?: number | null;
  comparable_total_known: boolean;
  unknown_cost_components: string[];
  warranty_months?: number | null;
  payment_terms?: string | null;
  delivery_days?: number | null;
  exclusions: string[];
  conditions: string[];
  scope_notes: string[];
  evidence: EvidenceReference[];
}
export interface CommercialDeviation {
  field: string;
  vendor_id: string;
  vendor_name: string;
  description: string;
  severity: "info" | "warning" | "critical";
  evidence?: EvidenceReference | null;
}
export interface BidLevelingOutput {
  leveled_bids: LeveledBid[];
  deviations: CommercialDeviation[];
  scope_matrix: Record<string, Record<string, unknown>>;
  ranking_by_comparable_cost: string[];
  missing_information: string[];
  award_recommendation?: string | null;
  award_rationale: string[];
}

// ---------- compliance
export type ComplianceStatus = "COMPLIANT" | "DEVIATION" | "MISSING" | "NOT_APPLICABLE" | "NEEDS_HUMAN_REVIEW";
export interface ComplianceParameterResult {
  parameter: string;
  required_value: unknown;
  required_unit?: string | null;
  offered_value?: unknown;
  offered_unit?: string | null;
  comparison_rule: string;
  status: ComplianceStatus;
  explanation: string;
  mandatory: boolean;
  evidence: EvidenceReference[];
}
export interface VendorComplianceReport {
  vendor_id: string;
  vendor_name: string;
  product_model?: string | null;
  overall_status: ComplianceStatus;
  parameters: ComplianceParameterResult[];
  mandatory_failures: string[];
  missing_parameters: string[];
  eligible: boolean;
}
export interface SpecComplianceOutput {
  reports: VendorComplianceReport[];
  eligible_vendor_ids: string[];
  summary: string;
}

// ---------- discovery
export interface VendorProfile {
  vendor_id: string;
  company_name: string;
  website?: string | null;
  role: "manufacturer" | "distributor" | "both" | "unknown";
  categories: string[];
  location?: string | null;
  country?: string | null;
  contact_email?: string | null;
  contact_phone?: string | null;
  certifications: string[];
  verification_status: "verified" | "unverified" | "local_db";
  sources: EvidenceReference[];
}
export interface ProductProfile {
  product_id: string;
  vendor_id: string;
  manufacturer?: string | null;
  model_number: string;
  product_name: string;
  category?: string | null;
  specifications: Record<string, unknown>;
  certifications: string[];
  datasheet_ref?: string | null;
  sources: EvidenceReference[];
}
export interface ProductMatch {
  product: ProductProfile;
  match_level: "EQUIVALENT" | "PARTIAL" | "UNSUITABLE" | "UNKNOWN";
  matched_parameters: string[];
  shortfalls: string[];
  explanation: string;
  evidence: EvidenceReference[];
}
export interface VendorDiscoveryOutput {
  search_mode: "offline" | "online";
  vendors: VendorProfile[];
  products: ProductProfile[];
  product_matches: ProductMatch[];
  duplicates_removed: number;
  limitations: string[];
  missing_information: string[];
}

// ---------- prequalification
export type QualificationStatus =
  | "VERIFIED"
  | "NOT_VERIFIED"
  | "MISSING_INFORMATION"
  | "NEEDS_HUMAN_REVIEW"
  | "FAILED_REQUIREMENT";
export interface QualificationCriterionResult {
  criterion: string;
  required: boolean;
  status: QualificationStatus;
  score_contribution: number;
  explanation: string;
  evidence: EvidenceReference[];
}
export interface VendorDocumentEvidence {
  doc_type: string;
  title: string;
  issuer?: string | null;
  valid_until?: string | null;
  status: QualificationStatus;
  evidence?: EvidenceReference | null;
  notes?: string | null;
}
export interface VendorScorecard {
  vendor_id: string;
  vendor_name: string;
  overall_status: QualificationStatus;
  score: number;
  eligible_to_bid: boolean;
  criteria: QualificationCriterionResult[];
  documents: VendorDocumentEvidence[];
  risk_flags: string[];
  missing_evidence: string[];
}
export interface VendorPrequalOutput {
  scorecards: VendorScorecard[];
  eligible_vendor_ids: string[];
  summary: string;
}

// ---------- risk
export type RiskCategory = "LOW" | "MEDIUM" | "HIGH" | "CRITICAL" | "INSUFFICIENT_DATA";
export interface LeadTimeEstimate {
  expected_days_low?: number | null;
  expected_days_high?: number | null;
  expected_arrival_window?: string | null;
  drivers: string[];
  method: string;
  evidence: EvidenceReference[];
}
export interface RiskItem {
  vendor_id: string;
  vendor_name: string;
  quotation_id?: string | null;
  promised_delivery_days?: number | null;
  required_delivery_days?: number | null;
  required_on_site_date?: string | null;
  risk_category: RiskCategory;
  schedule_impact: string;
  critical_path_item: boolean;
  lead_time?: LeadTimeEstimate | null;
  recommended_actions: string[];
  explanation: string;
  evidence: EvidenceReference[];
}
export interface DeliveryRiskOutput {
  risks: RiskItem[];
  ranked_by_severity: string[];
  critical_items: string[];
  summary: string;
}

// ---------- recommendation
export interface RankedVendor {
  rank: number;
  vendor_id: string;
  vendor_name: string;
  eligible: boolean;
  overall_score: number;
  technical_score: number;
  commercial_score: number;
  delivery_score: number;
  qualification_score: number;
  comparable_total?: number | null;
  currency?: string | null;
  reasons_for: string[];
  reasons_against: string[];
  evidence: EvidenceReference[];
}
export interface RecommendationOutput {
  ranked_vendors: RankedVendor[];
  recommended_vendor_id?: string | null;
  recommended_vendor_name?: string | null;
  ineligible_vendor_ids: string[];
  missing_information: string[];
  summary: string;
  evidence: EvidenceReference[];
  human_approval_required: boolean;
  details: Record<string, unknown>;
}

// ---------- pipeline
export interface PipelineHistoryRow {
  step: string;
  run_id: string;
  status: string;
  confidence: AgentConfidence;
  at: string;
  duration_ms?: number | null;
  model?: string | null;
}
export interface PipelineResult {
  requirement_id: string;
  source?: string;
  completed_at?: string;
  steps: {
    vendor_discovery: AgentRunResult<VendorDiscoveryOutput>;
    vendor_prequalification: AgentRunResult<VendorPrequalOutput>;
    bid_leveling: AgentRunResult<BidLevelingOutput>;
    technical_compliance: AgentRunResult<SpecComplianceOutput>;
    delivery_risk: AgentRunResult<DeliveryRiskOutput>;
    recommendation: AgentRunResult<RecommendationOutput>;
  };
  history: PipelineHistoryRow[];
}

// ---------- workspace endpoints
export interface SystemStatus {
  checked_at: string;
  deployment_mode: string;
  offline_mode: boolean;
  cloud_llm_enabled: boolean;
  llm: {
    runtime: string;
    configured_model: string;
    active_provider: string;
    active_model: string;
    available: boolean;
    base_url: string;
    ollama: { reachable: boolean; models: string[]; detail?: string };
    configured_model_pulled: boolean;
  };
  embedding_model: string;
  storage: { backend: string; path: string; ok: boolean };
  database_url_configured: string;
  gpu: null | { available: boolean; name?: string; memory_total_mb?: number; memory_used_mb?: number; utilization_pct?: number; detail?: string };
  memory: null | { total_mb: number; available_mb: number };
  agents_service: string;
  hardware_notes: string;
  network_egress: string;
}

export interface CatalogProduct {
  product_id: string;
  vendor_id: string;
  manufacturer?: string;
  model_number: string;
  product_name: string;
  category?: string;
  specifications: Record<string, unknown>;
  certifications: string[];
  datasheet_ref?: string;
  source_note?: string;
}
export interface QualificationDoc {
  doc_id: string;
  doc_type: string;
  title: string;
  issuer?: string | null;
  valid_until?: string | null;
  status: string;
  source_file: string;
  page?: number;
  excerpt?: string | null;
}
export interface RawQuotation {
  quotation_id: string;
  vendor_id: string;
  vendor_name: string;
  currency: string;
  unit_price?: number | null;
  quantity?: number | null;
  base_total?: number | null;
  taxes?: number | null;
  tax_rate_pct?: number | null;
  transportation?: number | null;
  installation?: number | null;
  installation_included?: boolean | null;
  transportation_included?: boolean | null;
  warranty_months?: number | null;
  payment_terms?: string | null;
  delivery_days?: number | null;
  validity_days?: number | null;
  product_model?: string | null;
  exclusions: string[];
  conditions: string[];
  source_document?: string | null;
}
export interface VendorRecord {
  vendor_id: string;
  company_name: string;
  website?: string | null;
  role: VendorProfile["role"];
  categories: string[];
  location?: string | null;
  country?: string | null;
  contact_email?: string | null;
  contact_phone?: string | null;
  certifications: string[];
  source_note?: string;
  products: CatalogProduct[];
  documents: QualificationDoc[];
  quotations: RawQuotation[];
  source: { file: string; record_id: string; dataset?: string; synthetic: boolean };
}
export interface VendorList {
  dataset: string;
  built_how: string;
  vendors: VendorRecord[];
  limitations: string[];
}

export interface AgentCatalogEntry {
  key: string;
  name: string;
  class: string;
  endpoint: string;
  mcp_tool: string;
  input_schema: string;
  output_schema: string;
  description: string;
}

export interface RunLogRow extends AgentRunResult {
  agent: string;
}

export interface UploadedDocument {
  document_id: string;
  file_name: string;
  stored_as: string;
  file_type: string;
  size_bytes: number;
  uploaded_at: string;
  status: "parsed" | "failed";
  pages?: number;
  tables?: number;
  preview?: string;
  parse_warnings?: string | null;
  extracted_requirement?: ProcurementRequirement;
  extraction_note?: string;
  error?: string;
  processing_ms?: number;
}

export interface EvidenceDocument {
  file_name: string;
  resolved_path: string;
  page_count: number;
  page: number | null;
  pages: { page: number; text: string }[];
}

export interface ApprovalRecord {
  approval_id: string;
  recorded_at: string;
  subject_type: string;
  subject_id: string;
  decision: string;
  decided_by: string;
  role: string;
  comment?: string | null;
  agent_run_ids: string[];
  payload: Record<string, unknown>;
}

// ───────────── KiviAI Copilot (procureai/copilot/engine.py) ─────────────

export type CopilotStage = "intake" | "confirm_requirement" | "select_vendors" | "awaiting_quotes" | "award" | "issue_po" | "done" | "closed";
export type GateType = "confirm_requirement" | "send_rfq" | "approve_award" | "issue_po";

export interface CopilotGate {
  id: string;
  type: GateType;
  status: "pending" | "approved" | "rejected" | "superseded";
  question: string;
  title: string;
  why: string;
  irreversible: boolean;
  permission: string;
  approve_label: string;
  reject_label: string;
  data: Record<string, unknown> & { vendor_ids?: string[]; vendor_id?: string; alternatives?: { vendor_id: string; vendor_name: string }[]; total?: number };
  decided_by?: string;
  role?: string;
  decided_at?: string;
  via?: "button" | "chat";
  decision_data?: Record<string, unknown>;
}

export interface CopilotRunRef {
  name: string;
  run_id: string;
  status: string;
  confidence: { score: number; level: string; human_review_required: boolean };
  duration_ms?: number | null;
  model?: string;
}

export interface CopilotCandidate {
  vendor_id: string;
  vendor_name: string;
  status: string;
  score: number;
  eligible: boolean;
  selectable: boolean;
  preselected: boolean;
  match_level: string;
  product: string | null;
  shortfalls: string[];
  missing_evidence: string[];
  risk_flags: string[];
}

export interface CopilotRanked {
  rank: number;
  vendor_id: string;
  vendor_name: string;
  eligible: boolean;
  score: number;
  comparable_total: number | null;
  total_known: boolean;
  unknown_costs: string[];
  delivery_days: number | null;
  reasons_for: string[];
  reasons_against: string[];
  source?: string;
}

export interface CopilotCard {
  type: "requirement" | "vendors" | "rfq" | "analysis" | "po" | "done" | "runs" | "gate" | "answer";
  data?: unknown;
  notes?: string[];
  runs?: CopilotRunRef[];
  evidence?: EvidenceReference[];
}

export interface CopilotMessage {
  id: string;
  role: "user" | "assistant";
  at: string;
  text: string;
  card?: CopilotCard | null;
  gate_id?: string | null;
  author?: string | null;
}

export interface CopilotSession {
  id: string;
  title: string;
  stage: CopilotStage;
  project_id: string;
  project_name: string;
  created_by: { name: string; role: string };
  created_at: string;
  updated_at: string;
  candidates: CopilotCandidate[];
  rfq: { id: string; vendors: { vendorId: string; vendorName: string }[]; deadline: string } | null;
  requirement: { requirement_id: string } | null;
  analysis: { ranked: CopilotRanked[]; recommended_vendor_id: string | null } | null;
  quote_sources: Record<string, string>;
  po: { id: string } | null;
  gates: Record<string, CopilotGate>;
  messages: CopilotMessage[];
  recorded_samples: string[];
}

export interface CopilotSessionSummary {
  id: string;
  title: string;
  stage: CopilotStage;
  project_name?: string;
  updated_at: string;
  created_by: string;
  pending_gate: GateType | null;
}

export type CopilotEffect =
  | { type: "add_request"; request: Record<string, unknown> }
  | { type: "set_stage"; requestId: string; stage: string }
  | { type: "upsert_rfq"; rfq: Record<string, unknown> }
  | { type: "upsert_po"; po: Record<string, unknown> }
  | { type: "issue_po"; po: Record<string, unknown> }
  | { type: "notify"; notification: Record<string, unknown> }
  | { type: "reload_pipeline" };

export interface CopilotResponse {
  session: CopilotSession;
  effects: CopilotEffect[];
  handled: boolean;
}
