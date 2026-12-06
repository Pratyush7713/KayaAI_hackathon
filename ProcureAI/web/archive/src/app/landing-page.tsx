import Link from "next/link";
import {
  ArrowRight, Scale, ShieldCheck, Radar, BadgeCheck, CalendarClock, FileSearch, Lock, Server, Cpu,
  Quote, UserCheck, Gauge, Layers, Clock, FileWarning, Users, Workflow, CheckCircle2, Database, Network,
} from "lucide-react";
import { Logo } from "@/components/app/logo";
import { ButtonLink } from "@/components/ui/button";
import { DashboardPreview } from "@/components/landing/dashboard-preview";

const agents = [
  { icon: Scale, name: "Bid Leveling", tool: "level_vendor_bids", body: "Lines quotations up on a common scope, surfaces hidden exclusions and conditions, and never treats a missing cost as zero." },
  { icon: ShieldCheck, name: "Specification Compliance", tool: "check_technical_compliance", body: "Checks each datasheet parameter against the spec, marking compliant, deviating or missing, with document and page citations." },
  { icon: Radar, name: "Vendor & Product Discovery", tool: "discover_vendors_and_products", body: "Finds suppliers and true equivalent products, explaining exactly which parameters match and where an alternative falls short." },
  { icon: BadgeCheck, name: "Vendor Prequalification", tool: "evaluate_vendor_qualification", body: "Builds an evidence-backed scorecard for registration, certifications, safety, finances and experience. Missing evidence is never a pass." },
  { icon: CalendarClock, name: "Schedule & Delivery Risk", tool: "assess_delivery_risk", body: "Turns promised lead times and delivery history into honest arrival ranges, ranks what will really hold up the project, and suggests actions." },
];

const steps = [
  ["Capture the requirement", "Upload specs or enter them manually. Extracted parameters are shown with their source so you can correct them before anything runs."],
  ["Source vendors", "Search your private vendor database, plus public sources when you choose to go online. Public prices are kept separate from formal quotations."],
  ["Run the RFQ", "Generate the RFQ, approve distribution, and collect quotations and datasheets through the supplier portal."],
  ["Let the specialists work", "Each agent returns structured JSON with citations and a confidence score. Its output feeds the next agent."],
  ["Decide with evidence", "A ranked recommendation shows the reasons for and against each vendor. A person approves the award and the purchase order."],
  ["Track to site", "Monitor manufacturing, dispatch and arrival. Partial, damaged and late deliveries are flagged as they happen."],
];

