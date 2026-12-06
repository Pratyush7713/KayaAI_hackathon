# KayaAI (ProcureAI)

**An internal procurement assistant for our centres and head office.** You tell it what to buy in plain words; it finds trustworthy vendors, drafts the RFQ, negotiates with each vendor's agent, splits large orders, places the purchase orders after approval and chases deliveries by itself.
Kaya AI Grand Challenge, **Track 03: Vertical Agents (Amber sub-agents)**

- **Internal only.** The website is for our workers, organisers and administrators. Every vendor is represented by **its own software agent** on the server, and a test **Vendor Portal** (`/portal`) lets a person take over any vendor and reply themselves, so KayaAI is tested against real people too, not only simulated agents.
- **Vendor database** (`data/market/vendors.json`): 78 synthetic vendors in 33 real Indian cities, 541 product listings (101 vendors and 580 listings once the 23 real businesses found online are added) with stock, list price, bulk discounts, dispatch time, capacity, reviews and past orders with us. Each vendor's **lowest acceptable price, negotiation style and real reliability are private to that vendor's agent.** The buyer side never sees them.
- **Approvals.** Sending an RFQ and placing orders always need a **Procurement Manager**, by button or by replying *yes*.
- **Simulated time.** Vendors take days to quote and deliver. A business clock (default *1 day = 2 minutes*, with fast-forward) drives quotations, negotiation rounds, purchase-order acknowledgements and delivery check-ins, even when nobody is in the chat.
- Six specialist agents from the first version (bid leveling, compliance, discovery, prequalification, delivery risk, recommendation) are still available over REST and MCP.

Runs fully offline, except an online supplier search that runs only after you approve it in the chat.

---

## Quick start

```bash
cd ProcureAI
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# data/market/vendors.json ships with the repo. Only to regenerate it, run all three, in this order:
#   python scripts/build_vendor_db.py && python scripts/build_reviews.py && python scripts/build_buyer_stats.py
uvicorn procureai.backend.main:app --port 8000     # API + background clock

cd web && npm install && npm run build && npx next start -p 3000   # or: npm run dev
# NEXT_PUBLIC_API_URL defaults to http://localhost:8000

PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 pytest -q tests   # 145 tests, about 25 s
python -m procureai.mcp_servers.server             # MCP server (stdio)
python scripts/mcp_demo.py                         # connect as an MCP client and print answers with sources and confidence
```

### Conversational AI (optional, local)

