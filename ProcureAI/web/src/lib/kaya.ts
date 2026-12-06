// Typed client for the KayaAI backend (FastAPI, default http://localhost:8000).
// Everything goes to our own API; vendor agents run inside it. Nothing here calls a third party.

export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(message: string, public status: number) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit & { timeoutMs?: number }): Promise<T> {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), init?.timeoutMs ?? 30000);
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, { ...init, signal: ctrl.signal, cache: "no-store" });
  } catch {
    throw new ApiError(`Cannot reach the KayaAI API at ${API_URL}. Is the backend running?`, 0);
  } finally {
    clearTimeout(timer);
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const j = await res.json();
      detail = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail);
    } catch {}
    throw new ApiError(detail, res.status);
  }
  return res.json() as Promise<T>;
}

const post = (body: unknown): RequestInit => ({ method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });

/** A photo attached to a message (stored by our backend on this machine). */
export interface Attachment { id: string; name: string; type: string; size: number; url: string }
export const fileUrl = (a: Attachment) => `${API_URL}${a.url}`;

export interface Actor {
  name: string;
  role: string;
  email: string;
}

// ── shapes ────────────────────────────────────────────────────────────────
export type Specs = Record<string, string | number>;

export interface AspectRating {
  label: string;
  rating: number;
  mentions: number;
  positive: number;
  negative: number;
  evidence: { polarity: number; quote: string; date: string | null; by: string | null }[];
}

export interface ReviewAnalysis {
  rating: number | null;
  stated_avg: number | null;
  review_count: number;
  confidence: "none" | "low" | "medium" | "high";
  aspects: Record<string, AspectRating>;
  flags: { code: string; severity: number; label: string; count: number; quotes: { text: string; date: string | null; by: string | null }[] }[];
  avg_days_late: number | null;
  extra_rupees_mentioned: number[];
  summary: string;
  per_review: { id: string | null; aspects: Record<string, number>; flags: string[] }[];
  llm_labelled: number;
}

export interface OnlineInfo {
  found_via: string;
  source_url: string | null;
  osm_id?: string | null;
  found_at?: string;
  pages_read: string[];
  pages_blocked: { url: string; why: string }[];
  sells_item: boolean | null;
  item_evidence: string | null;
  products_seen: string[];
  real_fields: string[];
  simulated_fields: string[];
  discovery_chat: { from: "buyer" | "vendor"; name: string; text: string; at: string; simulated: boolean }[];
  review_analysis?: Partial<ReviewAnalysis>;
  supplier_check?: { verdict: "supplier" | "not_supplier" | "unclear"; reason: string } | null;
  location_approx?: boolean;
  referred_by?: { vendor_id: string; name: string; relation: string; at: string }[];
}

export interface PublicRating { value: number; count: number; best: number; source: string }

export interface TrustFactor {
  key: "reviews" | "buyer_base" | "track_record" | "longevity" | "verification" | "presence";
  label: string;
  weight: number;
  known: boolean;
  applicable?: boolean;
  score: number;
  points?: number;
  evidence: string[];
  source: "real" | "synthetic" | "claimed" | "our records" | "unknown" | "n/a";
}

export interface OnlineSignals {
  https?: boolean;
  domain?: { domain: string; registered: string; source: string };
  osm_since?: string;
  gstin?: { gstin: string; format_ok: boolean; checksum_ok: boolean; state: string | null; state_matches: boolean | null };
  phone_consistent?: boolean;
  email_on_own_domain?: boolean;
  free_email?: boolean;
  physical_address?: boolean;
  customer_claims?: string[];
  public_ratings?: { count: number; value: number; source: string | null };
}

export interface SimMessage { from: "buyer" | "vendor" | "customer"; name: string; text: string; simulated: boolean; at?: string }

export interface ReferenceAnswers { on_time: boolean; days_late: number; quality: number; behaviour: number; extra_money: boolean;
  registered: boolean | null; would_rebuy: boolean }

export interface Reference {
  kind: "referrer" | "customer"; name: string; relation?: string; vendor_id?: string; role?: string; org?: string; area?: string; via?: string;
  answers: ReferenceAnswers; score: number; at: string; simulated: boolean; conversation?: SimMessage[];
}

