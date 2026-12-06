/**
 * Deterministic question router for the AI Assistant.
 *
 * It maps a question to an intent and answers ONLY from structured agent outputs
 * (pipeline result) or backend tools (discovery agent). It never generates facts.
 * A local-LLM conversational layer can later replace `classify` without changing
 * the answer builders, which keep every claim tied to a cited agent output.
 */
import type { PipelineResult, EvidenceReference, AgentRunResult, VendorDiscoveryOutput } from "./api/types";
import { api } from "./api/client";
import { emptyDraft, toRequirement } from "./requirement";
import { formatMoney, humanize } from "./utils";

export type Intent = "find_suppliers" | "compare_quotes" | "compliance" | "missing_certs" | "delivery_risk" | "explain_rank" | "recommendation" | "unknown";

export interface AnswerTable {
  columns: string[];
  rows: (string | number | null)[][];
}

export interface Answer {
  intent: Intent;
  text: string;
  bullets?: string[];
  table?: AnswerTable;
  evidence: EvidenceReference[];
  confidence?: { score: number; level: "HIGH" | "MEDIUM" | "LOW" | "INSUFFICIENT"; human_review_required: boolean };
  agents: { name: string; run_id?: string; status: string; duration_ms?: number | null }[];
  actions: { label: string; href: string }[];
  limitations?: string[];
}

export function classify(q: string): Intent {
  const s = q.toLowerCase();
  if (/(find|search|discover|source|suppliers? for|vendors? for)/.test(s) && /(supplier|vendor|manufacturer|source)/.test(s)) return "find_suppliers";
  if (/why .* (rank|above|over|better|higher)|explain .*rank|ranked/.test(s)) return "explain_rank";
  if (/(missing|lack).*(cert|document|evidence)|certif.*missing/.test(s)) return "missing_certs";
  if (/\b(delivery|delays?|late|lead.?times?|schedule|risks?)\b/.test(s)) return "delivery_risk";
  if (/(meet|meets|comply|compliant|compliance|spec)/.test(s)) return "compliance";
  if (/(compare|comparison|level|cheapest|lowest|price|quotation|bid)/.test(s)) return "compare_quotes";
  if (/(recommend|award|who should|best vendor|select)/.test(s)) return "recommendation";
  return "unknown";
}

const agent = (name: string, r: AgentRunResult<unknown>) => ({ name, run_id: r.run_id, status: r.status, duration_ms: r.meta.duration_ms });

