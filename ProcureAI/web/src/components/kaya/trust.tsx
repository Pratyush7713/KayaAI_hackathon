import * as React from "react";
import { ShieldCheck, ShieldAlert, CheckCircle2, AlertTriangle, Globe, ExternalLink, Bot, Phone, Mail } from "lucide-react";
import { d, num, type RatingChange, type Reference, type SimMessage, type TrustCard, type ReviewAnalysis, type OnlineInfo, type PublicRating, type TrustFactor, type TrustSummary } from "@/lib/kaya";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/misc";
import { TrustTag, Stars } from "./tags";
import { cn } from "@/lib/utils";

/** How authentic a vendor is: score, why, concerns, reviews and our past orders with them. */
export function TrustPanel({ card, compact }: { card: TrustCard; compact?: boolean }) {
  const { vendor: v, trust: t } = card;
  const tone = t.level === "High" ? "green" : t.level === "Medium" ? "amber" : "red";
  return (
    <div className="space-y-4">
      <div className="flex items-center gap-4 rounded-xl border border-line px-4 py-3">
        <div className={cn("flex h-12 w-12 shrink-0 items-center justify-center rounded-xl text-lg font-semibold tabular",
          tone === "green" ? "bg-emerald-50 text-emerald-700" : tone === "amber" ? "bg-amber-50 text-amber-800" : "bg-red-50 text-red-700")}>
          {t.score}
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <TrustTag t={t.level} />
            {v.gst_verified ? <Badge tone="green">GST verified</Badge> : v.gst_verified === null ? <Badge tone="amber">GST not checked{v.gstin_stated ? ` (site states ${v.gstin_stated})` : ""}</Badge> : <Badge tone="red">GST not verified</Badge>}
            {card.online && <Badge tone="brand"><Globe className="mr-0.5 inline h-3 w-3" />Found online · simulated agent</Badge>}
            {v.certifications.map((c) => <Badge key={c}>{c}</Badge>)}
          </div>
          <p className="mt-1 text-[12.5px] text-ink-500">
            {v.established ? `Since ${v.established}` : "Year founded unknown"}{v.employees ? ` · ${num(v.employees)} staff` : ""} · {t.review_rating != null ? <>Review analysis <b className="tabular">{t.review_rating.toFixed(1)}/5</b> ({t.review_count} reviews{t.avg_rating != null ? `, stars ${t.avg_rating.toFixed(1)}` : ""})</> : <><Stars r={t.avg_rating} /> ({t.review_count} reviews)</>}
            {t.on_time_rate !== null && <> · {Math.round(t.on_time_rate * 100)}% on time with us</>}
          </p>
          <Progress className="mt-2" value={t.score} tone={tone} />
        </div>
        {t.vendor_rating != null && (
          <div className="shrink-0 text-center" title={`Rating basis: ${t.rating_basis}`}>
            <p className="text-xl font-semibold tabular">{t.vendor_rating.toFixed(1)}<span className="text-[12px] font-normal text-ink-400">/5</span></p>
            <p className="text-[10.5px] text-ink-500">vendor rating</p>
          </div>
        )}
      </div>
      {t.factors && <TrustFactorsPanel t={t} />}
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="rounded-xl border border-line px-4 py-3">
          <p className="mb-1.5 flex items-center gap-1.5 text-[12px] font-medium uppercase tracking-wide text-emerald-700"><ShieldCheck className="h-3.5 w-3.5" /> In favour</p>
          <ul className="space-y-1 text-[13px] text-ink-700">
            {(t.reasons ?? []).map((r) => <li key={r} className="flex gap-1.5"><CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" />{r}</li>)}
          </ul>
        </div>
        <div className="rounded-xl border border-line px-4 py-3">
          <p className="mb-1.5 flex items-center gap-1.5 text-[12px] font-medium uppercase tracking-wide text-red-700"><ShieldAlert className="h-3.5 w-3.5" /> Concerns</p>
          {(t.concerns ?? []).length === 0 ? <p className="text-[13px] text-ink-500">None on record.</p> : (
            <ul className="space-y-1 text-[13px] text-ink-700">
              {(t.concerns ?? []).map((r) => <li key={r} className="flex gap-1.5"><AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" />{r}</li>)}
            </ul>
          )}
          {v.flags.length > 0 && <p className="mt-2 text-[12.5px] font-medium text-red-700">Flags: {v.flags.join("; ")}</p>}
        </div>
      </div>
      {card.rating_log && card.rating_log.length > 0 && <RatingHistory log={card.rating_log} />}
      {card.references && card.references.length > 0 && <ReferencesPanel refs={card.references} />}
      {card.relationship && card.relationship.referrals > 0 && (
        <p className="rounded-lg bg-violet-50 px-3 py-2 text-[12.5px] text-violet-900">Relationship: asked for referrals {card.relationship.asked} time{card.relationship.asked > 1 && "s"}; recommended {card.relationship.referrals} supplier{card.relationship.referrals > 1 && "s"} to us.</p>
      )}
      {card.online && <OnlinePanel o={card.online} contact={v.contact} rating={card.public_rating ?? null} />}
      {t.review_analysis && t.review_analysis.review_count > 0 && <ReviewAnalysisPanel a={t.review_analysis} />}
      <div>
        <p className="mb-1.5 text-[12px] font-medium uppercase tracking-wide text-ink-500">Past orders with us</p>
        {card.history.length === 0 ? <p className="text-[13px] text-ink-500">No past orders. Trust relies on reviews and registration only.</p> : (
          <div className="overflow-hidden rounded-xl border border-line">
            <table className="w-full text-[12.5px]">
              <thead className="bg-canvas text-left text-ink-500">
                <tr><th className="px-3 py-1.5 font-medium">Order</th><th className="px-3 py-1.5 font-medium">Product</th><th className="px-3 py-1.5 font-medium">Promised</th><th className="px-3 py-1.5 font-medium">Delivered</th><th className="px-3 py-1.5 font-medium">Outcome</th></tr>
              </thead>
              <tbody className="divide-y divide-line">
                {card.history.slice(0, compact ? 4 : 20).map((h) => (
                  <tr key={h.order_ref}>
                    <td className="px-3 py-1.5 font-medium">{h.order_ref}{h.source && <Badge tone="brand" className="ml-1">this system</Badge>}</td>
                    <td className="px-3 py-1.5 text-ink-700">{h.product} × {num(h.qty)}
                      {h.project_id && <a href={`/app/projects/${h.project_id}`} className="block text-[11px] text-brand-700 hover:underline">for {h.project_name}</a>}</td>
                    <td className="px-3 py-1.5 tabular">{d(h.promised)}</td>
                    <td className="px-3 py-1.5 tabular">{h.delivered ? d(h.delivered) : "not delivered"}</td>
                    <td className="px-3 py-1.5">
                      {h.delay_days > 0 ? <Badge tone="red">{h.delay_days} days late</Badge> : <Badge tone="green">on time</Badge>}
                      {h.issue && <span className="ml-1 text-ink-500">{h.issue}</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      <div>
        <p className="mb-1.5 text-[12px] font-medium uppercase tracking-wide text-ink-500">
          Buyer reviews <span className="normal-case text-ink-400">{card.online ? "(real, copied from the source pages)" : "(synthetic sample data)"}</span>
        </p>
        {card.reviews.length === 0 && <p className="text-[13px] text-ink-500">{card.online ? "No review text found online for this business. It is unrated, not rated low." : "No reviews."}</p>}
        <div className="space-y-2">
          {card.reviews.slice(0, compact ? 3 : 14).map((r, i) => {
            const pr = t.review_analysis?.per_review.find((x) => x.id && x.id === r.id);
            return (
              <div key={i} className="rounded-lg border border-line px-3 py-2 text-[13px]">
                <div className="flex items-center justify-between gap-2">
                  {r.rating != null ? <Stars r={r.rating} /> : <span className="text-[11.5px] text-ink-400">no stars given</span>}
                  <span className="text-[11.5px] text-ink-400">{r.by}{r.date ? ` · ${d(r.date)}` : ""}{r.source && <> · <a href={r.source} target="_blank" rel="noreferrer" className="text-brand-700 hover:underline">source</a></>}</span>
                </div>
                <p className="mt-0.5 text-ink-700">{r.text}</p>
                {pr && (Object.keys(pr.aspects).length > 0 || pr.flags.length > 0) && (
                  <div className="mt-1 flex flex-wrap gap-1">
                    {Object.entries(pr.aspects).map(([a, p]) => <Badge key={a} tone={p > 0 ? "green" : "red"}>{p > 0 ? "+" : "−"} {ASPECT_SHORT[a] ?? a}</Badge>)}
                    {pr.flags.filter((f) => FLAG_SHORT[f]).map((f) => <Badge key={f} tone="red">⚑ {FLAG_SHORT[f]}</Badge>)}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}

const ASPECT_SHORT: Record<string, string> = {
  quality: "quality", delivery: "delivery", pricing: "pricing/honesty", communication: "communication",
  documentation: "documents", packaging: "packaging", after_sales: "after-sales",
};
const FLAG_SHORT: Record<string, string> = {
  counterfeit: "counterfeit", advance_lost: "advance lost", extra_money: "extra money demanded", quality_failure: "failures at site",
  damage: "transit damage", docs: "invoice/GST issue",
};

/** What buyers actually wrote, read aspect by aspect: the rating behind the trust score. */
export function ReviewAnalysisPanel({ a }: { a: ReviewAnalysis }) {
  const aspects = Object.entries(a.aspects).sort((x, y) => y[1].mentions - x[1].mentions);
  const tone = (r: number) => (r >= 3.8 ? "green" : r >= 2.8 ? "amber" : "red");
  return (
    <div className="rounded-xl border border-line px-4 py-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p className="text-[12px] font-medium uppercase tracking-wide text-ink-500">Review analysis</p>
        <p className="text-[12px] text-ink-500">
          {a.review_count} reviews · confidence {a.confidence}{a.llm_labelled > 0 && ` · ${a.llm_labelled} read with the local AI model`}
        </p>
      </div>
      <div className="mt-1.5 flex items-center gap-4">
        <div className={cn("rounded-lg px-3 py-1.5 text-center", a.rating == null ? "bg-canvas" : tone(a.rating) === "green" ? "bg-emerald-50" : tone(a.rating) === "amber" ? "bg-amber-50" : "bg-red-50")}>
          <p className="text-xl font-semibold tabular">{a.rating?.toFixed(1) ?? "–"}</p>
          <p className="text-[10.5px] text-ink-500">from the text</p>
        </div>
        <div className="text-[12.5px] text-ink-600">
          {a.stated_avg != null && <p>Stars given: <Stars r={a.stated_avg} /></p>}
          <p className="mt-0.5 text-ink-700">{a.summary}</p>
        </div>
      </div>
      {aspects.length > 0 && (
        <div className="mt-3 grid gap-x-6 gap-y-1.5 sm:grid-cols-2">
          {aspects.map(([k, x]) => (
            <div key={k} title={x.evidence.map((e) => `${e.polarity > 0 ? "+" : "−"} ${e.quote}`).join("\n")}>
              <div className="flex justify-between text-[12px]"><span className="text-ink-700">{x.label}</span><span className="tabular text-ink-500">{x.rating.toFixed(1)} · {x.positive}+ / {x.negative}−</span></div>
              <Progress value={(x.rating / 5) * 100} tone={tone(x.rating)} />
            </div>
          ))}
        </div>
      )}
      {a.flags.filter((f) => f.severity >= 1.2).length > 0 && (
        <div className="mt-3 space-y-1.5">
          {a.flags.filter((f) => f.severity >= 1.2).map((f) => (
            <div key={f.code} className={cn("rounded-lg px-2.5 py-1.5 text-[12.5px]", f.severity >= 2 ? "bg-red-50 text-red-800" : "bg-amber-50 text-amber-900")}>
              <b>⚑ {f.label}</b> · {f.count} review{f.count > 1 ? "s" : ""}
              <p className="mt-0.5 text-[12px] opacity-90">“{f.quotes[0]?.text}” <span className="opacity-70">({f.quotes[0]?.by}{f.quotes[0]?.date ? `, ${d(f.quotes[0].date)}` : ""})</span></p>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

/** A business found online: where each fact came from, what is real and what its simulated agent told us. */
export function OnlinePanel({ o, contact, rating }: { o: OnlineInfo; contact?: Record<string, string | null>; rating: PublicRating | null }) {
  return (
    <div className="rounded-xl border border-brand-200 bg-brand-50/30 px-4 py-3">
      <p className="flex items-center gap-1.5 text-[12px] font-medium uppercase tracking-wide text-brand-800"><Globe className="h-3.5 w-3.5" /> Found online</p>
      <p className="mt-1 text-[12.5px] text-ink-700">
        A real business found via <b>{o.found_via}</b>
        {o.source_url && <> (<a href={o.source_url} target="_blank" rel="noreferrer" className="text-brand-700 hover:underline">listing <ExternalLink className="inline h-3 w-3" /></a>)</>}
        {o.found_at && <> on {d(o.found_at)}</>}. It has <b>not</b> been contacted: an agent simulates it for quotes and negotiation.
      </p>
      <div className="mt-2 grid gap-1 text-[12.5px] sm:grid-cols-2">
        {contact?.website && <p><Globe className="mr-1 inline h-3.5 w-3.5 text-ink-400" /><a href={contact.website} target="_blank" rel="noreferrer" className="text-brand-700 hover:underline">{contact.website.replace(/^https?:\/\//, "").replace(/\/$/, "")}</a></p>}
        {contact?.phone && <p><Phone className="mr-1 inline h-3.5 w-3.5 text-ink-400" />{contact.phone}</p>}
        {contact?.email && <p><Mail className="mr-1 inline h-3.5 w-3.5 text-ink-400" />{contact.email}</p>}
        {contact?.address && <p className="sm:col-span-2 text-ink-600">{contact.address}</p>}
      </div>
      {o.item_evidence && <p className="mt-1.5 text-[12.5px]">Their site shows the item: <i>“{o.item_evidence}”</i></p>}
      {!o.item_evidence && o.products_seen.length > 0 && <p className="mt-1.5 text-[12.5px]">Products seen on their site: {o.products_seen.slice(0, 3).join("; ")}</p>}
      {rating && <p className="mt-1 text-[12.5px]">Public rating: <Stars r={(rating.value * 5) / (rating.best || 5)} /> from {num(rating.count)} ratings (<a href={rating.source} target="_blank" rel="noreferrer" className="text-brand-700 hover:underline">source</a>)</p>}
      <div className="mt-2 flex flex-wrap gap-1">
        {o.real_fields.map((f) => <Badge key={f} tone="green">real: {f.replace("_", " ")}</Badge>)}
        {o.simulated_fields.map((f) => <Badge key={f}>simulated: {f}</Badge>)}
      </div>
      <p className="mt-1.5 text-[11.5px] text-ink-500">
        Pages read: {o.pages_read.length || "none"}{o.pages_blocked.length > 0 && ` · not read: ${o.pages_blocked.map((p) => p.why).join(", ")}`}
      </p>
      {o.discovery_chat.length > 0 && (
        <div className="mt-3">
          <p className="mb-1 flex items-center gap-1.5 text-[12px] font-medium text-ink-600"><Bot className="h-3.5 w-3.5" /> Our agent ↔ their simulated agent (filling in what the website didn&apos;t say)</p>
          <div className="space-y-1.5">
            {o.discovery_chat.map((m, i) => (
              <div key={i} className={cn("max-w-[90%] rounded-lg px-3 py-2 text-[12.5px]", m.from === "buyer" ? "ml-auto bg-ink-900 text-white" : "bg-surface border border-line")}>
                <p className={cn("mb-0.5 text-[11px]", m.from === "buyer" ? "text-white/60" : "text-ink-400")}>{m.name} · {d(m.at, true)} · simulated</p>
                {m.text}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

const SOURCE_TONE: Record<TrustFactor["source"], "green" | "amber" | "neutral" | "brand" | "slate"> = {
  real: "green", "our records": "brand", synthetic: "slate", claimed: "amber", unknown: "neutral", "n/a": "neutral",
};

/** Where the trust score comes from: each factor, its weight, what we found and whether that evidence is real. */
export function TrustFactorsPanel({ t, compact }: { t: Pick<TrustSummary, "factors" | "coverage" | "rating_basis" | "penalty">; compact?: boolean }) {
  const fs = (t.factors ?? []).filter((f) => f.applicable !== false);
  return (
    <div className="rounded-xl border border-line px-4 py-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p className="text-[12px] font-medium uppercase tracking-wide text-ink-500">Trust factors</p>
        <p className="text-[11.5px] text-ink-500">
          {t.coverage != null && <>evidence for {Math.round(t.coverage * 100)}% of the weight · </>}rating from {t.rating_basis}
          {t.penalty ? ` · −${t.penalty} for red flags` : ""}
        </p>
      </div>
      <div className={cn("mt-2 grid gap-x-6 gap-y-2", !compact && "sm:grid-cols-2")}>
        {fs.map((f) => (
          <div key={f.key}>
            <div className="flex items-center justify-between gap-2 text-[12px]">
              <span className="text-ink-700">{f.label} <span className="text-ink-400">· weight {f.weight}</span></span>
              <Badge tone={SOURCE_TONE[f.source]}>{f.known ? f.source : "unknown"}</Badge>
            </div>
            <Progress value={f.score * 100} tone={!f.known ? "amber" : f.score >= 0.65 ? "green" : f.score >= 0.45 ? "amber" : "red"} />
            <p className="mt-0.5 text-[11.5px] text-ink-500">{f.known ? f.evidence.join("; ") : `${f.evidence[0] ?? "no evidence"}: counted as slightly below average`}</p>
          </div>
        ))}
      </div>
    </div>
  );
}

/** Simulated chat bubbles (our buyer on the right). */
export function SimChat({ chat }: { chat: SimMessage[] }) {
  return (
    <div className="space-y-1.5">
      {chat.map((m, i) => (
        <div key={i} className={cn("max-w-[90%] whitespace-pre-line rounded-lg px-3 py-2 text-[12.5px]", m.from === "buyer" ? "ml-auto bg-ink-900 text-white" : "border border-line bg-surface")}>
          <p className={cn("mb-0.5 text-[11px]", m.from === "buyer" ? "text-white/60" : "text-ink-400")}>{m.name} · simulated</p>
          {m.text}
        </div>
      ))}
    </div>
  );
}

/** Ratings move with every delivered order. */
export function RatingHistory({ log }: { log: RatingChange[] }) {
  return (
    <div className="rounded-xl border border-line px-4 py-3">
      <p className="text-[12px] font-medium uppercase tracking-wide text-ink-500">Rating history (our orders)</p>
      <ul className="mt-1.5 space-y-1 text-[12.5px]">
        {[...log].reverse().map((e) => {
          const up = e.rating_after > e.rating_before || (e.rating_after === e.rating_before && e.score_after > e.score_before);
          const down = e.rating_after < e.rating_before || (e.rating_after === e.rating_before && e.score_after < e.score_before);
          return (
            <li key={e.order_ref + e.at} className="flex flex-wrap items-center gap-2">
              <span className={cn("font-semibold tabular", up ? "text-emerald-700" : down ? "text-red-700" : "text-ink-500")}>{up ? "▲" : down ? "▼" : "■"} {e.rating_before.toFixed(1)} → {e.rating_after.toFixed(1)}</span>
              <span className="text-ink-500">trust {e.score_before} → {e.score_after}</span>
              <span className="text-ink-700">{e.order_ref}: {e.reason}</span>
              <span className="text-[11.5px] text-ink-400">{d(e.at)}</span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

const REL_TEXT: Record<string, string> = { bought: "bought from them", customers: "their customers buy there", friend: "friend of the owner", heard: "only heard of them" };

/** Word of mouth: what referrers and customers said (simulated conversations). */
export function ReferencesPanel({ refs }: { refs: Reference[] }) {
  const [open, setOpen] = React.useState<number | null>(null);
  return (
    <div className="rounded-xl border border-violet-200 bg-violet-50/30 px-4 py-3">
      <p className="text-[12px] font-medium uppercase tracking-wide text-violet-800">References · simulated conversations</p>
      <ul className="mt-1.5 space-y-1.5 text-[12.5px]">
        {refs.map((r, i) => (
          <li key={i}>
            <div className="flex flex-wrap items-center gap-1.5">
              <Badge tone={r.kind === "customer" ? "blue" : "violet"}>{r.kind === "customer" ? "customer" : "referrer"}</Badge>
              <b>{r.name}</b>
              <span className="text-ink-500">{r.kind === "customer" ? `${r.role} at ${r.org}${r.via ? ` · contact from ${r.via}` : ""}` : REL_TEXT[r.relation ?? ""] ?? ""}</span>
              <span className="text-ink-600">· {r.answers.on_time ? "on time" : `${r.answers.days_late} d late`} · quality {r.answers.quality}/5 · behaviour {r.answers.behaviour}/5{r.answers.extra_money ? " · ⚑ extra money asked" : ""}</span>
              {r.conversation && <button className="text-brand-700 hover:underline" onClick={() => setOpen(open === i ? null : i)}>{open === i ? "hide" : "conversation"}</button>}
            </div>
            {open === i && r.conversation && <div className="mt-1.5"><SimChat chat={r.conversation} /></div>}
          </li>
        ))}
      </ul>
    </div>
  );
}