export interface RatingChange { at: string; order_ref: string; reason: string; rating_before: number; rating_after: number;
  score_before: number; score_after: number; level_after: string }

export interface ReferralAskData { item: string; city: string; competitors_skipped: number;
  referrers: { vendor_id: string; name: string; city: string; orders_with_us: number; trust_score: number; why: string; preselected?: boolean }[] }

export interface SourcingChoiceData { item: string; city: string; in_database: number; usable: number; online: boolean; sources: string[];
  sent: string[]; referrers: ReferralAskData["referrers"]; competitors_skipped: number }

export interface ReferralsData {
  item: string; city: string; names: Record<string, string>;
  conversations: { referrer_id: string; referrer: string; city: string; chat: SimMessage[]; named: string[] }[];
  suppliers: { vendor_id: string; name: string; address: string | null; new: boolean; referred_by: string[];
    references: { people: number; customers: number; on_time: number; quality: number; behaviour: number; extra_money: number; score: number } | null;
    evidence: string | null; vendor_rating: number; rating_basis: string; trust_score: number; trust_level: TrustSummary["level"];
    customers: { name: string; role: string; org: string; via: string; chat: SimMessage[] }[] }[];
}

export interface PublicStats { buyers: number; repeat_buyer_pct: number; orders_12m: number; source: string; synthetic: boolean }

export interface ExcludedListing { name: string; reason: string; source: string }

export interface SearchProvider { provider: "google_places" | "brave" | "tavily"; label: string; gives: string; signup: string;
  configured: boolean; from: "environment" | "settings" | null; hint: string | null }

export interface TrustSummary {
  score: number;
  level: "High" | "Medium" | "Low" | "Blacklisted";
  trusted: boolean;
  avg_rating: number | null;
  review_rating?: number | null;
  review_analysis?: ReviewAnalysis;
  review_count: number;
  on_time_rate: number | null;
  orders_with_us: number;
  vendor_rating?: number;
  rating_basis?: string;
  coverage?: number;
  factor_rating?: number;
  factors?: TrustFactor[];
  penalty?: number;
  reasons?: string[];
  concerns?: string[];
}

export interface Requirement {
  product_type: string;
  label: string;
  unit: string;
  quantity: number;
  specs: Specs;
  spec_text: string;
  required_by: string;
  destination: { city: string; state: string; lat: number; lon: number; address?: string | null; project_id?: string | null;
    project_name?: string | null; pincode?: string; site_manager?: string; receiving?: string };
  budget: number | null;
  assumptions: string[];
}

export interface Rfq {
  id: string;
  issued_by: string;
  prepared_at: string;
  item: string;
  specs: Specs;
  spec_text: string;
  quantity: number;
  unit: string;
  deliver_to: string;
  site_receiving?: string | null;
  required_by: string;
  response_due: string;
  budget_internal: number | null;
  terms: string[];
  sent_at?: string | null;
  vendor_ids?: string[];
}

export interface Candidate {
  vendor_id: string;
  vendor_name: string;
  type: string;
  city: string;
  state: string;
  sku: string;
  product: string;
  specs: Specs;
  list_price: number;
  moq: number;
  dispatch_days?: number;
  lead_days?: number;
  size?: "small" | "medium" | "large";
  distance_km: number;
  transit_days: number;
  freight_estimate: number;
  landed_estimate: number;
  landed_per_unit: number;
  trust: TrustSummary;
  trust_note: string[];
  online?: {
    found_via: string; source_url: string | null; website: string | null; phone: string | null; price_real: boolean;
    sells_item: boolean | null; unconfirmed_from?: string | null; review_count: number; review_rating: number | null; public_rating: PublicRating | null;
    referred_by?: string[]; references?: number;
  } | null;
  excluded_reason: string | null;
  selectable: boolean;
  fit_score: number;
  recommended: boolean;
}