export default function Landing() {
  return (
    <div className="bg-surface">
      {/* nav */}
      <header className="sticky top-0 z-30 border-b border-line/70 bg-surface/85 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-6">
          <Logo />
          <nav className="hidden items-center gap-7 text-sm text-ink-500 md:flex">
            <a href="#agents" className="hover:text-ink-900">Agents</a>
            <a href="#how" className="hover:text-ink-900">How it works</a>
            <a href="#private" className="hover:text-ink-900">Private AI</a>
            <a href="#trust" className="hover:text-ink-900">Evidence</a>
          </nav>
          <div className="flex items-center gap-2">
            <ButtonLink href="/login" variant="ghost" size="sm">Sign in</ButtonLink>
            <ButtonLink href="/register" size="sm">Get Started</ButtonLink>
          </div>
        </div>
      </header>

      {/* hero */}
      <section className="relative overflow-hidden">
        <div className="pointer-events-none absolute inset-x-0 top-0 h-[520px] bg-[radial-gradient(ellipse_at_top,rgba(91,108,240,0.10),transparent_60%)]" />
        <div className="relative mx-auto max-w-6xl px-6 pb-20 pt-20 md:pt-28">
          <div className="mx-auto max-w-3xl text-center">
            <span className="inline-flex items-center gap-2 rounded-full border border-line bg-surface px-3 py-1 text-xs font-medium text-ink-700 shadow-[var(--shadow-card)]">
              <Lock className="h-3.5 w-3.5 text-brand-600" /> Built for construction, infrastructure &amp; data-center procurement
            </span>
            <h1 className="mt-6 text-4xl font-semibold tracking-tight text-ink-950 md:text-6xl md:leading-[1.05]">
              Intelligent Procurement.<br />Complete Control.
            </h1>
            <p className="mx-auto mt-6 max-w-2xl text-lg leading-relaxed text-ink-500">
              Transform complex procurement into evidence-backed decisions with specialized AI agents, private intelligence, and connected workflows.
            </p>
            <div className="mt-9 flex flex-wrap justify-center gap-3">
              <ButtonLink href="/register" size="lg">Get Started <ArrowRight className="h-4 w-4" /></ButtonLink>
              <ButtonLink href="/login" size="lg" variant="outline">Explore Platform</ButtonLink>
            </div>
          </div>
          <div className="mx-auto mt-16 max-w-5xl">
            <DashboardPreview />
          </div>
        </div>
      </section>

      {/* challenge */}
      <section className="border-t border-line bg-canvas">
        <div className="mx-auto max-w-6xl px-6 py-24">
          <SectionTitle eyebrow="The procurement challenge" title="The hard parts of buying equipment are still done by hand." />
          <div className="mt-12 grid gap-4 md:grid-cols-4">
            {[
              [FileWarning, "Bids that don't compare", "Every quotation covers a different scope. Exclusions hide in the fine print, and the cheapest total is often incomplete."],
              [Layers, "Specs checked line by line", "Engineers compare datasheets against specs by hand. A missed deviation means rework on site."],
              [Clock, "Late equipment, found late", "Warning signs are scattered across schedules and purchase orders until the delay hits the critical path."],
              [Users, "Vendor knowledge in inboxes", "Supplier history, certifications and past performance live in spreadsheets and contact lists."],
            ].map(([I, t, b]) => {
              const Icon = I as typeof Clock;
              return (
                <div key={t as string} className="rounded-xl border border-line bg-surface p-6">
                  <Icon className="h-5 w-5 text-ink-400" />
                  <h3 className="mt-4 font-semibold text-ink-950">{t as string}</h3>
                  <p className="mt-2 text-sm leading-relaxed text-ink-500">{b as string}</p>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* solution */}
      <section>
        <div className="mx-auto grid max-w-6xl items-center gap-14 px-6 py-24 md:grid-cols-2">
          <div>
            <SectionTitle align="left" eyebrow="Our solution" title="Specialists, not a chatbot." />
            <p className="mt-5 text-ink-500">
              KiviAI is a procurement workspace backed by a suite of specialist agents. Each agent does one job deeply and
              returns structured, cited output, so its result feeds the next agent and every step can be audited.
            </p>
            <p className="mt-4 text-ink-500">
              We don&apos;t train a foundation model from scratch. KiviAI uses existing <b className="text-ink-900">open-weight LLMs</b>{" "}
              (served locally with Ollama) for language understanding, combined with deterministic rules, calculations and
              validation. Language is the model&apos;s job; arithmetic, thresholds and citations are checked in code.
            </p>
          </div>
          <div className="grid gap-3">
            {[
              [Workflow, "Connected workflow", "Requirement → discovery → prequalification → RFQ → quotations → analysis → approval → PO → delivery."],
              [Network, "Callable by other agents", "Every specialist is an MCP tool and a REST endpoint, with the same input and output schemas."],
              [UserCheck, "Humans approve decisions", "Vendor selection, RFQ distribution and PO issuance always need an authorized person."],
            ].map(([I, t, b]) => {
              const Icon = I as typeof Clock;
              return (
                <div key={t as string} className="flex gap-4 rounded-xl border border-line p-5">
                  <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-brand-50 text-brand-600"><Icon className="h-[18px] w-[18px]" /></div>
                  <div>
                    <h3 className="font-semibold text-ink-950">{t as string}</h3>
                    <p className="mt-1 text-sm text-ink-500">{b as string}</p>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* agents */}
      <section id="agents" className="border-t border-line bg-ink-950 text-white">
        <div className="mx-auto max-w-6xl px-6 py-24">
          <SectionTitle dark eyebrow="Five specialized AI agents" title="Each one built to be relied on without a second check." />
          <div className="mt-14 grid gap-4 md:grid-cols-3">
            {agents.map((a) => (
              <div key={a.name} className="rounded-xl border border-white/10 bg-white/[0.03] p-6">
                <a.icon className="h-5 w-5 text-brand-200" />
                <h3 className="mt-4 font-semibold">{a.name}</h3>
                <p className="mt-2 text-sm leading-relaxed text-white/60">{a.body}</p>
                <code className="mt-4 inline-block rounded bg-white/5 px-2 py-0.5 font-mono text-[11px] text-white/50">mcp: {a.tool}</code>
              </div>
            ))}
            <div className="rounded-xl border border-dashed border-white/15 p-6">
              <Gauge className="h-5 w-5 text-brand-200" />
              <h3 className="mt-4 font-semibold">Recommendation Engine</h3>
              <p className="mt-2 text-sm leading-relaxed text-white/60">Combines all five outputs into a weighted ranking, gated on technical eligibility. It recommends; a person decides.</p>
            </div>
          </div>
        </div>
      </section>

      {/* how */}
      <section id="how">
        <div className="mx-auto max-w-6xl px-6 py-24">
          <SectionTitle eyebrow="How KiviAI works" title="From requirement to delivery, in one connected flow." />
          <ol className="mt-14 grid gap-x-8 gap-y-10 md:grid-cols-3">
            {steps.map(([t, b], i) => (
              <li key={t}>
                <span className="flex h-8 w-8 items-center justify-center rounded-full border border-line text-sm font-semibold text-brand-600 tabular">{i + 1}</span>
                <h3 className="mt-4 font-semibold text-ink-950">{t}</h3>
                <p className="mt-2 text-sm leading-relaxed text-ink-500">{b}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      {/* private */}
      <section id="private" className="border-t border-line bg-canvas">
        <div className="mx-auto grid max-w-6xl gap-12 px-6 py-24 md:grid-cols-[1fr_1.1fr]">
          <div>
            <SectionTitle align="left" eyebrow="Private AI deployment" title="Your project data never leaves your environment." />
            <p className="mt-5 text-ink-500">
              Data-center owners and government projects often can&apos;t send project data to a public cloud. KiviAI runs the
              agents, the API, the database and the model on your own server, private cloud or GPU workstation.
            </p>
            <ul className="mt-6 space-y-2.5 text-sm text-ink-700">
              {[
                "Open-weight models served locally through Ollama",
                "No OpenAI, Gemini or Claude API needed for normal operation",
                "Works fully offline once models and data are installed",
                "Cloud models are opt-in for benchmarking, and off by default",
                "One-command deployment with Docker Compose",
              ].map((x) => (
                <li key={x} className="flex gap-2"><CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />{x}</li>
              ))}
            </ul>
          </div>
          <div className="rounded-2xl border border-line bg-surface p-6 font-mono text-[12.5px] shadow-[var(--shadow-card)]">
            <p className="mb-4 font-sans text-[12px] font-medium uppercase tracking-wide text-ink-400">Deployment topology</p>
            <div className="space-y-2">
              {[
                [Server, "KiviAI web app", "Next.js · your network"],
                [Network, "FastAPI + MCP server", "procureai.backend · :8000"],
                [Cpu, "Ollama runtime", "qwen2.5 (configurable) · :11434"],
                [Database, "Local storage", "documents · runs · audit log"],
              ].map(([I, a, b]) => {
                const Icon = I as typeof Server;
                return (
                  <div key={a as string} className="flex items-center justify-between rounded-lg border border-line px-3 py-2.5">
                    <span className="flex items-center gap-2 text-ink-900"><Icon className="h-4 w-4 text-brand-600" />{a as string}</span>
                    <span className="text-ink-400">{b as string}</span>
                  </div>
                );
              })}
              <div className="mt-3 rounded-lg bg-ink-950 px-3 py-2.5 text-white/80">$ docker compose up --build</div>
              <p className="pt-1 font-sans text-[12px] text-ink-500">Live web discovery is the only feature that needs the internet. In offline mode it falls back to your cached vendor records.</p>
            </div>
          </div>
        </div>
      </section>

      {/* trust */}
      <section id="trust">
        <div className="mx-auto max-w-6xl px-6 py-24">
          <SectionTitle eyebrow="Evidence-based decision making" title="If it can't be cited, it isn't claimed." />
          <div className="mt-14 grid gap-4 md:grid-cols-3">
            {[
              [Quote, "Every finding has a source", "Each finding cites its document, page, row or record. Click the citation to open the original text with the excerpt highlighted."],
              [Gauge, "Confidence on every answer", "Each agent reports a confidence score and its reasons. Below the threshold, the decision goes to a person instead of a guess."],
              [FileSearch, "Nothing invented", "Missing values stay missing. Unverified vendors are labelled unverified. Public prices are never treated as contract prices."],
            ].map(([I, t, b]) => {
              const Icon = I as typeof Clock;
              return (
                <div key={t as string} className="rounded-xl border border-line p-6">
                  <Icon className="h-5 w-5 text-brand-600" />
                  <h3 className="mt-4 font-semibold text-ink-950">{t as string}</h3>
                  <p className="mt-2 text-sm leading-relaxed text-ink-500">{b as string}</p>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* benefits */}
      <section className="border-t border-line bg-canvas">
        <div className="mx-auto max-w-6xl px-6 py-24">
          <SectionTitle eyebrow="Benefits for procurement teams" title="Built for the people who sign the purchase order." />
          <div className="mt-12 grid gap-px overflow-hidden rounded-xl border border-line bg-line md:grid-cols-4">
            {[
              ["Procurement managers", "Comparable bids, ranked recommendations and a full approval trail."],
              ["Technical reviewers", "Parameter-level compliance with each citation one click away."],
              ["Project managers", "Delivery risk and arrival ranges tied to the project schedule."],
              ["Suppliers", "One portal for RFQs, quotations, datasheets and delivery updates."],
            ].map(([t, b]) => (
              <div key={t} className="bg-surface p-6">
                <h3 className="font-semibold text-ink-950">{t}</h3>
                <p className="mt-2 text-sm text-ink-500">{b}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* cta */}
      <section>
        <div className="mx-auto max-w-6xl px-6 py-24">
          <div className="rounded-2xl bg-ink-950 px-8 py-14 text-center text-white md:px-16">
            <h2 className="text-3xl font-semibold tracking-tight">See your next award decision, fully evidenced.</h2>
            <p className="mx-auto mt-3 max-w-xl text-white/60">Sign in with a demo account and follow a real requirement through all five specialists.</p>
            <div className="mt-8 flex flex-wrap justify-center gap-3">
              <ButtonLink href="/register" size="lg" className="bg-white text-ink-950 hover:bg-white/90">Get Started</ButtonLink>
              <ButtonLink href="/login" size="lg" variant="ghost" className="text-white hover:bg-white/10">Explore Platform <ArrowRight className="h-4 w-4" /></ButtonLink>
            </div>
          </div>
        </div>
      </section>

      <footer className="border-t border-line">
        <div className="mx-auto flex max-w-6xl flex-col gap-6 px-6 py-10 text-sm text-ink-500 md:flex-row md:items-center md:justify-between">
          <div>
            <Logo />
            <p className="mt-2 text-[13px]">Private procurement intelligence · Kaya AI Grand Challenge, Track 03.</p>
          </div>
          <div className="flex flex-wrap gap-6">
            <Link href="/login" className="hover:text-ink-900">Sign in</Link>
            <Link href="/register" className="hover:text-ink-900">Register</Link>
            <a href="#agents" className="hover:text-ink-900">Agents</a>
            <a href="#private" className="hover:text-ink-900">Private deployment</a>
          </div>
          <p className="text-[12px] text-ink-400">Demo data is synthetic. No real supplier records.</p>
        </div>
      </footer>
    </div>
  );
}

function SectionTitle({ eyebrow, title, align = "center", dark }: { eyebrow: string; title: string; align?: "center" | "left"; dark?: boolean }) {
  return (
    <div className={align === "center" ? "mx-auto max-w-2xl text-center" : ""}>
      <p className={`text-[13px] font-medium uppercase tracking-wider ${dark ? "text-brand-200" : "text-brand-600"}`}>{eyebrow}</p>
      <h2 className={`mt-3 text-3xl font-semibold tracking-tight md:text-4xl ${dark ? "text-white" : "text-ink-950"}`}>{title}</h2>
    </div>
  );
}
