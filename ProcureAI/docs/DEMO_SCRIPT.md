# KayaAI demo video script (about 5 minutes)

**The story:** a site team needs **800 LED panel lights for the Hinjewadi data centre in 5 weeks**. KayaAI takes the request from the first message to a delivered, rated order and a damage claim. Every step below was run end to end on a copy of the real data before writing this script.

Each scene has a **SHOW** column (what to click or type) and a **SAY** column (what to speak). Type the messages exactly as written. Read numbers (prices, dates, vendor names) **off the screen**: they can differ from run to run, so this script doesn't give them.

---

## Before you record (not in the video)

1. **Servers:** API on :8000, web app on :3000, and Ollama running with `qwen2.5:7b`.
2. **Warm up the model:** send `hi` in the Assistant once, then clear the chat. The first answer after a cold start is slow.
3. **Clean slate (recommended):** back up your data first: `cp storage/market/state.json storage/market/state.backup.json`. Then use **Settings → Reset demo data**, which clears requests, orders and chats. Vendors, projects, online vendors and the clock stay.
4. **Sign in** as **Procurement Manager** (Arjun Rao), using the one-click button on the login page.
5. **Pause the clock:** click the clock in the top bar, then **Pause**. You'll move time only with the **1 day / 3 days / 1 week** buttons, so nothing happens while you're talking.
6. **Photo:** keep a photo of a cracked light panel on your desktop for scene 6. Use your own photo.
7. **Dry run:** do one full run, then reset again (step 3) before recording.
8. **Screen:** browser at 1440 px or wider, zoom 100%, deck open in another tab (slides 1 and 9).

---

## Scene 1 (0:00–0:20) Opening

| SHOW | SAY |
|---|---|
| Deck slide 1 (cover), then switch to the app's **Overview** page. | “This is KayaAI, a procurement agent for project sites. You tell it what you need in plain words, and it finds vendors, negotiates, places the order once a manager approves, and follows the delivery. It runs entirely on this laptop with an open-weight model, so our procurement data never leaves the company. Let me show one real request from start to finish.” |

## Scene 2 (0:20–0:40) Our sites

| SHOW | SAY |
|---|---|
| Open **Projects**. Point at the Hinjewadi data centre tile, then the **Completed** Noida office. Click **New project** for a second to show the form, then **Cancel**. | “These are our project sites, with their addresses, budgets and status. A manager can add a site or mark it completed, and a completed site can't receive orders. The agent will refuse and offer the active sites.” |

## Scene 3 (0:40–1:35) The request, in plain words

| SHOW | SAY |
|---|---|
| **Assistant** page. Type: `We need 80 LED panel lights for the Hinjewadi data centre in 5 weeks` | “I'll type it the way a site engineer would.” |
| It replies with 80 units, the site's full address and the date, and asks for specs. | “It resolved the site to its exact address and turned ‘5 weeks’ into a date.” |
| Type: `sorry, not 80, I need 800` | “Now a correction, like people make in real life.” |
| It replies with **800 units**, same request. | “It understood the correction and updated the same request; it didn't start a new one. The local model reads the whole conversation, and code checks every number it uses.” |
| Type: `any` | |
| It asks whether to search online or ask vendors for suggestions. Type: `just our database` | “It can also search online or ask vendors we trust for referrals. For this demo I'll stay with our database.” |
| The shortlist and RFQ appear. Scroll past the reasons and the **excluded** vendors. | “It checked all 101 vendors: spec, distance, freight, lead time and trust. Every exclusion has a reason. Nothing goes to vendors until a Procurement Manager approves.” |
| Click **Approve and send RFQ** (or type `yes`). | |

## Scene 4 (1:35–2:40) Negotiation

| SHOW | SAY |
|---|---|
| Clock → **1 week**. Wait for the messages: first quotation, then the plan with **Final prices after negotiation**. | “A week goes by on our simulated clock. Each vendor is its own agent, with a private floor price and a personality. Some are flexible, some are firm.” |
| Point at the **summary table**: opening price, final price, outcome. | “Here's the outcome for every vendor in one table. Some accepted our offer, some met us halfway, some held their final price, and the agent accepted that instead of squeezing.” |
| Point at the **Budget** line and the **savings** line. | “It also shows what this order does to the site's budget before I approve anything.” |
| Click the best vendor's name to open the **conversation drawer**. Scroll through it and point at a grey **“Why (qwen, internal)”** note. | “This is the actual negotiation. The agent reads each reply and decides the next move, for example quoting a competing offer or asking for freight to be included. These notes are its reasoning; the vendor never sees them. And it never tells a vendor ‘we'll compare offers and revert’, because that costs trust.” |
| Close the drawer. | |