export interface Quote {
  revision: number;
  sku: string;
  product: string;
  brand: string | null;
  specs: Specs;
  unit: string;
  quantity: number;
  unit_price: number;
  list_price: number;
  subtotal: number;
  gst_pct: number;
  gst: number;
  freight: number;
  freight_included: boolean;
  total: number;
  total_after_gst: number;
  per_unit_landed: number;
  delivery_date: string | null;
  qty_by_required_date: number;
  full_qty_days: number | null;
  full_qty_date: string | null;
  transit_days: number;
  distance_km: number;
  freight_mode: string;
  payment_terms: string;
  warranty_months: number;
  validity_days: number;
  quoted_at: string;
  final: boolean;
  ready_stock?: number | null;
  by_person?: boolean;
}

export type ThreadStatus = "rfq_sent" | "quoted" | "negotiating" | "final" | "declined" | "no_response" | "ordered" | "not_selected";

export interface VendorRow {
  vendor_id: string;
  vendor_name: string;
  city: string;
  status: ThreadStatus;
  status_label: string;
  trust_level: TrustSummary["level"];
  trust_score: number;
  opening_unit_price: number | null;
  unit_price: number | null;
  total: number | null;
  freight: number | null;
  freight_included: boolean | null;
  qty_by_required_date: number | null;
  full_qty_date: string | null;
  messages: number;
  rounds: number;
  updated_at: string;
  by_person?: boolean;
}

export interface ThreadMessage {
  id: string;
  from: "buyer" | "vendor" | "system";
  at: string;
  text: string;
  kind: string;
  data: Record<string, unknown> | null;
  by_user?: boolean;
  name?: string;
  attachments?: Attachment[] | null;
}

export interface Thread extends Omit<VendorRow, "messages"> {
  inquiry_id: string;
  title: string;
  messages: ThreadMessage[];
  quotes: Quote[];
  latest_quote: Quote | null;
  orders: Order[];
}

export interface Allocation {
  vendor_id: string;
  vendor_name: string;
  city: string;
  sku: string;
  product: string;
  quantity: number;
  unit_price: number;
  opening_unit_price: number | null;
  subtotal: number;
  gst_pct: number;
  gst: number;
  freight: number;
  freight_included: boolean;
  total: number;
  deliver_by: string;
  payment_terms: string;
  warranty_months: number;
  trust_level: string;
  trust_score: number;
}

export interface Plan {
  created_at: string;
  required_by: string;
  allocations: Allocation[];
  totals: { quantity: number; subtotal: number; gst: number; freight: number; total: number };
  shortfall: number;
  covered: number;
  full_qty_options: { vendor_id: string; vendor_name: string; type: string; full_qty_date: string; unit_price: number }[];
  savings_vs_opening: number;
  single_vendor_possible: boolean;
  considered: number;
  provisional: boolean;
}

export interface Checkin {
  at: string;
  stage: string;
  eta: string | null;
  text: string;
}

export interface Order {
  id: string;
  inquiry_id: string;
  vendor_id: string;
  vendor_name: string;
  vendor_city: string;
  product: string;
  sku: string;
  quantity: number;
  unit: string;
  unit_price: number;
  subtotal: number;
  gst_pct: number;
  gst: number;
  freight: number;
  total: number;
  required_by: string;
  deliver_to: string;
  payment_terms: string;
  placed_at: string;
  placed_by: string;
  status: string;
  stage: string;
  promised: string | null;
  eta: string | null;
  checkins: Checkin[];
  alerts: { at: string; text: string }[];
  delivered_at: string | null;
  damaged: number;
  forecast?: Forecast | null;
  /** The vendor message the current stage comes from, and when we acknowledged it. */
  stage_basis?: { stage: string; vendor_said_at: string; said: string; acknowledged_at: string } | null;
  stage_unclear?: boolean;
}