export async function answer(q: string, p: PipelineResult | null): Promise<Answer> {
  const intent = classify(q);
  if (intent === "find_suppliers") return findSuppliers(q);
  if (!p)
    return {
      intent, text: "No agent analysis is available yet, so I can't answer this from evidence. Run the agents first.", evidence: [], agents: [],
      actions: [{ label: "Open Bid Comparison", href: "/app/bid-comparison" }],
    };
  const s = p.steps;
  switch (intent) {
    case "compare_quotes": {
      const r = s.bid_leveling;
      const bids = [...r.result.leveled_bids].sort((a, b) => (a.comparable_total ?? Infinity) - (b.comparable_total ?? Infinity));
      return {
        intent,
        text: `${bids.length} quotations were leveled to a common scope. ${r.result.award_rationale.join(" ")}`,
        table: {
          columns: ["Vendor", "Evaluated cost", "Complete?", "Delivery", "Warranty", "Exclusions"],
          rows: bids.map((b) => [b.vendor_name, formatMoney(b.comparable_total), b.comparable_total_known ? "Yes" : `No – unknown: ${b.unknown_cost_components.join(", ")}`, `${b.delivery_days ?? "?"} d`, `${b.warranty_months ?? "?"} mo`, b.exclusions.join(", ") || "None"]),
        },
        bullets: r.result.missing_information,
        evidence: bids.flatMap((b) => b.evidence),
        confidence: r.confidence,
        agents: [agent("Bid Leveling Agent", r)],
        actions: [{ label: "Open side-by-side comparison", href: "/app/bid-comparison" }],
      };
    }
    case "compliance": {
      const r = s.technical_compliance;
      const ok = r.result.reports.filter((x) => x.eligible);
      const bad = r.result.reports.filter((x) => !x.eligible);
      return {
        intent,
        text: ok.length ? `${ok.map((x) => x.vendor_name).join(", ")} meet all mandatory specified parameters on the evidence provided.` : "No vendor meets all mandatory parameters on the evidence provided.",
        bullets: bad.map((x) => `${x.vendor_name}: ${x.parameters.filter((p) => p.status !== "COMPLIANT").map((p) => `${humanize(p.parameter)} – ${p.explanation}`).join("; ")}`),
        evidence: r.result.reports.flatMap((x) => x.parameters.filter((p) => p.status !== "COMPLIANT").flatMap((p) => p.evidence)).concat(ok.flatMap((x) => x.parameters.flatMap((p) => p.evidence)).slice(0, 4)),
        confidence: r.confidence,
        agents: [agent("Specification Compliance Agent", r)],
        actions: [{ label: "Review line-by-line compliance", href: "/app/compliance" }],
      };
    }
    case "missing_certs": {
      const r = s.vendor_prequalification;
      const rows = r.result.scorecards.filter((c) => c.missing_evidence.length);
      return {
        intent,
        text: rows.length ? `${rows.length} vendor(s) have criteria without supporting evidence. Missing evidence is flagged, not treated as failure.` : "Every vendor has evidence for every evaluated criterion.",
        table: { columns: ["Vendor", "Missing evidence", "Score"], rows: rows.map((c) => [c.vendor_name, c.missing_evidence.map(humanize).join(", "), c.score]) },
        evidence: r.result.scorecards.flatMap((c) => c.criteria.flatMap((x) => x.evidence)).slice(0, 6),
        confidence: r.confidence,
        agents: [agent("Vendor Prequalification Agent", r)],
        actions: [{ label: "Open qualification scorecards", href: "/app/qualification" }],
      };
    }
    case "delivery_risk": {
      const r = s.delivery_risk;
      const hi = r.result.risks.filter((x) => x.risk_category === "HIGH" || x.risk_category === "CRITICAL");
      return {
        intent,
        text: hi.length ? `${hi.length} item(s) carry high or critical delivery risk. ${r.result.summary}` : `No high-risk items. ${r.result.summary}`,
        table: { columns: ["Vendor", "Risk", "Promised", "Expected range", "Why"], rows: r.result.risks.map((x) => [x.vendor_name, x.risk_category, x.promised_delivery_days != null ? `${x.promised_delivery_days} d` : "missing", x.lead_time?.expected_arrival_window ?? "—", x.explanation]) },
        bullets: hi.flatMap((x) => x.recommended_actions.map((a) => `${x.vendor_name}: ${a}`)),
        evidence: hi.flatMap((x) => [...x.evidence, ...(x.lead_time?.evidence ?? [])]),
        confidence: r.confidence,
        agents: [agent("Schedule & Delivery Risk Agent", r)],
        actions: [{ label: "Open delivery risk register", href: "/app/delivery-risk" }],
      };
    }
    case "explain_rank": {
      const r = s.recommendation;
      const ranked = r.result.ranked_vendors;
      const ql = q.toLowerCase();
      const named = ranked.filter((v) => v.vendor_name.toLowerCase().split(/\s+/).some((w) => w.length > 3 && ql.includes(w)));
      const [a, b] = named.length >= 2 ? [...named].sort((x, y) => x.rank - y.rank) : [ranked[0], ranked[1]];
      if (!a || !b) return { intent, text: "There aren't two ranked vendors to compare.", evidence: [], agents: [agent("Recommendation Engine", r)], actions: [] };
      const dims = [["technical_score", "Technical"], ["commercial_score", "Commercial"], ["delivery_score", "Delivery"], ["qualification_score", "Qualification"]] as const;
      return {
        intent,
        text: `${a.vendor_name} (#${a.rank}, ${a.overall_score.toFixed(1)}) ranks above ${b.vendor_name} (#${b.rank}, ${b.overall_score.toFixed(1)}).${!b.eligible ? ` ${b.vendor_name} is not eligible: it failed the technical gate.` : ""}`,
        table: { columns: ["Dimension", a.vendor_name, b.vendor_name, "Difference"], rows: dims.map(([k, l]) => [l, a[k].toFixed(0), b[k].toFixed(0), (a[k] - b[k]).toFixed(0)]) },
        bullets: [...a.reasons_for.map((x) => `${a.vendor_name} +: ${x}`), ...b.reasons_against.map((x) => `${b.vendor_name} −: ${x}`)],
        evidence: [...a.evidence, ...b.evidence],
        confidence: r.confidence,
        agents: [agent("Recommendation Engine", r)],
        actions: [{ label: "Open recommendations", href: "/app/recommendations" }],
        limitations: named.length < 2 ? ["I couldn't match two vendor names in your question, so I compared ranks #1 and #2."] : undefined,
      };
    }
    case "recommendation": {
      const r = s.recommendation;
      return {
        intent,
        text: `${r.result.summary}. This is a recommendation only; a Procurement Manager must approve the award.`,
        bullets: r.result.missing_information,
        evidence: r.result.evidence,
        confidence: r.confidence,
        agents: Object.entries(s).map(([k, v]) => agent(humanize(k), v)),
        actions: [{ label: "Review & decide", href: "/app/recommendations" }],
      };
    }
    default:
      return {
        intent,
        text: "I can only answer from the agents' structured outputs, and none of them cover this question. I won't guess.",
        bullets: ["Find suppliers for <product>", "Compare the quotations received", "Which supplier meets all technical specifications?", "Identify missing vendor certifications", "Which items have high delivery risks?", "Explain why <vendor A> is ranked above <vendor B>"],
        evidence: [], agents: [], actions: [],
      };
  }
}