The chat answers greetings and general questions, and understands items that are not in the catalogue, using a local model via [Ollama](https://ollama.com). Nothing leaves the machine. Without Ollama everything still works (rules and templates only).

```bash
# no-sudo install used on the dev laptop: ~/.local/ollama
mkdir -p ~/.local/ollama && cd ~/.local/ollama
curl -L https://ollama.com/download/ollama-linux-amd64.tar.zst | tar --zstd -x
OLLAMA_MODELS=$HOME/.local/ollama/models OLLAMA_KEEP_ALIVE=30m OLLAMA_FLASH_ATTENTION=1 OLLAMA_KV_CACHE_TYPE=q8_0 nohup ./bin/ollama serve > serve.log 2>&1 &
./bin/ollama pull qwen2.5:7b      # 4.7 GB, best quality (fits a 6 GB GPU)
./bin/ollama pull qwen2.5:3b      # 1.9 GB, faster but weaker
```

KayaAI picks `KAYA_CHAT_MODEL` if set, otherwise `qwen2.5:7b`, otherwise `qwen2.5:3b`. `KAYA_LLM=off` switches the model off at start-up; **Settings → AI infrastructure → Switch AI off** does it live, without a restart (admin or procurement manager). Status: **Settings → AI infrastructure**, or `GET /assistant/ai`.

Or with Docker:

```bash
docker compose up --build
docker compose exec ollama ollama pull qwen2.5:7b   # once; qwen2.5:3b on smaller machines. Without a model the chat uses rules and templates only.
```

Web app: http://localhost:3000 · API docs: http://localhost:8000/docs

### Accounts (password `demo1234`, one-click buttons on the login page)

| Role | Email | Can do |
|---|---|---|
| Procurement Manager | `procurement@kaya.demo` | Everything, and **approves RFQs and orders**; can fast-forward the clock |
| Project Manager | `projects@kaya.demo` | Raise requirements, track status and deliveries; approvals go to Procurement |
| Site Engineer | `site@kaya.demo` | Same as Project Manager |
| System Administrator | `admin@kaya.demo` | Users and roles, simulation clock, demo reset; no procurement approvals |

---

## Demo: what to type

1. Sign in as **Procurement Manager** → **Assistant**.
2. *I want to order 1000 switch board of 15V and 3A* → it understands 1,000 DC switch boards, rated ≥ 15 V and ≥ 3 A, and asks **by when** and **where**.
3. *Deliver to our Pune site in 6 weeks* → we have **two projects in Pune**, so it asks which one (Hinjewadi data centre or Chakan warehouse) and shows both addresses. Reply *2*, *the chakan one* or *other address*. The RFQ and PO then carry the site's full address, PIN code and receiving instructions. It then checks all 78 vendors: spec match, lead time (dispatch + transit), distance and freight, firm size and trust. It shows the best 8 with reasons, lists the excluded ones with reasons (blacklisted, unreachable in time, unverified), and shows the **RFQ draft** for you to verify. Untick or add vendors, then **Approve and send RFQ** (or reply *yes*).
4. *What's the status on 1000 switches?* → one row per vendor tagged **No quotation yet**. Quotations arrive over the next simulated days (use the clock in the top bar to fast-forward). As each arrives, KayaAI negotiates: up to 3 rounds, quoting the best real competing offer and asking for freight to be included. Tags change to **In negotiation** → **Negotiation done: final price** (or *Declined*, *No response*).
5. Click any vendor → a drawer with the **quotation** (per-unit cost, total, GST, cost after GST, transport cost, landed cost, delivery date, quantity by your deadline, payment terms), the **full agent-to-agent negotiation**, and **authenticity & history**.
6. *How authentic is Dhruvana?* → trust score with reasons, concerns, reviews and past orders, e.g. *PO-2025-574: promised 26 Apr 2025, delivered 01 May 2025 (5 days late)*.
7. When offers are final it proposes the best plan → **Place order** (or *yes*). Each vendor agent acknowledges with a committed date. KayaAI then checks every couple of days and right after the committed date. It posts **⚠ running late** alerts and delivery confirmations into the chat by itself. Each delivery updates that vendor's history and trust score.
8. Large order: *We need 1,00,000 switch boards 24V 5A DC at our Chennai centre within 2 months* → no vendor has that much stock, so it invites manufacturers and large stockists, asks each how much it can deliver by the date, and proposes a **split** (e.g. 63,670 from A at ₹492, 22,100 from B at ₹519, 14,230 from C at ₹510). It also says which single manufacturer could do all of it, and by when. If nothing reaches the full quantity, it shows the shortfall.
9. *Deadline 6 months* → it asks every vendor again how much it can supply by the new date and returns a revised plan.
10. *Make them respond by 9 Dec* / *quotes by Friday* → changes the **quotation due date** only, never the delivery deadline (it must fall before it). If nobody can deliver by your date, it says so with the earliest realistic date instead of showing a shortlist you can't approve. *Why can't I send the RFQ?* is answered from the live state (greyed-out vendors and why, your role, which approval is open), never by the language model.

Dates it understands: *by next month*, *in 2 months*, *in a couple of weeks*, *end of next month*, *mid January*, *by Friday*, *15 Jan*, *Jan 15*, *15/01/2027*, ISO dates.

**Stock is not public.** Like a real manager, you don't see each vendor's stock in the database or the shortlist. You learn it from what the vendor says in its quotation ("35 in ready stock"). Click any vendor to see **all our past conversations** with it (RFQs, negotiations, orders, referral requests, first contact).

Other things you can ask: *show the conversation with Dhruvion*, *where are my deliveries*, *place the order*, *help*.

**Broad items:** *I need 1000 bulbs* → it doesn't assume. It asks **which type** and lists common real-life options (LED bulb 9 W, halogen, CFL, …). Reply with a number or describe your own. The options are the AI's suggestions.

**Online suppliers:** *we need 40 office tables for our Mumbai office in 5 weeks* → our database has no furniture vendors, so KayaAI asks permission to **search online**. The approval card shows exactly what leaves the machine: the search words and city, never the quantity, budget or company name. Then it:
- finds real businesses near the city on OpenStreetMap (all mirrors asked at once; if they are busy it falls back to OSM's Nominatim geocoder), plus Google Places / Brave / Tavily if a key is set in **Settings → AI infrastructure**;
- drops listings that aren't suppliers (a power utility tagged as an electrical shop, a temple maker, a bank), first by rules on the name and map tags, then by a local-model check. The card lists what was left out and why;
- reads their websites in parallel within a time budget, where robots.txt allows (products, prices, phone, e-mail, GSTIN, "500+ clients" claims, ratings, reviews). Results are cached for a week, so a repeat search takes ~10 s instead of ~1.5 min;
- rates each one with the **trust factors** below, so a business with no reviews still gets an honest rating, with the evidence shown;
- creates a **simulated agent** for each business, which our agent chats with to fill in rate, stock, dispatch and payment terms;
- then runs the normal shortlist → RFQ → negotiation → order flow.
The real businesses are never contacted. For items we already stock, say **search online** at the shortlist to add online suppliers alongside the database vendors.

When the database has no supplier, KayaAI offers **both** ways: search online, or **ask our vendors** for referrals. For referrals it first shows up to six vendors it would ask (only non-competitors, the three best placed ticked); it writes only to the ones you tick and approve.

**Google and Justdial reviews.** KayaAI can't read Google or Justdial pages itself (Google needs a Places API key; Justdial blocks automated reading), and it doesn't get around bot checks. Two ways to use them:
- add a **Google Places API key** in Settings → AI infrastructure. Google gives a monthly free usage allowance; Places returns each business's star rating, vote count and up to 5 review texts;
- on a vendor's page, **paste** what you found (*4.9/5 Justdial · 200 votes*, the review texts, phone, address). It is parsed on this server (the local model helps split messy pastes; every value is checked against your text), combined with all other ratings by number of votes, and shown as pasted by you. A phone number that differs from the one we found is flagged.

With the local model running you can also just talk to it: *hii*, *who are you?*, *what's the difference between an MCB and an MCCB?*. Items outside the catalogue work too: *I need 1000 bulbs* → it identifies **LED bulb**, asks for wattage/base, finds lighting dealers and distributors who can source it, and runs the same RFQ and negotiation flow. Non-electrical items (*50 office chairs*) have no supplier in our database, so it offers to search online or ask our vendors for referrals.

---

## How it works

```
Browser ── Next.js (internal pages) ──REST──► FastAPI
                                              ├─ assistant/engine.py   buyer agent: intake → screening → RFQ gate → negotiation
                                              │                         → plan/split → order gate → POs → delivery follow-up
                                              ├─ market/vendor_agent.py one agent per vendor (private floor price, style, reliability)
                                              ├─ market/db.py           vendor DB (public view only), geography, freight, spec matching
                                              ├─ market/trust.py        trust score from reviews, history, registration, flags
                                              ├─ market/clock.py        simulated business clock
                                              └─ background ticker      processes due events every 2 s (quotes, replies, check-ins)
```

| Piece | Behaviour |
|---|---|
| Requirement parsing (`assistant/parse.py`) | Product, quantity (incl. *1,00,000*, *2 lakh*, *5k*), ratings (V, A, kA, poles, kVA, W, sq mm, cores, AC/DC), deadline (*in 6 weeks*, *by 15 Jan*, ISO dates), city, budget. Assumptions are stated (e.g. *15 V ⇒ DC*). A local model, if running, may fill only product or quantity, and only when it quotes your words. |
| Spec matching | A product qualifies if every stated rating is **at least** the requirement, or an exact match where that matters (supply, poles, cores). |
| Trust (0–100) | Seven weighted factors: reviews (text analysis combined with public star ratings, found online or pasted, by number of votes), buyer base (how many buy and come back), our track record, references (word of mouth), time in business, registration & certificates, consistent online presence; unknown factors count slightly below average; review red flags subtract. Blacklisted vendors can't be selected. *Trusted* = 60+. Vendor rating 1–5 blends the review rating with the other factors. |
| Freight (`data/market/freight_model.json`) | Road km = straight line × 1.25. Part load ₹2.5/kg + ₹0.006/kg/km (minimum ₹1,200). Full truck ₹55/km per 9 t truck (minimum ₹8,000) + ₹1,500 loading. Local under 60 km. 5% GST on freight. Transit about 300–450 km/day plus handling. Typical Indian road-freight levels; edit the file to recalibrate. |
| Vendor agents | Quote at an opening markup over their bulk-tier price; concede in steps toward a private floor and never below it. They may decline or not respond. Manufacturers state monthly production capacity for large orders. After a PO they may slip; honest vendors warn early, less honest ones late. |
| Negotiation (buyer) | Up to 3 rounds per vendor, anchoring below the offer, citing only real competing offers, asking for freight inclusion. |
| Allocation | Cheapest effective landed cost first, with a risk premium for lower trust, filling what each vendor can deliver by the deadline. Reports any shortfall and full-quantity alternatives. |
| Audit | Every approval goes to `storage/approvals.jsonl`. All state lives in `storage/market/state.json`. |

API: `POST /assistant/message`, `GET /assistant/thread`, `POST /assistant/gates/{id}`, `GET /inquiries[/{id}[/threads/{vendor}]]`, `GET /orders`, `GET /activity`, `GET /market/vendors[/{id}]`, `GET|POST /market/clock`, `POST /market/reset`.

### Website (internal only)

Overview (KPIs plus our **projects**: status, progress, open requests, deliveries due, budget used) · **Projects** (each site's address, PIN, map, site manager, receiving rules, budget, and every request and order for it) · **Assistant** (chat with cards, approvals, vendor drawers) · Inquiries (per-vendor status, plan, orders, RFQ, timeline) · Orders & deliveries (stage tracker and every check-in) · Vendors (database, products, stock, list prices, freight to any of our cities, authenticity, reviews, past orders) · Agent activity (every agent-to-agent message) · Settings (profile, users & roles, simulation clock, AI infrastructure). A top-bar clock shows the business date and fast-forwards; the bell shows proactive updates.

**Vendor portal (test harness)** at `/portal`: log in as any vendor and switch it to **I'll reply myself**. RFQs to that vendor then wait for you instead of its simulated agent: quote (price, GST, freight, quantity by the date, ready stock), revise, give a final offer, accept or decline a counter-offer, confirm the PO with a date, send delivery updates, report damage or ask for extra money. KayaAI handles your replies exactly like an agent's, so you can test how it negotiates, splits, chases and rates. The manager sees a *person* tag on that vendor.

API additions: `GET /projects[/{id}]`, `GET /portal/vendors`, `GET /portal/{vendor}`, `POST /portal/{vendor}/mode`, `POST /portal/{vendor}/reply`, `POST|DELETE /market/vendors/{id}/evidence`.

The old multi-page workspace and supplier portal are archived under `web/archive/` (excluded from the build), not deleted.

### Honesty notes

- **All vendors, reviews, contacts and past orders are synthetic.** Names are invented and email domains are `.example`. Cities, coordinates and the freight model are real-world-based. Every vendor record has `"synthetic": true`.
- Vendor agents are simulations. Nothing is emailed or sent outside this machine.
- Online search finds real businesses, but nothing is ever sent to them: no e-mail, call or RFQ. Their agents are simulations.
- **Reviews and ratings.** `scripts/build_reviews.py` writes 680 synthetic reviews into `vendors.json`, driven by each vendor's hidden behaviour. They mention quality failures, delays, extra money demanded after the PO, advances lost, damage and paperwork, with stars that don't always match the text. `procureai/market/reviews.py` reads the text clause by clause (aspect, praise or complaint, negation, severity, recency) and produces a rating per aspect, an overall rating, red flags quoting the review, and a summary. The trust score uses this, not the stars. The local model also reads each review (cached in `storage/market/review_labels.json`), which catches phrasing the rules miss.
- **Measured accuracy** (`python scripts/eval_review_analyser.py [--llm]`). The *held-out* set (20 reviews written after tuning) is the honest number:

  | Test set | Aspects found (recall) | Precision | Praise vs complaint | Red flags caught |
  |---|---|---|---|---|
  | Synthetic (680) | 95% | 96% | 98% | 94% |
  | Hand-written (30, used for tuning) | 87% | 93% | 100% | 91% |
  | **Held-out (20), rules only** | **39%** | 85% | 91% | 25% |
  | **Held-out (20), rules + local model** | **96%** | 82% | 100% | 100% |

  The rules alone don't generalise to unseen phrasing; with the model running they do. The analysed rating separates the vendors' hidden true tiers (excellent 4.2, good 3.3, average 2.6, poor 1.5), while stars alone rate poor vendors 2.4 and excellent ones 4.6.
- **Online vendors** (`procureai/market/online.py`, stored in `storage/market/online_vendors.json`). Name, location, phone, website, e-mail, address, reviews, public rating and website prices are real, each with its source URL. Rate (unless the site shows one), stock, dispatch time, payment terms, negotiation and delivery behaviour are **simulated** and labelled so. Free search pages that challenge automated clients (DuckDuckGo, Bing HTML) are not used. For B2B suppliers and real reviews add a key for **Google Places** (rating, number of ratings and up to 5 reviews per business), **Brave Search** or **Tavily** in Settings → AI infrastructure (stored in `storage/config/search_keys.json`, mode 600, never returned by the API) or as `GOOGLE_PLACES_API_KEY` / `BRAVE_API_KEY` / `TAVILY_API_KEY`. Google's terms limit how long Places content may be cached; the page cache here keeps it at most 7 days. Marginalia's free API was tried and returns nothing useful for Indian suppliers. `KAYA_ONLINE=off` disables online search.
- **Trust factors** (`procureai/market/trust.py`). The score (0–100, trusted = 60+) is a weighted mix of six factors, each with its evidence and whether that evidence is *real*, *synthetic*, *claimed* by the vendor, or from *our records*:

  | Factor | Weight | Evidence |
  |---|---|---|
  | Reviews | 28 | analysed review text (or a public star rating when there is no text) |
  | Buyer base | 16 | number of buyers and % who buy again (database vendors: synthetic marketplace stats from `scripts/build_buyer_stats.py`); online: number of public ratings, or the vendor's own "400+ clients" claim (capped) |
  | Our track record | 22 | on-time rate and issues in our orders |
  | Time in business | 10 | year established; age of the website's domain (RDAP); first mapped on OpenStreetMap |
  | Registration & certificates | 14 | GST verified; for online vendors a GSTIN on their site is checked offline (format, check digit, state vs address) |
  | Consistent online presence | 10 | online only: same phone on map and website, e-mail on their own domain, https, street address |

  | References | 14 | only when we have them: what referrers and their customers said (simulated conversations, see below) |

  An unknown factor counts as 0.4 (slightly below average), so "we know nothing" never looks as good as "we checked". Red flags in reviews subtract points. **Vendor rating** (1–5) = 0.6 × review rating + 0.4 × factor rating when there are reviews, otherwise the factor rating, with its basis shown.
- **Ratings are not static.** Every delivered KayaAI order updates the vendor's track record. Each order scores early (1.0) > on time (0.9) > 1–3 days late (0.55) > 4–7 days (0.35) > later (0.15), minus 0.15 if after our required date, 0.2 for damage and 0.35 if they asked for more money than the PO. Recent orders and our own orders count more, the track-record weight grows with each order, and up to half of the vendor rating comes from our own orders. The chat reports each change (*▲ rating 4.2 → 4.4/5, trust 74 → 81 (1 day early)*), and the vendor page keeps a rating history. Vendor agents sometimes deliver early, and less honest ones ask for extra money before dispatch: KayaAI refuses (the PO price is binding), tells you, and it counts against them.
- **Referrals (word of mouth)**, `procureai/market/referrals.py`. Say *ask our vendors for referrals* at a shortlist. KayaAI picks up to 3 trusted vendors we already buy from that are **not in the same trade** (it never asks a switch dealer for a switch dealer, which would hurt the relationship; switch dealers can be asked about furniture). After your approval it asks them for a supplier, about that supplier (delivery, behaviour, quality, GST registration) and for a customer, then talks to those customers. Answers become a *References* trust factor; a referrer that helped gains a small relationship bonus. **Simulated:** all conversations and people (generic customers like "admin head at a CA firm", no invented company names or phone numbers); what they say follows the supplier's hidden simulated behaviour, with noise and the referrer's bias. **Real:** the businesses recommended (OpenStreetMap). Nobody is contacted.
- **Online vendors are saved** in `storage/market/online_vendors.json` and merged into the vendor database at startup (kept separate from the synthetic `vendors.json` so real and synthetic data never mix). Finding the same business again (another item, a referral) merges its products, reviews, references and hidden behaviour instead of overwriting them. A demo reset keeps them.
- **Learned items** (`storage/market/learned_types.json`): the model's HSN code, GST rate and typical price are labelled *AI estimate* wherever they are shown. Vendor prices for them are simulated around that estimate. A guard makes an electrical item use an electrical HSN chapter.
- **The model never sets a price, quantity or date.** Those come from vendor agents and arithmetic. Vendor/buyer messages are written from per-person style templates (`procureai/market/voice.py`: contact name, formal/warm/brisk/chatty, Hinglish touches). The model may rewrite a message in the background, but the rewrite is kept only if every number and every commitment word (GST incl./extra, freight, final, regret, delay) survives.

---

## The agents

| Agent | MCP tool | REST | Job |
|---|---|---|---|
| Bid Leveling | `level_vendor_bids` | `POST /agents/bid-leveling` | Common-scope commercial comparison. A missing cost is *unknown*, never zero. |
| Spec & Submittal Compliance | `check_technical_compliance` | `POST /agents/compliance` | Parameter-by-parameter verdicts, each citing document and page |
| Vendor & Product Discovery | `discover_vendors_and_products` | `POST /agents/discovery` | Local catalogue search plus product equivalence, with every parameter explained |
| Vendor Prequalification | `evaluate_vendor_qualification` | `POST /agents/prequalification` | Evidence scorecard: Pass / Flag / Fail / Insufficient. Missing evidence is not a failure. |
| Schedule & Delivery Risk | `assess_delivery_risk` | `POST /agents/delivery-risk` | Lead-time *ranges* from history and Low/Medium/High/Critical risk |
| Recommendation Engine | `recommend_award` | `POST /agents/recommend` | Weighted ranking behind a technical-eligibility gate. It recommends; a person decides. |

Also: `POST /pipeline/run` (all six on your own inputs), `POST /demo/run`, `GET /pipeline/latest`, `GET /agents`, `GET /runs`.

Every response uses the same `AgentRunResult` envelope (`procureai/schemas/common.py`, mirrored in `web/src/lib/api/types.ts`):

```text
run_id · status · meta{agent, model_name, model_runtime, duration_ms, offline, tool_calls}
confidence{score, level, human_review_required, reasons}
evidence[]{source_type, file_name, page, section, excerpt, record_id, url}
human_review[] · missing_information[] · result{agent-specific schema}
```

Shared Pydantic schemas in `procureai/schemas/` make one agent's output the next one's input.

### MCP tools for Amber

```text
level_vendor_bids                check_technical_compliance
discover_vendors_and_products    evaluate_vendor_qualification
assess_delivery_risk             recommend_award
run_demo_electrical_switches_pipeline
get_agent_catalog
search_vendor_database           vendor_trust_report      (read-only, KayaAI)
estimate_freight                 inquiry_status           (read-only, KayaAI)
```

RFQs and orders can't be approved over MCP: approvals stay with a person in the web app.

**Every tool returns structured JSON with sources, a confidence score and a human hand-off flag.**

- The six specialists return an `AgentRunResult`: `status` (`completed` / `needs_human_review` / `insufficient_data`), `result`, `evidence` (document, page, row or URL for each finding), `confidence` (`score`, `level`, `human_review_required`), `human_review` requests and `missing_information`.
- The four KayaAI tools return the same envelope:

```json
{
  "status": "completed | needs_human_review",
  "data": { "...": "the answer" },
  "sources": [{"type": "database_row | website | model | our_records | trust_factor", "source": "...", "url": "..."}],
  "confidence": {"score": 0.7, "level": "medium", "rationale": "...", "human_review_required": false, "human_review_reason": null}
}
```

  Confidence below 0.6, an unknown id, no matching vendor, a low-trust vendor or an inquiry waiting for approval sets `needs_human_review` instead of guessing. Vendors found online carry their OpenStreetMap URL, the pages read, and which fields are real and which are simulated.

See `mcp_config.example.json` for a client configuration.

---

## Models, cost and latency

| Mode | Model | Runtime | Token cost | Measured |
|---|---|---|---|---|
| **Fallback (active when Ollama is not running)** | `rule-based-extractor` | Local Python | **$0** | 0.10–0.55 ms per agent; ~1.5 ms for all six; ~160 ms per `POST /demo/run` HTTP round trip |
| Private (default when available) | `qwen2.5:3b` (configurable via `LLM_MODEL`) | Ollama, local | **$0** | Used only for requirement extraction from free text. Not benchmarked here: time it with `meta.duration_ms` on your hardware. |
| Chat assistant | `qwen2.5:7b`, else `qwen2.5:3b` | Ollama, local | **$0** | RTX 4050 6 GB, 7B: new request ~3.2 s, correction ~4.2 s, first reply after a cold start ~9.2 s. 3B: greeting ~0.3 s, question ~1 s, identifying a new item ~2.5 s. |
| Chat assistant, AI off (`KAYA_LLM=off`) | own rule-based chatbot (parsers, state machine, templates) | Local Python | **$0** | greeting 7 ms, new request 24 ms, screening every vendor 261 ms, choosing the vendor source 50 ms, approval 13 ms. Every flow works, request to delivery. |
| Review analyser | own rule-based reader (no LLM) | Local Python | **$0** | polarity 97.8% / sentiment 95.3% on 680 synthetic reviews; 90.9% / 85% on 20 unseen reviews |
| Optional benchmark | Any cloud model | Cloud API | Provider pricing | Off by default; needs `CLOUD_BENCHMARK_ENABLED=true` plus a key. Use synthetic data only. |

The numbers above were measured on a 12th-gen Intel Core i5-12450H laptop with an RTX 4050 6 GB GPU (not used by the rule-based path), over 5 consecutive runs. Agent Monitor shows the live `duration_ms` of every run.

**Why so fast:** arithmetic, unit normalization, thresholds and compliance rules are deterministic code, not model calls. The language model is only used where language understanding is needed: reading unstructured specs. Even then, a value it proposes is kept only if the text it quotes really appears in the document.

---

## Architecture

```
Browser ── Next.js web app (:3000)
              │  REST (JSON)
              ▼
         FastAPI (:8000) ─────────────── MCP server (stdio) ◄── Amber
              │
        ProcurementPipeline (orchestrator)
              ├─ VendorDiscoveryAgent
              ├─ VendorPrequalificationAgent
              ├─ BidLevelingAgent
              ├─ SpecComplianceAgent
              ├─ DeliveryRiskAgent
              └─ RecommendationEngine
              │
      Ollama (:11434, optional)   storage/*.jsonl   data/sample/*
```

---

## Private and offline guarantees

| Capability | Offline |
|---|---|
| All six agents, pipeline, MCP, API, web app | Yes |
| Document upload and parsing (PDF, DOCX, XLSX, CSV, TXT) | Yes |
| Local vendor catalogue discovery | Yes |
| Live web vendor discovery | **Not implemented.** The UI says so and searches the local database only. |
| Email RFQ dispatch | **Not implemented.** RFQs go to the simulated vendor agents. |

`OFFLINE_MODE=true` is the default. No procurement data is sent to a cloud service unless you opt in.

---

## Status: what is real and what is a prototype

| Built and working | Prototype or not yet built |
|---|---|
| Six agents, MCP server, REST API, orchestration | Auth is localStorage-based (`web/src/lib/auth.tsx`), shaped for an OIDC/SSO provider. It is not secure. |
| Evidence viewer opening the cited page of real source files | Inquiries, RFQs, POs and deliveries live in `storage/market/state.json`. `db/schema.sql` is the PostgreSQL target model (validated on Postgres 16) but is not wired in yet. |
| Citation-integrity test: every cited excerpt appears on its cited page | Orchestration is plain Python, not LangGraph |
| Upload, approvals and agent runs persisted server-side (JSONL) | The assistant works without a model (patterns and templates). With Ollama it holds open conversation, answers questions and learns new electrical items. A 3B model can still get definitions or HSN codes wrong. |
| KayaAI assistant, vendor agents, negotiation, split orders, delivery follow-up on a simulated clock | Vendor agents are rule-based simulations, not real suppliers |
| Role-based approvals (Procurement Manager only), audit log | Online discovery uses OpenStreetMap (+ optional search API); found vendors are simulated agents. No real e-mail or RFQ is ever sent. |

---

## Project layout

```
procureai/
  agents/               six specialists + base envelope
  schemas/              shared Pydantic models
  orchestration/        pipeline
  backend/              FastAPI app (main.py) + workspace routes (workspace.py)
  assistant/            KayaAI buyer agent: parser, engine (gates, negotiation, orders), routes
  market/               vendor DB access, vendor agents, trust, freight, simulated clock
  mcp_servers/          MCP server
  document_processing/  parsers + requirement extractor
  llm/                  Ollama / heuristic providers
  tools/                sample loader, evidence resolver
web/                    Next.js app (src/app, src/components, src/lib)
db/schema.sql           relational target model
data/market/            vendor database, cities, freight model (see data/market/DATASET.md)
data/sample/            synthetic documents for the six specialists
scripts/                build_vendor_db.py, run_demo.py, build_sample_documents.py
tests/                  agents, citations, requirement extractor, KayaAI end-to-end flow
```

---

## Demo scenario for the six specialists

**Buy 100 × 4-pole, 100 A, 415 V MCCBs, minimum 25 kA breaking capacity, delivered within 30 days.** All data is synthetic.

- **Aether** fails compliance (18 kA < 25 kA), citing its datasheet page.
- **VoltEdge** has an incomplete comparable cost (installation excluded) and high delivery risk (45 days).
- **Nexus** and **GridSafe** remain award candidates. The award still needs human approval.

---

## Guiding rules

1. Structured output for machine handoff
2. Callable via MCP
3. A source for every important finding
4. Confidence scores and human escalation instead of guessing
5. Never invent vendors, products, model numbers, prices or sources
6. Easy to run: this README and one `docker compose up`
7. Models, cost and latency disclosed and measured