/** Our own estimate of arrival, from distance, the vendor's record, progress and check-ins (can differ from their stated date). */
/** An order for a site from before KayaAI, linked from the vendor's order history (synthetic demo data). */
export interface PastOrder {
  ref: string; vendor_id: string; vendor_name: string; vendor_city: string; km: number; product: string; quantity: number;
  unit_price: number | null; price_basis: string; value_incl_gst: number | null; placed: string; promised: string; delivered: string;
  delay_days: number; early_days: number; on_time: boolean; issue: string | null; source: string; cites: string;
}
export interface PastSummary {
  orders: number; value_incl_gst?: number; priced_all?: boolean; on_time?: number; late?: number; avg_delay_when_late?: number; issues?: number;
  first?: string; last?: string; source?: string;
  vendors?: { vendor_id: string; vendor_name: string; city: string; orders: number; value: number; late: number; issues: number; items: string[];
    rating: number | null; trust_score: number; trust_level: string; on_time_rate: number | null }[];
}

export interface Forecast {
  date: string;
  earliest: string;
  latest: string;
  confidence: "high" | "medium" | "low" | "delivered";
  vendor_says: string;
  differs?: boolean;
  reasons: string[];
  late_for_site: boolean;
  transit_days?: number;
  km?: number;
}

export interface Gate {
  id: string;
  type: "sourcing_choice" | "online_search" | "ask_referrals" | "send_rfq" | "place_order" | "vendor_message";
  inquiry_id: string;
  status: "pending" | "approved" | "rejected" | "superseded";
  opened_at: string;
  data: { vendor_ids?: string[] } & Record<string, unknown>;
  title: string;
  approve: string;
  reject: string;
  why: string;
  irreversible: boolean;
  decided_by?: string;
  decided_at?: string;
  via?: string;
  decision_data?: Record<string, unknown>;
}

export interface InquirySummary {
  id: string;
  title: string;
  status: string;
  status_label: string;
  created_at: string;
  created_by: string;
  requirement: Requirement | null;
  draft: Record<string, unknown>;
  rfq: Rfq | null;
  pending_gate: Gate | null;
  vendor_counts: Partial<Record<ThreadStatus, number>>;
  order_ids: string[];
  deletable?: boolean;
}

export interface Inquiry extends InquirySummary {
  vendors: VendorRow[];
  plan: Plan | null;
  orders: Order[];
  timeline: { at: string; text: string }[];
  candidates: Candidate[];
  gates: Gate[];
}

export interface TrustCard {
  vendor: {
    id: string;
    name: string;
    type: string;
    city: string;
    state: string;
    established: number | null;
    employees: number | null;
    gst_verified: boolean | null;
    gstin_stated?: string | null;
    certifications: string[];
    payment_terms: string;
    flags: string[];
    blacklisted: boolean;
    contact?: Record<string, string>;
  };
  trust: TrustSummary;
  reviews: { id?: string; by: string; rating: number | null; date: string | null; text: string; synthetic?: boolean; source?: string }[];
  online?: OnlineInfo | null;
  public_rating?: PublicRating | null;
  signals?: OnlineSignals | null;
  public_stats?: PublicStats | null;
  rating_log?: RatingChange[];
  relationship?: { asked: number; referrals: number; last?: string } | null;
  references?: Reference[];
  history: { order_ref: string; placed: string; product: string; qty: number; promised: string; delivered: string | null; delay_days: number; issue: string | null; source?: string;
    project_id?: string | null; project_name?: string | null }[];
}

export interface VendorProduct {
  sku: string;
  type: string;
  name: string;
  brand: string | null;
  specs: Specs;
  unit: string;
  unit_weight_kg: number;
  hsn: string;
  gst_pct: number;
  list_price: number;
  moq: number;
  bulk_tiers: { min_qty: number; discount_pct: number }[];
  dispatch_days: number;
  warranty_months: number;
}

export interface Conversation {
  kind: "rfq" | "referral" | "first_contact";
  inquiry_id?: string;
  title: string;
  rfq_id?: string | null;
  status: string;
  by_person?: boolean;
  simulated?: boolean;
  started_at: string;
  updated_at: string;
  latest_quote?: Quote | null;
  messages: { from: string; name?: string; text: string; at: string; kind: string }[];
}

export interface ChatSummary {
  key: string;
  kind: "rfq" | "referral" | "first_contact" | "customer" | string;
  with: string;
  with_kind: "vendor" | "customer";
  count: number;
  started_at: string | null;
  updated_at: string | null;
  last_from: "us" | "them";
  last_text: string;
  vendor_id?: string;
  inquiry_id?: string | null;
  title?: string | null;
  status?: string | null;
  simulated?: boolean;
  unread?: boolean;
}