async function findSuppliers(q: string): Promise<Answer> {
  const m = q.toLowerCase().match(/(?:for|of)\s+(?:\d+\s+)?([a-z][a-z0-9\s\-]+?)(?:\?|$|\s+in\s|\s+with\s)/);
  let term = (m?.[1] ?? q).trim().replace(/(ch|sh|x)es$/, "$1").replace(/([^s])s$/, "$1");
  term = term.replace(/^(some|the|a|an)\s+/, "");
  const d = emptyDraft("ADHOC");
  d.product = term;
  d.category = term;
  d.quantity = (q.match(/\b(\d+)\b/)?.[1]) ?? "1";
  let r: AgentRunResult<VendorDiscoveryOutput>;
  try {
    r = await api.discovery({ requirement: toRequirement(d, "ASSISTANT-QUERY"), mode: "offline" });
  } catch {
    return { intent: "find_suppliers", text: "The discovery agent is unreachable (API offline), so I can't search vendors right now.", evidence: [], agents: [], actions: [] };
  }
  const v = r.result.vendors;
  return {
    intent: "find_suppliers",
    text: v.length ? `The discovery agent found ${v.length} supplier(s) matching “${term}” in the local vendor database.` : `No supplier matching “${term}” exists in the local vendor database. I won't suggest unverified companies.`,
    table: v.length ? { columns: ["Company", "Type", "Location", "Claimed certifications"], rows: v.map((x) => [x.company_name, x.role, x.location ?? "—", x.certifications.join(", ") || "—"]) } : undefined,
    evidence: v.flatMap((x) => x.sources),
    confidence: r.confidence,
    agents: [agent("Vendor & Product Discovery Agent", r)],
    actions: [{ label: "Open Vendor Discovery", href: `/app/discovery?q=${encodeURIComponent(term)}` }],
    limitations: r.result.limitations,
  };
}