## Scene 5 (2:40–3:20) Order and delivery

| SHOW | SAY |
|---|---|
| Type `yes` (or click **Place order**). | “I approve, and the purchase order goes out.” |
| Clock → **3 days**. If a **⚠ running late** alert appears, point at it. | “I don't have to chase anyone. It checks in with the vendor by itself and warns me as soon as a date slips.” |
| Type: `where are my deliveries?` | “I can just ask.” |
| The status shows the vendor's date, the forecast, and the vendor's past record. | “It gives the vendor's date, its own forecast, and their record with us.” |
| Clock → **1 week** (twice if not delivered yet). The **delivered** message shows the rating change. | “Delivered. Every delivery updates the vendor's rating: up when they're on time, down when they're late.” |

## Scene 6 (3:20–4:05) Something goes wrong

| SHOW | SAY |
|---|---|
| Type: `12 of the LED panels delivered to Hinjewadi arrived cracked, I want a refund for them` | “Now a real problem. I'll describe it in my own words.” |
| It finds the PO, works out the refund amount including GST, and shows the complaint draft. Click 📎 and attach your photo. | “It found the right order, worked out the refund, and drafted the complaint. I can attach photos as evidence. Nothing goes out until I approve.” |
| Type `yes` (or approve). Clock → **3 days**. | |
| The vendor's reply appears (often a request for photos and the GRN remarks). | “The vendor answers like a real supplier would, asking for evidence, and the agent tells me exactly what's needed next.” |

## Scene 7 (4:05–4:30) It remembers

| SHOW | SAY |
|---|---|
| Type: `was the LED panel vendor late?` | “Weeks later, I can ask about the past.” |
| It answers: late by N days against the date they committed to, but before our needed-by date, so the site wasn't held up. | “A fair answer: they missed their own promise, but our site wasn't held up. The answer comes only from our records; the model isn't allowed to invent a date or a number.” |

## Scene 8 (4:30–4:45) Why the agent trusts a vendor

| SHOW | SAY |
|---|---|
| **Vendors** → open the vendor you ordered from. Scroll to **Authenticity, reviews and past experience** and the rating history. | “Every rating can be traced: reviews read as text, our own deliveries, years in business, GST checks. For businesses found on the map, it can look up their Google rating by name. Each factor shows its source.” |

## Scene 9 (4:45–5:00) Close

| SHOW | SAY |
|---|---|
| Deck slide 9 (**Built for Amber**), then slide 10. | “KayaAI is a specialist Amber can call over MCP, with structured answers and sources. It runs offline on an open-weight model at zero token cost, and 133 automated tests cover these flows. Say what the site needs; KayaAI does the rest.” |

---

## If something goes differently while recording

- **No vendor is late:** skip the ⚠ line in scene 5. In scene 7 the answer will say “on time”; say “and it answers just as fairly when they're on time.”
- **The model is slow to reply:** keep talking over the wait, or cut the pause in editing.
- **The vendor accepts the complaint straight away** (no request for photos): say “this vendor accepted the claim directly.”
- **An answer looks wrong:** stop, reset (prep step 3) and record that scene again. Don't edit around a wrong answer.

## Optional extras, if you have spare time (each about 20 s)

- **Completed site:** `I need 40 office chairs for the Noida office by next month` → it refuses, says why, and lists the active sites.
- **Ambiguous item:** `i want to order bricks` → it asks which type instead of assuming. Reply `1st` to pick the first option.
- **Project status:** on a project page, **Edit / change status** → set it to **On hold**, and show the warning if work is still open.

## Honesty lines to keep (judges check these)

- Vendors in the database are **synthetic**; vendors found online are real businesses whose **agents and prices are simulated**. Say this once, in scene 3 or 4.
- No real business is contacted during the demo.