export interface ChatDetail extends ChatSummary {
  messages: { from: string; name?: string; text: string; at: string; kind: string; by_user?: boolean; attachments?: Attachment[] | null }[];
}

export interface EvidenceEntry {
  id: string; added_at: string; added_by: string; source: string; url: string | null;
  ratings: { source: string; value: number; best: number; count: number | null }[];
  reviews: { text: string; rating: number | null; by: string | null }[];
  phones: string[]; address: string | null; found_online?: boolean;
}

export interface LookupBatch { running: boolean; total?: number; done?: number; with_reviews?: number; errors?: string[] }

export interface ReviewLookup {
  found: { source: string; url: string | null; ratings: EvidenceEntry["ratings"]; reviews: { text: string }[] }[];
  searched: string[]; skipped: string[]; no_provider: boolean; seconds?: number; cached?: boolean;
  added?: { source: string; url: string | null; ratings: EvidenceEntry["ratings"]; reviews: number }[];
  vendor_rating?: number; rating_basis?: string;
}

export interface VendorDetail extends TrustCard {
  review_lookup?: ReviewLookup | null;
  lookup_available?: boolean;
  products: VendorProduct[];
  orders: Order[];
  conversations: Conversation[];
  evidence: EvidenceEntry[];
  evidence_check?: { entries: number; sources: string[]; phones: string[]; address: string | null; phone_mismatch: boolean } | null;
  portal_human?: boolean;
  freight_to?: { city: string; km: number; example_100kg: Freight; example_5t: Freight };
}

export interface Freight {
  cost: number;
  transit_days: number;
  mode: string;
  weight_kg: number;
  km: number;
}

export interface VendorListRow {
  id: string;
  name: string;
  type: string;
  city: string;
  state: string;
  established: number;
  categories: string[];
  gst_verified: boolean;
  certifications: string[];
  blacklisted: boolean;
  products: number;
  trust: TrustSummary;
  online?: boolean;
}

export interface Project {
  id: string; name: string; short: string; type: string; status: "Running" | "Planned" | "On hold" | "Completed"; city: string; state: string;
  address: string; pincode: string; lat: number; lon: number; site_manager: string; receiving: string; start: string; end: string;
  progress_pct: number; budget_inr: number; spent_inr: number; phase: string; description: string; packages: string[];
  requests: number; open_requests: number; orders: number; deliveries_pending: number; ordered_value: number;
  location_approx?: boolean; added_in_app?: boolean; created_by?: string;
}

export interface ProjectChange { at: string; by: string; project: string; change: string }

export type PortalAction = "quotation" | "revised_quotation" | "final_offer" | "accept" | "regret" | "capacity_reply" | "order_ack" | "delivery_status" | "message";

export interface PortalVendor { id: string; name: string; city: string; type: string; online: boolean; categories: string[]; human: boolean;
  waiting: number; shortlisted_at: string | null }

export interface PortalThread {
  inquiry_id: string; rfq_id: string | null; manual: boolean; status: ThreadStatus; status_label: string; buyer: string; buyer_contact: string;
  rfq: { item: string; spec_text: string; quantity: number; unit: string; deliver_to: string; site_receiving: string | null; required_by: string;
    response_due: string; terms: string[] };
  product: { sku: string | null; name: string | null; list_price: number | null; distance_km: number | null; transit_days: number | null;
    freight_estimate: number | null; gst_pct: number | null };
  awaiting: { type: string; at: string; order_id: string | null; target_unit_price?: number; ask_freight_included?: boolean; required_by?: string;
    po_id?: string; quantity?: number; unit_price?: number } | null;
  actions: PortalAction[];
  messages: ThreadMessage[];
  latest_quote: Quote | null;
  orders: Order[];
  updated_at: string;
  quantity: number;
}

export interface PortalView {
  vendor: { id: string; name: string; type: string; city: string; state: string; payment_terms: string; contact: Record<string, string> };
  products: { sku: string; name: string; type: string; specs: Specs; unit: string; list_price: number; stock: number; moq: number;
    dispatch_days: number; warranty_months: number; gst_pct: number }[];
  human: boolean;
  threads: PortalThread[];
  clock: Clock;
}

export type Card =
  | { type: "shortlist"; data: { requirement: Requirement; rfq: Rfq | null; candidates: Candidate[] } }
  | { type: "rfq_sent"; data: { rfq_id: string; vendors: string[]; response_due: string } }
  | { type: "plan"; data: Plan }
  | { type: "status"; data: { inquiry_id: string } }
  | { type: "trust"; data: TrustCard }
  | { type: "trust_table"; data: { vendor_id: string; vendor_name: string; score: number; level: string; avg_rating: number | null; on_time_rate: number | null; orders_with_us: number }[] }
  | { type: "orders"; data: Order[] }
  | { type: "delivery"; data: Order[] }
  | { type: "thread"; data: Thread }
  | { type: string; data: unknown };

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  at: string;
  text: string;
  card: Card | null;
  inquiry_id: string | null;
  gate_id: string | null;
  author: string | null;
  read: boolean;
  proactive: boolean;
  attachments?: Attachment[];
}

export interface Clock {
  now: string;
  speed: number;
  paused: boolean;
  one_day_real_seconds: number | null;
}

export interface ChatView {
  messages: ChatMessage[];
  gates: Record<string, Gate>;
  clock: Clock;
  unread: number;
  /** messages above the window after "clear chat"; they are kept, not deleted */
  hidden?: number;
}

export interface ActivityRow extends ThreadMessage {
  inquiry_id: string;
  inquiry_title: string;
  vendor_id: string;
  vendor_name: string;
}

export interface MarketMeta {
  cities: Record<string, { state: string; lat: number; lon: number }>;
  product_types: Record<string, { label: string; unit: string; hsn: string; gst_pct: number; aliases: string[] }>;
  freight_model: Record<string, unknown>;
  vendor_count: number;
  organisation: string;
}

const qs = (p: Record<string, string | undefined>) => {
  const s = new URLSearchParams(Object.entries(p).filter(([, v]) => v) as [string, string][]).toString();
  return s ? `?${s}` : "";
};

export const kaya = {
  health: () => request<{ status: string; llm_model: string; llm_provider: string; llm_available: boolean; offline_mode: boolean }>("/health", { timeoutMs: 4000 }),
  thread: (user: string) => request<ChatView>(`/assistant/thread${qs({ user })}`),
  send: (actor: Actor, text: string, site?: string | null, attachments: string[] = []) =>
    request<ChatView>("/assistant/message", { ...post({ actor, text, site: site ?? null, attachments }), timeoutMs: 60000 }),
  upload: (user: string, files: File[]) => {
    const fd = new FormData();
    fd.append("user", user);
    files.forEach((f) => fd.append("files", f, f.name));
    return request<Attachment[]>("/uploads", { method: "POST", body: fd, timeoutMs: 60000 });
  },
  decide: (actor: Actor, gateId: string, decision: "approve" | "reject", data: Record<string, unknown> = {}) =>
    request<ChatView>(`/assistant/gates/${gateId}`, post({ actor, decision, data })),
  ai: () => request<{ enabled: boolean; available: boolean; chat_model: string; polish_model: string; runtime: string; polish_queue: number;
    learned_items: { key: string; label: string; unit: string; hsn: string; gst_pct: number; reference_price: number; domain: string; source: string }[] }>("/assistant/ai", { timeoutMs: 5000 }),
  setAi: (actor: Actor, enabled: boolean) => request<{ enabled: boolean; available: boolean }>("/assistant/ai", post({ actor, enabled })),
  clearChat: (user: string) => request<{ ok: boolean; hidden: number }>(`/assistant/clear${qs({ user })}`, { method: "POST" }),
  restoreChat: (user: string) => request<{ ok: boolean }>(`/assistant/restore${qs({ user })}`, { method: "POST" }),
  markRead: (user: string) => request<{ ok: boolean }>(`/assistant/read${qs({ user })}`, { method: "POST" }),
  inquiries: (user?: string) => request<InquirySummary[]>(`/inquiries${qs({ user })}`),
  inquiry: (id: string) => request<Inquiry>(`/inquiries/${encodeURIComponent(id)}`),
  deleteInquiries: (actor: Actor, ids: string[]) =>
    request<{ deleted: string[]; skipped: { id: string; reason: string }[] }>(`/inquiries/delete`, post({ actor, ids })),
  vendorThread: (id: string, vid: string) => request<Thread>(`/inquiries/${encodeURIComponent(id)}/threads/${encodeURIComponent(vid)}`),
  writeToVendor: (actor: Actor, id: string, vid: string, text: string, attachments: string[] = []) =>
    request<{ ok: boolean; note: string; thread: Thread }>(`/inquiries/${encodeURIComponent(id)}/threads/${encodeURIComponent(vid)}/messages`, post({ actor, text, attachments })),
  orders: () => request<Order[]>("/orders"),
  chats: () => request<ChatSummary[]>("/chats"),
  chat: (key: string) => request<ChatDetail>(`/chats/detail${qs({ key })}`),
  activity: (limit = 150) => request<ActivityRow[]>(`/activity?limit=${limit}`),
  meta: () => request<MarketMeta>("/market/meta"),
  vendors: (p: { q?: string; city?: string; product_type?: string; kind?: string } = {}) => request<VendorListRow[]>(`/market/vendors${qs(p)}`),
  vendor: (id: string, toCity?: string) => request<VendorDetail>(`/market/vendors/${encodeURIComponent(id)}${qs({ to_city: toCity })}`),
  clock: () => request<Clock>("/market/clock"),
  setClock: (actor: Actor, body: { advance_days?: number; one_day_real_seconds?: number; paused?: boolean }) =>
    request<Clock>("/market/clock", post({ actor, ...body })),
  searchKeys: () => request<{ providers: SearchProvider[]; sources: string[]; online_enabled: boolean }>("/assistant/search-keys"),
  setSearchKey: (actor: Actor, provider: SearchProvider["provider"], key: string | null) =>
    request<{ providers: SearchProvider[]; sources: string[]; online_enabled: boolean }>("/assistant/search-keys",
      { method: "PUT", headers: { "content-type": "application/json" }, body: JSON.stringify({ actor, provider, key }) }),
  testSearchKey: (actor: Actor, provider: SearchProvider["provider"]) =>
    request<{ ok: boolean; message: string }>("/assistant/search-keys/test", { ...post({ actor, provider }), timeoutMs: 40000 }),
  findReviews: (actor: Actor, vid: string, refresh = false) =>
    request<ReviewLookup>(`/market/vendors/${encodeURIComponent(vid)}/find-reviews`, { ...post({ actor, refresh }), timeoutMs: 120000 }),
  findReviewsAll: (actor: Actor) => request<LookupBatch>("/market/online/find-reviews", post({ actor })),
  findReviewsStatus: () => request<LookupBatch>("/market/online/find-reviews"),
  addEvidence: (actor: Actor, vid: string, text: string, source?: string, url?: string) =>
    request<{ entry: EvidenceEntry; vendor_rating: number; rating_basis: string; trust_score: number }>(
      `/market/vendors/${encodeURIComponent(vid)}/evidence`, { ...post({ actor, text, source: source || null, url: url || null }), timeoutMs: 90000 }),
  deleteEvidence: (vid: string, eid: string) =>
    request<{ ok: boolean }>(`/market/vendors/${encodeURIComponent(vid)}/evidence/${encodeURIComponent(eid)}`, { method: "DELETE" }),
  projects: () => request<Project[]>("/projects"),
  createProject: (actor: Actor, fields: Record<string, unknown>) => request<Project>("/projects", post({ actor, fields })),
  updateProject: (actor: Actor, id: string, fields: Record<string, unknown>, force = false) =>
    request<Project>(`/projects/${encodeURIComponent(id)}`, { method: "PATCH", headers: { "content-type": "application/json" }, body: JSON.stringify({ actor, fields, force }) }),
  projectHistory: (id: string) => request<ProjectChange[]>(`/projects/${encodeURIComponent(id)}/history`),
  project: (id: string) => request<Omit<Project, "orders"> & { orders: Order[]; order_count?: number; inquiries: InquirySummary[]; map_url: string;
    past_orders: PastOrder[]; past_summary: PastSummary }>(
    `/projects/${encodeURIComponent(id)}`),
  portalVendors: () => request<PortalVendor[]>("/portal/vendors"),
  portal: (vid: string) => request<PortalView>(`/portal/${encodeURIComponent(vid)}`),
  portalMode: (actor: Actor, vid: string, human: boolean) =>
    request<{ human: boolean }>(`/portal/${encodeURIComponent(vid)}/mode`, post({ actor, human })),
  portalReply: (actor: Actor, vid: string, inquiry_id: string, action: PortalAction, text: string, fields: Record<string, unknown> = {}) =>
    request<PortalView>(`/portal/${encodeURIComponent(vid)}/reply`, post({ actor, inquiry_id, action, text, fields })),
  reset: (actor: Actor) => request<{ ok: boolean }>("/market/reset", post(actor)),
};

// ── formatting ────────────────────────────────────────────────────────────
export function inr(x: number | null | undefined, paise = false): string {
  if (x === null || x === undefined || Number.isNaN(x)) return "—";
  return new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: paise || Math.abs(x) < 100 ? 2 : 0 }).format(x);
}

export function inrShort(x: number | null | undefined): string {
  if (x === null || x === undefined) return "—";
  if (x >= 1e7) return `₹${(x / 1e7).toFixed(2)} Cr`;
  if (x >= 1e5) return `₹${(x / 1e5).toFixed(2)} L`;
  return inr(x);
}

export const num = (x: number | null | undefined) => (x === null || x === undefined ? "—" : new Intl.NumberFormat("en-IN").format(x));

export function d(iso: string | null | undefined, time = false): string {
  if (!iso) return "—";
  const t = new Date(iso.length === 10 ? iso + "T12:00:00Z" : iso);
  if (Number.isNaN(t.getTime())) return iso;
  return t.toLocaleString("en-GB", { day: "2-digit", month: "short", year: "numeric", ...(time ? { hour: "2-digit", minute: "2-digit", hour12: false } : {}), timeZone: "UTC" });
}

/** "3 days ago" relative to the simulated clock, not the wall clock. */
export function simAgo(iso: string | null | undefined, nowIso: string | undefined): string {
  if (!iso || !nowIso) return "";
  const h = (new Date(nowIso).getTime() - new Date(iso).getTime()) / 3.6e6;
  if (h < 1) return "just now";
  if (h < 24) return `${Math.round(h)}h ago`;
  return `${Math.round(h / 24)}d ago`;
}

export const SPEC_UNITS: Record<string, string> = {
  voltage_v: " V", current_a: " A", breaking_ka: " kA", size_sqmm: " sq mm", kva: " kVA", watt: " W",
  modules: "-module", poles: "-pole", ways: "-way", cores: "-core",
};
export const specText = (s: Specs) => Object.entries(s).map(([k, v]) => `${v}${SPEC_UNITS[k] ?? ""}`).join(", ");

export interface OnlineVendorRow {
  vendor_id: string;
  name: string;
  city: string;
  address: string | null;
  distance_km: number;
  found_via: string;
  source_url: string | null;
  website: string | null;
  phone: string | null;
  email: string | null;
  pages_read: number;
  pages_blocked: number;
  sells_item: boolean | null;
  item_evidence: string | null;
  unconfirmed_from?: string | null;
  products_seen: string[];
  price: number;
  price_real: boolean;
  price_quote: string | null;
  unit: string;
  review_count: number;
  review_rating: number | null;
  review_summary: string | null;
  public_rating: PublicRating | null;
  trust_score: number;
  trust_level: TrustSummary["level"];
  real_fields: string[];
  vendor_rating: number;
  rating_basis: string;
  coverage: number;
  factors: TrustFactor[];
  supplier_check: { verdict: string; reason: string } | null;
}
