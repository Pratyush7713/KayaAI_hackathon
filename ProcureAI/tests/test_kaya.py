"""End-to-end tests of the KayaAI assistant, vendor agents and simulated clock."""

from __future__ import annotations

import json

import pytest

from procureai.assistant import brain, engine, parse
from procureai.market import db, learned, online

REAL_NEGOTIATE = brain.negotiate
PM = {"name": "Arjun Rao", "role": "procurement_manager", "email": "pm@test"}
ENG = {"name": "Site Engineer", "role": "site_engineer", "email": "pm@test"}


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    monkeypatch.setattr(engine, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(engine, "append_jsonl", lambda *a, **k: None)
    monkeypatch.setattr(engine, "_state", None)
    monkeypatch.setattr(brain, "ENABLED", False)  # deterministic: no LLM in tests
    monkeypatch.setattr(brain, "understand", lambda *a, **k: {})
    monkeypatch.setattr(brain, "negotiate", lambda *a, **k: {})  # the fixed schedule, unless a test supplies the model's move
    monkeypatch.setattr(engine, "ASK_SOURCING", False)  # older flows; the sourcing question has its own tests
    monkeypatch.setattr(learned, "FILE", tmp_path / "learned.json")
    learned.reset_cache()
    monkeypatch.setattr(online, "FILE", tmp_path / "online.json")
    online.reset_cache()
    monkeypatch.setattr(online, "CACHE_FILE", tmp_path / "online_cache.json")
    monkeypatch.setattr(online, "_cdata", {})
    from procureai.market import search_keys
    monkeypatch.setattr(search_keys, "FILE", tmp_path / "keys.json")
    for env in ("BRAVE_API_KEY", "TAVILY_API_KEY", "GOOGLE_PLACES_API_KEY"):
        monkeypatch.delenv(env, raising=False)
    from procureai.market import evidence
    monkeypatch.setattr(evidence, "FILE", tmp_path / "evidence.json")
    evidence.reset_cache()
    engine.clock().pause(True)
    yield
    evidence.reset_cache()


def say(text, actor=PM):
    engine.handle_message(actor, text)
    return engine.chat_view(actor["email"])["messages"]


def ff(days):
    engine.clock().advance(days)
    engine.tick()


def last_inquiry():
    return list(engine.state()["inquiries"].values())[-1]


def test_parser_reads_the_example_order():
    req = parse.parse_requirement("i want to order 1000 switch board of 15V and 3A", engine.now())
    assert req["product_type"] == "switch_board"
    assert req["quantity"] == 1000
    assert req["specs"] == {"voltage_v": 15, "current_a": 3, "supply": "DC"}
    big = parse.parse_requirement("We need 1,00,000 switch boards 24V 5A DC at our Chennai centre within 2 months", engine.now())
    assert big["quantity"] == 100000 and big["city"] == "Chennai" and "deadline" in big


def test_asks_for_missing_info_then_shortlists_and_waits_for_approval():
    msgs = say("i want to order 1000 switch board of 15V and 3A")
    assert "by when" in msgs[-1]["text"].lower() and "where" in msgs[-1]["text"].lower()
    msgs = say("deliver to Pune Hinjewadi in 6 weeks")
    inq = last_inquiry()
    assert msgs[-1]["card"]["type"] == "shortlist" and msgs[-1]["gate_id"]
    assert inq["status"] == "awaiting_rfq_approval"
    assert not inq["threads"], "nothing is sent before approval"
    rec = [c for c in inq["candidates"] if c["recommended"]]
    assert rec and all(c["trust"]["trusted"] for c in rec)
    assert all(not c["selectable"] for c in inq["candidates"] if c["trust"]["level"] == "Blacklisted")


def test_full_flow_quotes_arrive_over_time_negotiation_order_delivery():
    say("i want to order 1000 switch board of 15V and 3A")
    say("deliver to Pune Hinjewadi in 6 weeks")
    say("yes")
    inq = last_inquiry()
    assert inq["status"] == "rfq_sent"
    # nothing arrives instantly
    assert all(th["status"] == "rfq_sent" for th in inq["threads"].values())
    ff(0.5)
    statuses = {th["status"] for th in inq["threads"].values()}
    ff(8)
    statuses_after = {th["status"] for th in inq["threads"].values()}
    assert statuses != statuses_after
    assert "final" in statuses_after
    assert inq["plan"] and inq["gates"][inq["gate"]]["type"] == "place_order"

    # floor prices are never breached and never shown to the buyer
    for vid, th in inq["threads"].items():
        priv = db.vendor_private(vid)
        for q in th["quotes"]:
            p = next(p for p in priv["products"] if p["sku"] == q["sku"])
            assert q["unit_price"] >= round(p["floor_price"] * 0.98, 2) - 0.01
    blob = json.dumps(engine.view_inquiry(inq))
    assert "floor_price" not in blob and "on_time_prob" not in blob

    # quotation has the real-life breakdown
    q = next(th for th in inq["threads"].values() if th["quotes"])["quotes"][-1]
    for k in ("unit_price", "subtotal", "gst", "freight", "total", "delivery_date"):
        assert k in q, k

    msgs = say("whats the status on 1000 switches")
    assert msgs[-1]["card"]["type"] == "status"

    say("yes")
    assert inq["status"] in ("ordered", "delivering")
    assert inq["order_ids"]
    ff(60)
    orders = [engine.state()["orders"][o] for o in inq["order_ids"]]
    assert all(o["status"] == "delivered" for o in orders)
    assert all(len(o["checkins"]) >= 1 for o in orders), "assistant checks delivery without being asked"


def test_large_order_is_split_and_deadline_change_requeries():
    say("We need 1,00,000 switch boards 24V 5A DC at our Chennai centre within 2 months")
    say("yes")
    ff(9)
    inq = last_inquiry()
    plan = inq["plan"]
    assert len(plan["allocations"]) > 1
    assert sum(a["quantity"] for a in plan["allocations"]) == plan["covered"]
    say("deadline 6 months")
    assert inq["status"] == "requery"
    ff(2)
    plan2 = inq["plan"]
    assert plan2["covered"] == 100000 and plan2["shortfall"] == 0


def test_only_procurement_manager_can_approve():
    say("i want to order 1000 switch board of 15V and 3A", ENG)
    say("deliver to Pune Hinjewadi in 6 weeks", ENG)
    inq = last_inquiry()
    with pytest.raises(engine.GateError) as e:
        engine.decide(ENG, inq["gate"], "approve", {})
    assert e.value.status == 403
    assert not inq["threads"]


def test_trust_answer_uses_reviews_and_history():
    blk = db.vendors_private()[-1]
    msgs = say(f"how authentic is {blk['name']}?")
    card = msgs[-1]["card"]
    assert card["type"] == "trust"
    assert card["data"]["trust"]["level"] == "Blacklisted"


def test_small_talk_gets_a_reply_without_an_llm():
    msgs = say("hii")
    assert msgs[-1]["role"] == "assistant" and "Arjun" in msgs[-1]["text"]
    assert not engine.state()["inquiries"]


def test_unknown_item_is_learned_and_sourced(monkeypatch):
    monkeypatch.setattr(brain, "available", lambda: True)
    monkeypatch.setattr(brain, "interpret", lambda text, o, *h: {"intent": "new_requirement", "item": "bulbs", "item_quote": "bulbs", "quantity": 1000})
    monkeypatch.setattr(brain, "identify_item", lambda text, w, c, **k: {**BULB})
    say("i need 1000 LED bulbs")
    inq = last_inquiry()
    assert inq["draft"]["product_type"] == "x_led_bulb" and inq["draft"]["quantity"] == 1000
    say("9W B22, any brand, deliver to Mumbai in 3 weeks")
    assert inq["status"] == "awaiting_rfq_approval", inq["status"]
    assert all(c["product"] == "LED bulb" for c in inq["candidates"])
    say("yes")
    ff(9)
    assert any(th["quotes"] for th in inq["threads"].values())
    for vid, th in inq["threads"].items():  # floors respected for learned listings too
        p = next(p for p in db.vendor_private(vid)["products"] if p["type"] == "x_led_bulb")
        assert all(q["unit_price"] >= p["floor_price"] * 0.98 - 0.01 for q in th["quotes"])


BULB = {"name": "LED bulb", "catalogue_key": None, "domain": "electrical", "category": "lighting", "related": ["led_panel"],
        "unit": "units", "aliases": ["bulb", "bulbs", "led bulb"], "specs": {}, "spec_hints": ["wattage", "base type"],
        "hsn": "8539", "gst_pct": 12, "unit_weight_kg": 0.08, "typical_price_inr": 85.0, "is_generic": False, "options": [],
        "osm_shop": "lighting", "search_terms": "LED bulb wholesale supplier"}
TABLE = {"name": "office table", "catalogue_key": None, "domain": "other", "category": "furniture", "related": [], "unit": "units",
         "aliases": ["office table", "table"], "specs": {}, "spec_hints": ["size", "material"], "hsn": "9403", "gst_pct": 18,
         "unit_weight_kg": 30, "typical_price_inr": 6500.0, "is_generic": False, "options": [], "osm_shop": "furniture",
         "search_terms": "office table supplier"}


def test_broad_item_asks_which_type_instead_of_assuming(monkeypatch):
    monkeypatch.setattr(brain, "available", lambda: True)
    monkeypatch.setattr(brain, "interpret", lambda text, o, *h: {"intent": "new_requirement", "item": "bulbs", "item_quote": "bulbs", "quantity": 1000})
    calls = []

    def ident(text, w, c, specific=False):
        calls.append(specific)
        return {**BULB, "name": "bulb", "is_generic": not specific}
    monkeypatch.setattr(brain, "identify_item", ident)
    monkeypatch.setattr(brain, "item_options", lambda w: [
        {"name": "LED bulb", "spec": "9 W, B22 base, 6500 K", "use": "offices"}, {"name": "LED bulb", "spec": "12 W, E27 base, 3000 K", "use": "lobbies"},
        {"name": "CFL bulb", "spec": "15 W, B22", "use": "old fittings"}])
    msgs = say("i need 1000 bulbs")
    inq = last_inquiry()
    assert "which type of bulb" in msgs[-1]["text"].lower() and "1. **LED bulb**" in msgs[-1]["text"]
    assert not inq["draft"].get("product_type"), "must not assume a type"
    say("2")
    assert calls[-1] is True and inq["draft"]["product_type"]
    assert inq["draft"]["specs"] == {"watt": 12, "base": "E27", "colour_temp_k": 3000}
    assert inq["draft"]["quantity"] == 1000
    say("Mumbai in 3 weeks")
    assert inq["status"] == "awaiting_rfq_approval"


class _NowThread:
    """Run the online search inline so the test is deterministic."""
    def __init__(self, target, args=(), **k):
        self.target, self.args = target, args

    def start(self):
        self.target(*self.args)


def test_item_nobody_sells_offers_online_search_and_uses_found_vendor(monkeypatch):
    monkeypatch.setattr(brain, "available", lambda: True)
    monkeypatch.setattr(brain, "interpret", lambda text, o, *h: {"intent": "new_requirement", "item": "office tables", "item_quote": "office tables", "quantity": 50})
    monkeypatch.setattr(brain, "identify_item", lambda text, w, c, **k: {**TABLE})
    monkeypatch.setattr(brain, "review_labeller", lambda: None)
    monkeypatch.setattr(brain, "_json", lambda m, **k: {})
    monkeypatch.setattr(engine.threading, "Thread", _NowThread)
    sent = []

    def fake_discover(item, dest, progress, chat_json=None, review_llm=None, limit=6):
        sent.append((item["osm_shop"], dest["city"]))
        progress("Searching OpenStreetMap…")
        c = {"source": "OpenStreetMap", "source_url": "https://www.openstreetmap.org/node/1", "osm_id": "node/1", "name": "Real Furniture Co",
             "lat": 19.07, "lon": 72.88, "website": "https://example.org", "phone": "+91 22 1234 5678", "email": None, "address": "Lower Parel, Mumbai"}
        facts = {"pages_read": ["https://example.org"], "pages_blocked": [], "sells_item": True, "item_evidence": "Office tables",
                 "reviews": [{"text": "Good quality tables, delivered on time.", "rating": 5, "date": "2026-10-01", "by": "A buyer", "source": "https://example.org"},
                             {"text": "After the order they demanded extra money for delivery.", "rating": 2, "date": "2026-08-01", "by": "B", "source": "https://example.org"}]}
        return {"vendors": [online.build_vendor(c, facts, item["key"], item["product_type"], "2026-12-04T00:00:00+00:00")],
                "searched": ["OpenStreetMap: 1 business"], "error": None}
    monkeypatch.setattr(online, "discover", fake_discover)
    say("we need 50 office tables")
    msgs = say("Mumbai in 4 weeks, any")
    inq = last_inquiry()
    assert msgs[-1]["card"]["type"] == "online_search" and msgs[-1]["gate_id"], msgs[-1]["text"]
    assert not sent, "nothing goes online before approval"
    msgs = say("yes")
    assert sent == [("furniture", "Mumbai")]
    cards = [m["card"]["type"] for m in msgs if m.get("card")]
    assert "online_vendors" in cards and cards[-1] == "shortlist"
    row = next(m for m in msgs if m.get("card") and m["card"]["type"] == "online_vendors")["card"]["data"]["rows"][0]
    assert row["review_count"] == 2 and row["review_rating"] is not None and not row["price_real"]
    v = db.vendor_private(row["vendor_id"])
    assert v["online"]["discovery_chat"][0]["simulated"] and v["contact"]["phone"] == "+91 22 1234 5678"
    cand = inq["candidates"][0]
    assert cand["online"] and cand["selectable"]
    say("yes")
    ff(9)
    th = inq["threads"][row["vendor_id"]]
    assert th["quotes"], "the found vendor's simulated agent quotes like any other"


def test_review_analyser_reads_text_not_stars():
    from procureai.market.reviews import analyse, analyse_review
    r = analyse_review("Quality is good but delivery was 12 days late. After the PO they demanded ₹18 per unit extra.")
    assert r["aspects"]["quality"]["polarity"] == 1 and r["aspects"]["delivery"]["polarity"] == -1
    assert r["aspects"]["pricing"]["polarity"] == -1 and "extra_money" in {f["code"] for f in r["flags"]}
    assert analyse_review("Not a single unit failed, no damage in transit.")["aspects"]["quality"]["polarity"] == 1
    a = analyse([{"text": "Supplied counterfeit breakers, the brand confirmed it.", "rating": 4, "date": "2026-10-01"},
                 {"text": "Delivered on time, good rates.", "rating": 5, "date": "2026-09-01"}])
    assert a["rating"] < a["stated_avg"] and a["flags"][0]["code"] == "counterfeit"
    tr = engine.vendor_trust("VND-001")
    assert tr["review_analysis"]["review_count"] == tr["review_count"]


def test_review_analyser_accuracy_on_labelled_reviews():
    import sys
    sys.path.insert(0, "scripts")
    import eval_review_analyser as ev
    res = ev.main()
    assert res["synthetic"]["aspect_precision"] >= 0.9 and res["synthetic"]["polarity_accuracy"] >= 0.95
    assert res["hand_written"]["polarity_accuracy"] >= 0.95 and res["hand_written"]["red_flag_precision"] >= 0.9
    t = res["rating_by_true_tier"]
    assert t["excellent"]["avg_analysed_rating"] > t["good"]["avg_analysed_rating"] > t["average"]["avg_analysed_rating"] > t["poor"]["avg_analysed_rating"]


def test_vendor_messages_vary_and_keep_numbers():
    say("i want to order 1000 switch board of 15V and 3A")
    say("deliver to Pune Hinjewadi in 6 weeks")
    say("yes")
    ff(9)
    inq = last_inquiry()
    quotes = [m["text"] for th in inq["threads"].values() for m in th["messages"] if m["kind"] == "quotation"]
    openers = {q.split("\n")[0] for q in quotes}
    assert len(openers) >= 3, openers
    for th in inq["threads"].values():
        for m in th["messages"]:
            if m["kind"] == "quotation":
                assert f"{int(m['data']['quote']['unit_price'])}" in m["text"].replace(",", "")
    assert brain.numbers_preserved("₹1,200 for 1,000 units by 24 Dec", "Rs 1200 for 1000 units, by 24 Dec")
    assert not brain.numbers_preserved("₹1,200 per unit", "₹1,150 per unit")


def test_catalogue_match_guard_rejects_different_products():
    from procureai.assistant.brain import same_kind
    T = db.base_product_types()
    assert not same_kind("bulbs", T["led_panel"])
    assert not same_kind("CAT6 cable", T["cable"])
    assert same_kind("circuit breaker 32A", T["mcb"])
    assert same_kind("panel lights", T["led_panel"])


def test_yes_answers_the_latest_question_not_an_older_pending_one(monkeypatch):
    """Regression: "yes" to "search online?" once approved an older pending purchase order."""
    say("i want to order 1000 switch board of 15V and 3A")
    say("deliver to Pune Hinjewadi in 6 weeks")
    first = last_inquiry()
    say("we need 200 MCB 32A 10kA 4 pole for Hyderabad in 3 weeks")
    second = last_inquiry()
    assert first["id"] != second["id"]
    # ask again about the FIRST inquiry: its RFQ approval is now the latest question in the chat
    engine.handle_message(PM, "search online for 1000 switch boards")
    assert engine._last_asked(PM["email"])["id"] == first["id"]
    say("no")
    assert first["gates"][list(first["gates"])[-2]]["type"] in ("online_search", "send_rfq")
    assert second["gates"][second["gate"]]["status"] == "pending", "the other inquiry's approval must stay untouched"


def test_trust_factors_rate_vendors_without_reviews():
    from datetime import date
    from procureai.market.trust import trust_report
    base = {"id": "X", "name": "Shop", "type": "dealer", "reviews": [], "history": [], "flags": [], "certifications": [], "products": [],
            "established": None, "gst_verified": None, "online": {"supplier_check": None}}
    bare = trust_report(dict(base), date(2026, 12, 1))
    assert bare["rating_basis"].startswith("no evidence yet") and bare["vendor_rating"] == 3.0 and bare["coverage"] == 0
    assert all(f["score"] == 0.4 for f in bare["factors"] if f["applicable"]), "unknown = slightly sceptical, not neutral"
    good = trust_report(dict(base, public_rating={"value": 4.6, "count": 240, "best": 5},
                             signals={"domain": {"domain": "x.in", "registered": "2009-03-01"}, "osm_since": "2015-06-01", "https": True,
                                      "phone_consistent": True, "email_on_own_domain": True, "physical_address": True,
                                      "gstin": online.gstin_check("27AAPFU0939F1ZV", "Maharashtra")}), date(2026, 12, 1))
    assert good["score"] > bare["score"] + 15 and good["vendor_rating"] > bare["vendor_rating"] + 1
    assert any("GSTIN" in r for r in good["reasons"]) and any("domain" in e for f in good["factors"] for e in f["evidence"])
    bad = trust_report(dict(base, signals={"gstin": online.gstin_check("27AAPFU0939F1ZX", "Maharashtra"), "phone_consistent": False}), date(2026, 12, 1))
    assert any("invalid" in c for c in bad["concerns"]) and bad["score"] < bare["score"]
    # database vendors: buyer base (labelled synthetic) and repeat buyers count
    v = engine.vendor_trust("VND-001")
    bb = next(f for f in v["factors"] if f["key"] == "buyer_base")
    assert bb["known"] and bb["source"] == "synthetic" and 1 <= v["vendor_rating"] <= 5


def test_online_search_drops_non_suppliers_and_records_why(monkeypatch):
    item = {"key": "led_bulb", "label": "LED bulb", "osm_shop": "electrical", "search_terms": "led bulb wholesale",
            "product_type": {"label": "LED bulb", "unit": "pieces", "reference_price": 90}}
    shops = [{"source": "OpenStreetMap", "source_url": "u1", "osm_id": "node/1", "name": "Adani Electricity Mumbai Limited", "lat": 19.1, "lon": 72.9,
              "website": None, "phone": None, "email": None, "address": None, "tags": {"shop": "electrical"}},
             {"source": "OpenStreetMap", "source_url": "u2", "osm_id": "node/2", "name": "Shree Electricals", "lat": 19.1, "lon": 72.9,
              "website": None, "phone": "+91 22 2222 3333", "email": None, "address": "Dadar", "tags": {"shop": "electrical"}},
             {"source": "OpenStreetMap", "source_url": "u3", "osm_id": "node/3", "name": "Om Power Systems", "lat": 19.1, "lon": 72.9,
              "website": None, "phone": None, "email": None, "address": "Andheri", "tags": {"shop": "electrical"}}]
    monkeypatch.setattr(online, "osm_search", lambda *a, **k: [dict(c) for c in shops])
    monkeypatch.setattr(online, "osm_since", lambda i: None)
    verdicts = {"Om Power Systems": {"verdict": "not_supplier", "reason": "sells inverters and solar, not bulbs"}}
    monkeypatch.setattr(online, "supplier_check", lambda c, *a: verdicts.get(c["name"], {"verdict": "supplier", "reason": "electrical shop"}))
    res = online.discover(item, {"city": "Mumbai", "lat": 19.07, "lon": 72.88}, lambda m: None, chat_json=lambda m: {})
    assert [v["name"] for v in res["vendors"]] == ["Shree Electricals"]
    why = {e["name"]: e["reason"] for e in res["excluded"]}
    assert "Adani Electricity Mumbai Limited" in why and "inverters" in why["Om Power Systems"]


def test_overpass_busy_falls_back_to_nominatim(monkeypatch):
    monkeypatch.setattr(online, "_overpass", lambda q: (_ for _ in ()).throw(RuntimeError("busy")))
    monkeypatch.setattr(online, "nominatim_search", lambda *a, **k: [{"source": "OpenStreetMap", "source_url": "u", "osm_id": "node/9", "name": "Lamp House",
                                                                     "lat": 19.1, "lon": 72.9, "website": None, "phone": None, "email": None,
                                                                     "address": "Fort", "tags": {"shop": "lighting"}}])
    monkeypatch.setattr(online, "osm_since", lambda i: None)
    item = {"key": "led_bulb", "label": "LED bulb", "osm_shop": "lighting", "product_type": {"label": "LED bulb", "unit": "pieces"}}
    res = online.discover(item, {"city": "Mumbai", "lat": 19.07, "lon": 72.88}, lambda m: None)
    assert res["vendors"][0]["name"] == "Lamp House" and "Nominatim" in res["searched"][0]


def test_search_keys_are_never_returned():
    from procureai.market import search_keys
    search_keys.set_key("brave", "BSA-secret-key-123456")
    st = {p["provider"]: p for p in search_keys.status()}
    assert st["brave"]["configured"] and st["brave"]["hint"] == "…3456"
    assert "secret" not in json.dumps(st) and "Brave Search" in online.sources()
    search_keys.set_key("brave", None)
    assert not search_keys.get("brave")


def test_city_and_deadline_given_while_asked_for_type_are_kept_and_bare_yes_does_nothing(monkeypatch):
    monkeypatch.setattr(brain, "available", lambda: True)
    monkeypatch.setattr(brain, "interpret", lambda text, o, *h: {"intent": "new_requirement", "item": "bulbs", "item_quote": "bulbs", "quantity": 1000})
    monkeypatch.setattr(brain, "identify_item", lambda text, w, c, specific=False: {**BULB, "name": "bulb", "is_generic": not specific})
    monkeypatch.setattr(brain, "item_options", lambda w: [{"name": "LED bulb", "spec": "9 W, B22 base, 6500 K", "use": "offices"},
                                                         {"name": "LED bulb", "spec": "12 W, E27 base, 3000 K", "use": "lobbies"}])
    say("i need 1000 bulbs")
    inq = last_inquiry()
    msgs = say("Mumbai in 4 weeks, any")
    assert inq["draft"]["city"] == "Mumbai" and inq["draft"].get("deadline") and inq["draft"].get("clarify"), "details kept, type still asked"
    assert "which type" in msgs[-1]["text"].lower() and "couldn't work out" not in " ".join(m["text"] for m in msgs[-3:])
    n = len(engine.state()["inquiries"])
    msgs = say("yes")
    assert len(engine.state()["inquiries"]) == n and "not waiting for a yes" in msgs[-1]["text"]
    say("1")
    assert inq["status"] == "awaiting_rfq_approval", "city and deadline from before are used"


def test_full_flow_ratings_move_with_each_delivery():
    say("i want to order 1000 switch board of 15V and 3A")
    say("deliver to Pune Hinjewadi in 6 weeks")
    say("yes")
    inq = last_inquiry()
    ff(8.5)
    say("yes")
    ff(60)
    orders = [engine.state()["orders"][o] for o in inq["order_ids"]]
    assert orders and all(o["status"] == "delivered" for o in orders)
    log = engine.state()["rating_log"]
    for o in orders:
        entry = log[o["vendor_id"]][-1]
        assert entry["order_ref"] == o["id"] and entry["rating_before"] and entry["rating_after"]
        h = next(h for h in engine.vendor_public(o["vendor_id"])["history"] if h["order_ref"] == o["id"])
        assert "early_days" in h and "after_deadline" in h
    texts = [m["text"] for m in engine.chat_view(PM["email"])["messages"]]
    assert any("rating" in x and "→" in x for x in texts), "each delivery reports how the vendor's rating moved"
    card = engine.trust_card(orders[0]["vendor_id"])
    assert card["rating_log"] and card["trust"]["rating_basis"].endswith("with us")


def test_order_outcomes_raise_or_lower_the_rating():
    from datetime import date
    from procureai.market.trust import trust_report, order_score
    v = engine.vendor_public("VND-001")
    base = trust_report(v, date(2026, 12, 5))
    mk = lambda i, **k: {"order_ref": f"PO-T{i}", "placed": "2026-11-01", "product": "x", "qty": 10, "promised": "2026-11-20",
                         "delivered": "2026-11-20", "delay_days": 0, "issue": None, "source": "KayaAI order", **k}
    good = trust_report(dict(v, history=v["history"] + [mk(1, early_days=2), mk(2), mk(3, early_days=1)]), date(2026, 12, 5))
    bad = trust_report(dict(v, history=v["history"] + [mk(1, delay_days=9, after_deadline=True), mk(2, extra_money=8000),
                                                       mk(3, delay_days=4, issue="3 units damaged in transit")]), date(2026, 12, 5))
    assert good["vendor_rating"] > base["vendor_rating"] > bad["vendor_rating"]
    assert good["score"] > base["score"] > bad["score"]
    assert order_score(mk(0, early_days=2)) > order_score(mk(0)) > order_score(mk(0, delay_days=2)) > order_score(mk(0, delay_days=2, extra_money=500))
    assert any("more than the agreed PO price" in c for c in bad["concerns"])


def test_referrals_ask_non_competitors_and_turn_answers_into_ratings(monkeypatch):
    from procureai.market import referrals
    monkeypatch.setattr(brain, "available", lambda: True)
    monkeypatch.setattr(brain, "interpret", lambda text, o, *h: {"intent": "new_requirement", "item": "office tables", "item_quote": "office tables", "quantity": 40})
    monkeypatch.setattr(brain, "identify_item", lambda text, w, c, **k: {**TABLE})
    monkeypatch.setattr(engine.threading, "Thread", _NowThread)
    looked_up = []
    shops = [{"source": "OpenStreetMap", "source_url": f"https://www.openstreetmap.org/node/{i}", "osm_id": f"node/{i}", "name": n,
              "lat": 19.07 + i / 1000, "lon": 72.88, "website": None, "phone": None, "email": None, "address": f"Shop {i}, Andheri, Mumbai",
              "tags": {"shop": "furniture"}} for i, n in enumerate(["Real Desk House", "Andheri Furniture Mart", "Office Seating Co"], 1)]
    monkeypatch.setattr(online, "osm_search", lambda *a, **k: looked_up.append(a) or [dict(c) for c in shops])
    monkeypatch.setattr(online, "collect_signals", lambda *a: {})
    say("we need 40 office tables")
    say("Mumbai in 4 weeks, any")
    say("no")  # no online search
    msgs = say("ask our vendors for referrals")
    card = msgs[-1]["card"]
    assert card["type"] == "referral_ask" and msgs[-1]["gate_id"] and not looked_up, "nothing happens before approval"
    for r in card["data"]["referrers"]:
        assert r["orders_with_us"] >= 0 and "not a competitor" in r["why"]
    msgs = say("yes")
    assert "take time" in msgs[-1]["text"] and not any((m.get("card") or {}).get("type") == "referrals" for m in msgs), \
        "vendors don't answer instantly"
    ff(0.5)
    msgs = engine.chat_view(PM["email"])["messages"]
    rc = next(m for m in msgs if (m.get("card") or {}).get("type") == "referrals")["card"]["data"]
    assert rc["suppliers"], "referrers named real businesses from the map"
    names = {s["name"] for s in rc["suppliers"]}
    assert names <= {c["name"] for c in shops}
    s0 = rc["suppliers"][0]
    v = db.vendor_private(s0["vendor_id"])
    assert v["references"] and all(x["simulated"] for x in v["references"])
    assert any(f["key"] == "references" and f["known"] for f in engine.vendor_trust(v["id"])["factors"])
    assert any(c["chat"][0]["from"] == "buyer" for s in rc["suppliers"] for c in s["customers"])
    referrer = rc["conversations"][0]["referrer_id"]
    if rc["conversations"][0]["named"]:
        assert any("referral" in r for r in engine.vendor_trust(referrer)["reasons"]), "helping us counts for the referrer"
    assert last_inquiry()["candidates"] and any((c.get("online") or {}).get("referred_by") for c in last_inquiry()["candidates"])
    # competitor rule: for MCBs, vendors selling MCB / MCCB / distribution boards are never asked
    mcb_vendor = next(v for v in db.vendors_private() if "mccb" in v["categories"])
    assert referrals.competes(mcb_vendor, "mcb")
    assert not referrals.competes(mcb_vendor, "x_desk_table", "Desk table")


def test_business_found_again_is_merged_not_overwritten():
    c = {"source": "OpenStreetMap", "source_url": "u", "osm_id": "node/7", "name": "Twin Traders", "lat": 19.1, "lon": 72.9,
         "website": None, "phone": "+91 22 5555 0000", "email": None, "address": "Fort, Mumbai"}
    facts = {"pages_read": [], "pages_blocked": [], "reviews": [{"text": "Good tables, on time.", "rating": 5, "date": "2026-10-01", "by": "A"}]}
    t1 = {"label": "Desk table", "unit": "units", "reference_price": 6000}
    t2 = {"label": "Office chair", "unit": "units", "reference_price": 4000}
    v1 = online.build_vendor(c, facts, "x_desk_table", t1, "2026-12-01T00:00:00+00:00")
    v1["references"] = [{"kind": "customer", "score": 0.8}]
    online.save_vendors([v1])
    online.save_vendors([online.build_vendor(dict(c, phone=None), {"pages_read": [], "pages_blocked": [], "reviews": []}, "x_office_chair", t2,
                                             "2026-12-05T00:00:00+00:00")])
    v = next(x for x in online.load() if x["id"] == v1["id"])
    assert {p["type"] for p in v["products"]} == {"x_desk_table", "x_office_chair"}
    assert v["reviews"] and v["references"] and v["contact"]["phone"] == "+91 22 5555 0000"
    assert v["online"]["found_for"] == ["x_desk_table", "x_office_chair"]
    assert json.loads(online.FILE.read_text())["vendors"][0]["id"] == v1["id"], "saved to disk"



# ───────────────────────── sites, dates, wording, approvals, stock, evidence, portal ─────────────────────────

def test_dates_in_months_weeks_and_response_due_are_read_right():
    t = engine.now()
    d = parse.parse_requirement("by next month and to pune", t)
    assert d["city"] == "Pune" and 27 <= (parse.datetime.fromisoformat(d["deadline"]) - t).days <= 31
    assert parse.find_deadline("in 2 months", t) and (parse.find_deadline("in 2 months", t) - t).days >= 58
    assert parse.find_deadline("make it respond by 25 dec", t) is None, "a quote due date isn't the delivery date"
    assert parse.find_response_due("make it respond by 25 dec", t).day == 25


def test_two_projects_in_pune_asks_which_site_and_uses_the_full_address():
    say("i want to order 1000 switch board of 15V and 3A")
    msgs = say("deliver to our project site in Pune in 6 weeks")
    assert "2 projects in Pune" in msgs[-1]["text"] and "Hinjewadi" in msgs[-1]["text"] and "Chakan" in msgs[-1]["text"]
    msgs = say("2")
    inq = last_inquiry()
    dest = inq["requirement"]["destination"]
    assert dest["project_id"] == "PRJ-PUN-02" and "410501" in dest["address"]
    assert "Chakan" in inq["rfq"]["deliver_to"] and "410501" in inq["rfq"]["deliver_to"]


def test_option_named_in_a_sentence_is_understood():
    opts = [{"name": "Office Chair"}, {"name": "Steel Chair"}, {"name": "Plastic Chair"}]
    assert engine._option_named("office chair is good", opts)["name"] == "Office Chair"
    assert engine._option_named("the steel one", opts)["name"] == "Steel Chair"


def test_stock_is_not_shown_before_asking_but_vendors_state_it_in_quotes():
    v = db.vendors_private()[0]
    assert all("stock" not in p for p in engine.vendor_public(v["id"])["products"])
    say("i want to order 1000 switch board of 15V and 3A")
    msgs = say("deliver to Pune Hinjewadi in 6 weeks")
    card = msgs[-1]["card"]["data"]
    assert card["candidates"] and all("stock" not in c for c in card["candidates"])
    say("yes")
    ff(8.5)
    quotes = [th["quotes"][0] for th in last_inquiry()["threads"].values() if th["quotes"]]
    assert quotes and all("ready_stock" in q for q in quotes), "stock is known from the vendor's reply"


def test_quote_due_date_changes_the_rfq_not_the_delivery_date():
    say("i want to order 1000 switch board of 15V and 3A")
    say("deliver to Pune Hinjewadi in 6 weeks")
    inq = last_inquiry()
    need = inq["requirement"]["required_by"]
    due = (engine.now() + parse.timedelta(days=3)).strftime("%d %b")
    msgs = say(f"make them respond by {due}")
    assert inq["requirement"]["required_by"] == need
    assert engine._dt(inq["rfq"]["response_due"]).strftime("%d %b") == due and msgs[-1]["gate_id"]
    msgs = say(f"quotes by {engine._dt(need).strftime('%d %b')} please")
    assert "before the delivery deadline" in msgs[-1]["text"]


def test_deadline_nobody_can_meet_explains_the_earliest_date_and_why_not_selectable(monkeypatch):
    real = db.freight
    monkeypatch.setattr(db, "freight", lambda w, km: {**real(w, km), "transit_days": 9})
    monkeypatch.setattr(engine.db, "freight", db.freight)
    say("i want to order 1000 switch board of 15V and 3A")
    msgs = say("deliver to Pune Hinjewadi in 5 days")
    inq = last_inquiry()
    assert inq["status"] == "no_match" and "earliest" in msgs[-1]["text"] and not msgs[-1].get("gate_id")
    msgs = say("why can't I select vendors and send the RFQ?")
    assert "none can deliver by" in msgs[-1]["text"]
    monkeypatch.setattr(db, "freight", real)
    monkeypatch.setattr(engine.db, "freight", real)
    say("deadline in 6 weeks")
    assert last_inquiry()["status"] == "awaiting_rfq_approval", "a later deadline redoes the shortlist"


def test_why_cannot_send_answers_from_state_not_the_model(monkeypatch):
    monkeypatch.setattr(brain, "converse", lambda *a, **k: "Deadline: 12 Jan (made up)")
    say("i want to order 1000 switch board of 15V and 3A")
    say("deliver to Pune Hinjewadi in 6 weeks")
    msgs = say("why cant i able to select vendors and send the RFQ?", ENG)
    assert "made up" not in msgs[-1]["text"] and "Procurement Manager" in msgs[-1]["text"]


def test_referral_vendors_are_shown_and_only_ticked_ones_are_asked(monkeypatch):
    monkeypatch.setattr(brain, "available", lambda: True)
    monkeypatch.setattr(brain, "interpret", lambda text, o, *h: {"intent": "new_requirement", "item": "office tables", "item_quote": "office tables", "quantity": 40})
    monkeypatch.setattr(brain, "identify_item", lambda text, w, c, **k: {**TABLE})
    monkeypatch.setattr(engine.threading, "Thread", _NowThread)
    monkeypatch.setattr(online, "osm_search", lambda *a, **k: [])
    say("we need 40 office tables")
    msgs = say("Mumbai in 4 weeks, any")
    assert "ask our vendors" in msgs[-1]["text"].lower(), "both ways of finding suppliers are offered"
    say("no")
    msgs = say("ask our vendors for referrals")
    card, gid = msgs[-1]["card"]["data"], msgs[-1]["gate_id"]
    opts = [r["vendor_id"] for r in card["referrers"]]
    assert len(opts) > 3 and sum(r["preselected"] for r in card["referrers"]) == 3
    with pytest.raises(engine.GateError):
        engine.decide(PM, gid, "approve", {"vendor_ids": ["VND-NOT-OFFERED"]})
    engine.decide(PM, gid, "approve", {"vendor_ids": [opts[4]]})
    asked = engine.state().get("relations", {})
    assert set(asked) == {opts[4]}, "only the vendor the manager ticked was asked"


def test_pasted_google_and_justdial_ratings_count_in_the_rating():
    from procureai.market import evidence
    vid = db.vendors_private()[5]["id"]
    before = engine.vendor_trust(vid)
    evidence.add(vid, "4.9/5 Justdial · 200 votes\nGoogle 4.8 ★ (60 reviews)\n“Very good quality, delivered on time to our Chakan site.”\n"
                      "Service Rd, Shindevadi, Maharashtra 412205\n097646 12353", None, "Arjun Rao")
    after = engine.vendor_trust(vid)
    assert {r["source"] for r in after["public_ratings"]} == {"Justdial", "Google"}
    assert after["review_count"] == before["review_count"] + 1 and "public ratings" in after["rating_basis"]
    assert after["vendor_rating"] >= before["vendor_rating"]
    assert any("Phone pasted" in c for c in after["concerns"]) or not db.vendor_private(vid)["contact"].get("phone")


def test_vendor_portal_person_quotes_and_kaya_negotiates_with_them():
    say("i want to order 1000 switch board of 15V and 3A")
    msgs = say("deliver to Pune Hinjewadi in 6 weeks")
    rows = msgs[-1]["card"]["data"]["candidates"]
    vid = next(r["vendor_id"] for r in rows if r["recommended"])
    engine.set_portal_mode(vid, True, PM)
    say("yes")
    inq = last_inquiry()
    th = inq["threads"][vid]
    assert th["manual"] and th["awaiting"]["type"] == "rfq"
    ff(1)
    assert not th["quotes"], "no simulated agent answered for this vendor"
    view = engine.portal_view(vid)
    t0 = next(x for x in view["threads"] if x["inquiry_id"] == inq["id"])
    assert t0["actions"] == ["quotation", "regret"] and t0["rfq"]["quantity"] == 1000
    price = rows[0]["list_price"]
    engine.portal_reply(vid, inq["id"], "quotation", "", {"unit_price": price, "qty_by_required_date": 1000, "full_qty_date": inq["requirement"]["required_by"][:10]}, PM)
    assert th["quotes"][0]["by_person"] and th["awaiting"]["type"] == "counter_offer", "Kaya countered the person's quote"
    target = th["awaiting"]["target_unit_price"]
    engine.portal_reply(vid, inq["id"], "accept", "ok done", {}, PM)
    assert th["status"] == "final" and th["quotes"][-1]["unit_price"] == target
    convs = engine.vendor_conversations(vid)
    assert convs and convs[0]["by_person"] and any(m["text"] == "ok done" for m in convs[0]["messages"])


def test_vendor_portal_person_confirms_po_asks_extra_and_delivers():
    say("i want to order 1000 switch board of 15V and 3A")
    msgs = say("deliver to Pune Hinjewadi in 6 weeks")
    rows = msgs[-1]["card"]["data"]["candidates"]
    vid = next(r["vendor_id"] for r in rows if r["selectable"])
    engine.set_portal_mode(vid, True, PM)
    gid = msgs[-1]["gate_id"]
    engine.decide(PM, gid, "approve", {"vendor_ids": [vid]})
    inq = last_inquiry()
    need = inq["requirement"]["required_by"][:10]
    engine.portal_reply(vid, inq["id"], "quotation", "", {"unit_price": rows[0]["list_price"] * 0.8, "qty_by_required_date": 1000, "full_qty_date": need}, PM)
    engine.portal_reply(vid, inq["id"], "final_offer", "last price", {}, PM)
    assert inq["status"] == "awaiting_order_approval"
    say("yes")
    th = inq["threads"][vid]
    assert th["awaiting"]["type"] == "purchase_order"
    engine.portal_reply(vid, inq["id"], "order_ack", "", {"promised": need}, PM)
    o = engine.state()["orders"][inq["order_ids"][0]]
    assert o["status"] == "confirmed" and o["hidden"] is None
    ff(1.2)
    assert th["awaiting"]["type"] == "delivery_status_query", "Kaya asks the person for an update"
    engine.portal_reply(vid, inq["id"], "delivery_status", "", {"stage": "in_transit", "eta": need, "extra_per_unit": 5}, PM)
    assert o["extra_demand"]["refused"]
    ff(3)
    engine.portal_reply(vid, inq["id"], "delivery_status", "", {"stage": "delivered"}, PM)
    assert o["status"] == "delivered" and engine.state()["rating_log"][vid][-1]["order_ref"] == o["id"]


def test_broad_word_for_a_learned_item_asks_which_type_and_understands_the_site():
    key = learned.register({**TABLE}, db.base_product_types())
    assert parse.find_product("we need tables") == key
    msgs = say("yea i wanted to order some tables for my project at Pune")
    inq = last_inquiry()
    assert inq["draft"].get("clarify") and not inq["draft"].get("product_type"), "‘tables’ isn't assumed to be an office table"
    assert "Which type" in msgs[-1]["text"] and "Office table" in msgs[-1]["text"]
    msgs = say("office table is fine")
    assert inq["draft"]["product_type"] == key and "2 projects in Pune" in msgs[-1]["text"]
    say("i want 40 by the next month at the Data centre site")
    d = inq["draft"]
    assert d["site"] == "PRJ-PUN-01" and d["quantity"] == 40 and d.get("deadline")


def test_site_named_by_kind_or_manager_in_the_first_message():
    from procureai.market import projects
    assert projects.pick("the warehouse one", ["PRJ-PUN-01", "PRJ-PUN-02"]) == "PRJ-PUN-02"
    assert projects.pick("where Rohan is", ["PRJ-PUN-01", "PRJ-PUN-02"]) == "PRJ-PUN-01"
    assert projects.pick("2 chairs", ["PRJ-PUN-01", "PRJ-PUN-02"]) is None
    say("i want to order 1000 switch board of 15V and 3A")
    say("deliver to the pune data center in 6 weeks")
    assert last_inquiry()["requirement"]["destination"]["project_id"] == "PRJ-PUN-01"


def test_dropping_a_request_cancels_it_instead_of_reading_the_item():
    say("i want to order 1000 switch board of 15V and 3A")
    inq = last_inquiry()
    msgs = say("forget about it, i changed my plan, i dont want switch boards anymore")
    assert inq["status"] == "cancelled" and "cancelled" in msgs[-1]["text"] and "Nothing had been sent" in msgs[-1]["text"]


def test_cancel_after_rfq_tells_the_vendors_and_stops_events():
    say("i want to order 1000 switch board of 15V and 3A")
    say("deliver to Pune Hinjewadi in 6 weeks")
    say("yes")
    inq = last_inquiry()
    say("cancel the switch board request")
    assert inq["status"] == "cancelled" and not any(e.get("inquiry_id") == inq["id"] for e in engine.state()["events"])
    assert all(th["messages"][-1]["text"].startswith("Update on") for th in inq["threads"].values())


def test_model_reading_routes_change_of_item_and_approval(monkeypatch):
    say("i want to order 1000 switch board of 15V and 3A")
    say("deliver to Pune Hinjewadi in 6 weeks")
    inq = last_inquiry()
    monkeypatch.setattr(engine, "_understand", lambda u, text, g: {"intent": "approve", "confidence": 0.9})
    say("don't send it yet")
    assert inq["status"] == "awaiting_rfq_approval", "a negation is never read as approval"
    say("looks good, go ahead")
    assert inq["status"] == "rfq_sent"


def test_new_broad_request_asks_type_even_with_an_old_draft_of_that_item_open():
    learned.register({**TABLE}, db.base_product_types())
    say("i want to order 40 office tables")
    old = last_inquiry()
    assert old["draft"].get("product_type")
    msgs = say("i want to order some tables")
    new = last_inquiry()
    assert new is not old and new["draft"].get("clarify") and "Which type" in msgs[-1]["text"]


def test_a_different_kind_sharing_a_broad_word_is_learned_separately():
    office = learned.register({**TABLE}, db.base_product_types())
    conf = learned.register({**TABLE, "name": "conference table", "aliases": ["conference table", "office tables", "table"]}, db.base_product_types())
    assert conf != office
    assert not {"office tables", "table"} & set(db.product_types()[conf]["aliases"])
    assert learned.register({**TABLE, "name": "office tables", "aliases": ["office table"]}, db.base_product_types()) == office
    assert parse.bare_quantity("plastic ones, 200, for chakan by 20 jan, any") == 200 and parse.bare_quantity("by 15 jan") is None


def test_saved_online_shops_are_reused_for_related_items():
    """Shops found online for desks are saved and offered again for chairs (same trade), marked unconfirmed, without a new search."""
    desk = learned.register({**TABLE, "name": "desk table", "aliases": ["desk table", "desk"]}, db.base_product_types())
    chair = learned.register({**TABLE, "name": "plastic chair", "aliases": ["plastic chair"], "typical_price_inr": 600.0}, db.base_product_types())
    c = {"source": "OpenStreetMap", "source_url": "u", "osm_id": "node/9", "name": "Deccan Furniture", "lat": 18.59, "lon": 73.74,
         "website": None, "phone": "+91 20 5555 0000", "email": None, "address": "Hinjewadi, Pune"}
    v = online.build_vendor(c, {"pages_read": [], "pages_blocked": [], "reviews": []}, desk, db.product_types()[desk], "2026-12-01T00:00:00+00:00")
    online.save_vendors([dict(v, city="Pune")])
    merged = next(x for x in db.vendors_private() if x["id"] == v["id"])
    extra = next(p for p in merged["products"] if p["type"] == chair)
    assert extra["inferred"] and extra["inferred_from"] == "Desk table" and extra["price_source"] == "simulated"
    note = engine._saved_note({"words": "plastic chairs", "domain": "other"}, {"city": "Pune"})
    assert "Deccan Furniture" in note and "only" not in note
    assert "electrical suppliers only" in engine._saved_note({"words": "plastic chairs", "domain": "other"}, {"city": "Chennai"}) or "Pune" in \
        engine._saved_note({"words": "plastic chairs", "domain": "other"}, {"city": "Chennai"})


def test_soft_preference_is_kept_sent_and_answered():
    say("i want to order 1000 switch board of 15V and 3A, preferably white")
    say("deliver to Pune Hinjewadi in 6 weeks")
    inq = last_inquiry()
    assert engine.preferences(["any colour will work but preferably black"]) == ["black"]
    assert inq["requirement"]["preferences"] == ["white"] and "preferably white" in inq["requirement"]["spec_text"]
    say("yes")
    ff(8)
    rfq = next(m for th in inq["threads"].values() for m in th["messages"] if m["kind"] == "rfq")
    assert "preferably white" in rfq["text"]
    quotes = [th["quotes"][0] for th in inq["threads"].values() if th["quotes"]]
    assert quotes and all(q["preferences"][0]["wish"] == "white" for q in quotes)
    qt = next(m for th in inq["threads"].values() for m in th["messages"] if m["kind"] == "quotation")
    assert "white" in qt["text"].lower()


def test_rewrite_that_swaps_buyer_and_supplier_is_rejected():
    po = "Dear Sir/Madam,\n\nPleased to confirm our order.\n\nPO PO-2027-1001\n701 units @ ₹3,675/unit + 18% GST\n\nRegards,\nArjun Rao"
    swapped = "Hello Arjun,\n\nThank you for placing the order with us.\n\nPO PO-2027-1001\n701 units @ ₹3,675/unit + 18% GST\n\nThanks & regards,\nSales Team | Briton Furniture"
    style = {"role": "buyer", "me": {"first": "Arjun", "name": "Arjun Rao", "company": "Kaya"},
             "them": {"first": "Sales Team", "name": "Sales Team", "company": "Briton Furniture"}}
    assert not brain.roles_preserved(po, swapped, style)
    assert brain.roles_preserved(po, po.replace("Pleased to confirm", "Happy to confirm"), style)
    st = {"inquiries": {"I": {"threads": {"V": {"messages": [{"from": "buyer", "polished": True, "template_text": po, "text": swapped}]}}}}}
    engine._undo_role_swaps(st)
    assert st["inquiries"]["I"]["threads"]["V"]["messages"][0]["text"] == po


def test_user_offer_record_lookup_and_delivery_forecast():
    say("i want to order 1000 switch board of 15V and 3A")
    say("deliver to Pune Hinjewadi in 6 weeks")
    say("yes")
    inq = last_inquiry()
    ff(8)
    th = next(th for th in inq["threads"].values() if th["status"] == "final")
    cur = th["quotes"][-1]["unit_price"]
    r = engine.buyer_message(PM, inq["id"], th["vendor_id"], f"This is my last offer: ₹{cur * 0.97:.2f} per unit")
    assert "your offer" in r["note"] and th["status"] == "negotiating" and th["messages"][-1]["by_user"]
    ff(3)
    assert th["status"] == "final" and len(th["quotes"]) >= 2
    assert any("on your offer" in m["text"] for m in engine.chat_view(PM["email"])["messages"])
    # a second, unrelated request is newer; asking for a named vendor's record still finds the right one
    say("i want to order 50 MCB 32A by 20 feb to Pune Hinjewadi")
    name = th["vendor_name"]
    msgs = say(f"can i get the communication record with {name}?")
    assert msgs[-1]["card"]["type"] == "thread" and msgs[-1]["card"]["data"]["vendor_id"] == th["vendor_id"]
    # order, then our own forecast next to the vendor's date
    engine.decide(PM, inq["gate"], "approve", {})
    ff(1)
    o = engine.state()["orders"][inq["order_ids"][0]]
    fc = engine.view_order(o)["forecast"]
    assert fc and fc["vendor_says"] and fc["date"] >= fc["earliest"] and fc["reasons"] and fc["confidence"] in ("high", "medium", "low")
    msgs = say("whats the status of switch board delivery? can you predict the arrival date?")
    assert "forecast" in msgs[-1]["text"]


def test_order_stage_changes_only_through_the_conversation():
    say("i want to order 1000 switch board of 15V and 3A")
    say("deliver to Pune Hinjewadi in 6 weeks")
    say("yes")
    inq = last_inquiry()
    ff(8)
    say("yes")
    ff(60)
    assert inq["order_ids"]
    for oid in inq["order_ids"]:
        o = engine.state()["orders"][oid]
        th = inq["threads"][o["vendor_id"]]
        msgs = th["messages"]
        stages = [c["stage"] for c in o["checkins"]]
        assert stages == sorted(stages, key=brain.STAGES.index), "never backwards"
        for prev, cur in zip(["placed"] + stages, stages):
            if cur == prev:
                continue
            # the vendor said it in words, and we acknowledged it in the thread before the tag moved
            said = [i for i, m in enumerate(msgs) if m["from"] == "vendor" and brain.stage_said(m.get("template_text") or m["text"]) == cur]
            assert said, (oid, cur)
            assert any(m["kind"] == "stage_ack" and m["from"] == "buyer" for m in msgs[said[0] + 1:]), (oid, cur)
        assert o["stage"] == "delivered" and o["stage_basis"]["stage"] == "delivered"
    assert brain.stage_said("Manufacturing in progress, we are on track for 11 Feb") == "in_production"
    assert brain.stage_said("We are on track for 11 Feb") is None
    assert not brain.meaning_preserved("Production is going on. Expected delivery 11 Feb.", "Good news, it was delivered on 11 Feb.")
    assert not brain.meaning_preserved("In transit since 22 Jan.", "Hi [Recipient's Name], in transit since 22 Jan.")


def test_spending_on_a_project_is_answered_from_orders_and_yep_answers_the_earlier_question():
    say("i want to order 1000 switch board of 15V and 3A")
    say("deliver to Pune Hinjewadi in 6 weeks")
    say("yes")
    ff(8)
    say("yes")
    inq = last_inquiry()
    total = sum(engine.state()["orders"][o]["total"] for o in inq["order_ids"])
    msgs = say("i want to know how much investment have i done till now on the data centre project at pune?")
    text = msgs[-1]["text"]
    assert "Hinjewadi Data Centre" in text and engine._rs(total) in text
    assert "committed" in text.lower() and "Project record" in text and "aren't tracked" in text
    assert len([i for i in engine.state()["inquiries"].values()]) == 1, "a spending question doesn't start a request"
    # "yep" to an offer about the earlier question answers that question instead of a canned reply
    engine.post(PM["email"], "i want to know how much we spent on chakan", role="user", author=PM["name"], at=engine.now())
    engine.post(PM["email"], "Would you like me to fetch this information now?", at=engine.now())
    msgs = say("yep")
    assert "Chakan" in msgs[-1]["text"] and "not waiting" not in msgs[-1]["text"]
    # the model may not promise to come back later
    assert brain.PROMISE.search("I'm checking the financial records now. Once I have the details, I'll share them.")
    # a price is not a quantity
    assert parse.find_quantity("my budget is 3000 per chair", None) is None and parse.find_budget("my budget is 3000 per chair") == 3000


def test_order_for_this_site_sends_the_request_to_that_project():
    engine.handle_message(PM, "i want to order 200 MCB 32A in 4 weeks", site="PRJ-PUN-02")
    inq = last_inquiry()
    assert inq["draft"]["site"] == "PRJ-PUN-02" and inq["draft"]["city"] == "Pune"
    engine.handle_message(PM, "need 100 MCB 32A for Chennai in 4 weeks", site="PRJ-PUN-02")
    assert last_inquiry()["draft"]["city"] == "Chennai", "a site or city in the message wins over the page it was sent from"


def test_project_order_history_comes_from_vendor_history_and_fits_the_project():
    from procureai.market import project_history, projects as P
    links = project_history.links()
    assert links.get("PRJ-NOI-07"), "a completed project shows what was bought"
    for pid, rows in links.items():
        p = P.get(pid)
        assert sum(r["value_incl_gst"] or 0 for r in rows) <= project_history.MATERIALS_SHARE * p["spent_inr"]
        for r in rows:
            v = db.vendor_private(r["vendor_id"])
            h = next(h for h in v["history"] if h["order_ref"] == r["ref"])  # every row cites a real history record
            assert (h["product"], h["qty"], h["delivered"]) == (r["product"], r["quantity"], r["delivered"])
            assert p["start"] <= r["placed"] <= p["end"] and r["km"] <= project_history.MAX_KM
    refs = [r["ref"] + r["vendor_id"] for rows in links.values() for r in rows]
    assert len(refs) == len(set(refs)), "an order belongs to one project"


def test_complaint_about_a_delivered_order_is_drafted_approved_sent_and_answered():
    say("i want to order 1000 switch board of 15V and 3A")
    say("deliver to Pune Hinjewadi in 6 weeks")
    say("yes")
    ff(8)
    say("yes")
    ff(60)
    inq = last_inquiry()
    o = engine.state()["orders"][inq["order_ids"][0]]
    assert o["status"] == "delivered"
    n_inq = len(engine.state()["inquiries"])
    msgs = say(f"from the {o['quantity']} modular switch board delivered at Pune, 30 are damaged. complain to the vendor and ask for repayment")
    assert len(engine.state()["inquiries"]) == n_inq, "a complaint is not a new purchase"
    card = msgs[-1]["card"]
    assert card["type"] == "vendor_message" and card["data"]["claim"]["qty"] == 30 and card["data"]["claim"]["remedy"] == "refund"
    assert card["data"]["claim"]["issue"] == "damaged" and o["id"] in card["data"]["draft"] and "30" in card["data"]["draft"]
    th = inq["threads"][o["vendor_id"]]
    before = len(th["messages"])
    assert len(th["messages"]) == before and not o.get("claims"), "nothing is sent before approval"
    say("yes")
    assert o["claims"][0]["status"] == "raised" and th["messages"][-1]["kind"] == "complaint"
    ff(3)
    assert o["claims"][0]["status"] in ("accepted", "counter_replacement", "partial", "evidence_needed", "disputed")
    assert any("replied on complaint" in m["text"] for m in engine.chat_view(PM["email"])["messages"])


def test_complaint_asks_how_many_and_a_bare_number_is_never_a_cancel(monkeypatch):
    say("i want to order 1000 switch board of 15V and 3A")
    say("deliver to Pune Hinjewadi in 6 weeks")
    say("yes")
    ff(8)
    say("yes")
    ff(60)
    say("i need 20 office chairs")  # an unrelated draft that a misread "12" could cancel
    monkeypatch.setattr(brain, "understand", lambda *a, **k: {"intent": "cancel_request", "confidence": 0.9})
    say("some switch boards from that delivery were broken, please get them replaced")
    msgs = say("12")
    assert msgs[-1]["card"] and msgs[-1]["card"]["type"] == "vendor_message" and msgs[-1]["card"]["data"]["claim"]["qty"] == 12
    assert any(i["status"] == "collecting" for i in engine.state()["inquiries"].values()), "the open draft was not cancelled"


# ── before any shortlist: "also search online? ask our vendors for suggestions? both?"

def test_every_request_asks_where_else_to_look_before_the_shortlist(monkeypatch):
    monkeypatch.setattr(engine, "ASK_SOURCING", True)
    say("i want to order 1000 switch board of 15V and 3A")
    msgs = say("deliver to Pune Hinjewadi in 6 weeks")
    inq = last_inquiry()
    m = msgs[-1]
    assert m["card"]["type"] == "sourcing_choice" and m["gate_id"] and inq["status"] == "choosing_sources"
    assert "online" in m["text"].lower() and "suggestions" in m["text"].lower() and "both" in m["text"].lower()
    assert "take time" in m["text"], "the manager is told vendor replies are slow"
    d = m["card"]["data"]
    assert d["in_database"] > 0 and d["referrers"], "database count shown; non-competitor vendors listed"
    assert all("not a competitor" in r["why"] for r in d["referrers"])
    assert not any((x.get("card") or {}).get("type") == "shortlist" for x in msgs), "no vendor options before the choice"
    msgs = say("just our database")
    assert msgs[-1]["card"]["type"] == "shortlist" and inq["status"] == "awaiting_rfq_approval"
    assert not inq.get("online") and not engine.state().get("relations"), "nothing searched or sent"


def test_choosing_both_searches_online_messages_vendors_and_waits_for_replies(monkeypatch):
    monkeypatch.setattr(engine, "ASK_SOURCING", True)
    monkeypatch.setattr(brain, "available", lambda: True)
    monkeypatch.setattr(brain, "interpret", lambda text, o, *h: {"intent": "new_requirement", "item": "office tables", "item_quote": "office tables", "quantity": 40})
    monkeypatch.setattr(brain, "identify_item", lambda text, w, c, **k: {**TABLE})
    monkeypatch.setattr(brain, "review_labeller", lambda: None)
    monkeypatch.setattr(brain, "_json", lambda m, **k: {})
    monkeypatch.setattr(engine.threading, "Thread", _NowThread)
    shops = [{"source": "OpenStreetMap", "source_url": f"https://www.openstreetmap.org/node/{i}", "osm_id": f"node/{i}", "name": n,
              "lat": 19.07 + i / 1000, "lon": 72.88, "website": None, "phone": None, "email": None, "address": f"Shop {i}, Andheri, Mumbai",
              "tags": {"shop": "furniture"}} for i, n in enumerate(["Real Desk House", "Andheri Furniture Mart"], 1)]
    monkeypatch.setattr(online, "osm_search", lambda *a, **k: [dict(c) for c in shops])
    monkeypatch.setattr(online, "collect_signals", lambda *a: {})
    searched = []

    def fake_discover(item, dest, progress, chat_json=None, review_llm=None, limit=6):
        searched.append(dest["city"])
        facts = {"pages_read": [], "pages_blocked": [], "sells_item": True, "item_evidence": "Office tables", "reviews": []}
        return {"vendors": [online.build_vendor(dict(shops[0]), facts, item["key"], item["product_type"], "2026-12-04T00:00:00+00:00")],
                "searched": ["OpenStreetMap: 1 business"], "error": None}
    monkeypatch.setattr(online, "discover", fake_discover)
    say("we need 40 office tables")
    msgs = say("Mumbai in 4 weeks, any")
    assert msgs[-1]["card"]["type"] == "sourcing_choice" and not searched
    msgs = say("both please")
    inq = last_inquiry()
    assert searched == ["Mumbai"], "online search ran"
    told = " ".join(x["text"] for x in msgs[-6:])
    assert "messaged" in told and "take time" in told
    assert inq["status"] == "asking_referrals" and inq["sourcing"]["pending"] == ["referrals"]
    assert not any((x.get("card") or {}).get("type") == "shortlist" for x in msgs), "options wait for the vendors' replies"
    assert set(engine.state()["relations"]) == set(inq["gates"][[g for g in inq["gates"]][0]]["decision_data"]["vendor_ids"])
    ff(0.5)
    msgs = engine.chat_view(PM["email"])["messages"]
    cards = [x["card"]["type"] for x in msgs if x.get("card")]
    assert "referrals" in cards and cards[-1] == "shortlist" and inq["status"] == "awaiting_rfq_approval"


def test_dont_wait_shows_options_now_and_late_replies_update_them(monkeypatch):
    monkeypatch.setattr(engine, "ASK_SOURCING", True)
    monkeypatch.setattr(engine.threading, "Thread", _NowThread)
    monkeypatch.setattr(online, "osm_search", lambda *a, **k: [])
    say("i want to order 1000 switch board of 15V and 3A")
    say("deliver to Pune Hinjewadi in 6 weeks")
    msgs = say("ask the vendors for suggestions")
    inq = last_inquiry()
    assert inq["sourcing"]["choice"] == ["referrals"] and inq["status"] == "asking_referrals"
    assert "take time" in msgs[-1]["text"]
    msgs = say("don't wait, show me the options now")
    assert msgs[-1]["card"]["type"] == "shortlist" and inq["status"] == "awaiting_rfq_approval"
    ff(0.5)
    msgs = engine.chat_view(PM["email"])["messages"]
    assert any((x.get("card") or {}).get("type") == "referrals" for x in msgs[-4:]) and msgs[-1]["card"]["type"] == "shortlist"


@pytest.mark.parametrize("text,want", [
    ("both", ("approve", True, True)), ("1 and 2", ("approve", True, True)),
    ("search online but don't ask vendors", ("approve", True, False)),
    ("skip online, ask vendors for suggestions", ("approve", False, True)),
    ("just our database", ("reject", None, None)), ("no thanks, neither", ("reject", None, None)),
])
def test_sourcing_answers_in_words(text, want):
    got = engine._sourcing_answer(text, {"data": {"online": True}})
    assert got[0] == want[0] and (want[1] is None or (got[1]["online"], got[1]["referrals"]) == want[1:])


def test_chats_list_every_conversation_latest_first(monkeypatch):
    monkeypatch.setattr(engine.threading, "Thread", _NowThread)
    say("i want to order 1000 switch board of 15V and 3A")
    say("deliver to Pune Hinjewadi in 6 weeks")
    say("yes")
    ff(2)
    chats = engine.all_chats()
    assert chats and all(a["updated_at"] >= b["updated_at"] for a, b in zip(chats, chats[1:])), "latest first"
    c = chats[0]
    assert c["kind"] == "rfq" and c["with_kind"] == "vendor" and c["last_text"]
    full = engine.chat_detail(c["key"])
    assert len(full["messages"]) == c["count"] and full["messages"][-1]["text"].startswith(c["last_text"][:50])
    assert engine.chat_detail("rfq|nope|nope") is None


def test_clear_chat_clears_the_window_not_the_history():
    say("i want to order 1000 switch board of 15V and 3A")
    before = len(engine._chat(PM["email"]))
    msgs = say("could you clean the previous messages between me and you?")
    assert len(msgs) == 1 and "cleared this window" in msgs[0]["text"] and "Nothing is deleted" in msgs[0]["text"]
    assert len(engine._chat(PM["email"])) == before + 2, "history is kept"
    assert engine.chat_view(PM["email"])["hidden"] == before + 1
    assert last_inquiry()["status"] == "collecting", "clearing the window doesn't touch requests"
    msgs = say("show earlier messages")
    assert len(msgs) == before + 4 and engine.chat_view(PM["email"])["hidden"] == 0
    engine.clear_chat(PM["email"])  # the button
    assert engine.chat_view(PM["email"])["messages"] == [] and engine.chat_view(PM["email"], everything=True)["messages"]


def test_open_a_page_from_the_chat():
    msgs = say("take me to the chats page")
    assert msgs[-1]["card"] == {"type": "link", "data": {"href": "/app/chats", "label": "Open Chats"}}


def test_converse_never_claims_it_cleared_anything():
    assert brain.PROMISE.search("Sure, Arjun! Let's start fresh. What item would you like?")
    assert brain.PROMISE.search("I've cleared our chat history.")


def test_remembers_a_past_order_then_asks_what_to_do_about_defects():
    say("i want to order 1000 switch board of 15V and 3A")
    say("deliver to Pune Hinjewadi in 6 weeks")
    say("yes")
    ff(8)
    say("yes")
    ff(60)
    inq = last_inquiry()
    o = engine.state()["orders"][inq["order_ids"][0]]
    n_inq = len(engine.state()["inquiries"])
    msgs = say(f"do you remember the {inq['requirement']['quantity']} switch boards we ordered?")
    assert len(engine.state()["inquiries"]) == n_inq, "a question about the past is not a new order"
    assert msgs[-1]["text"].startswith("Yes, I remember") and o["vendor_name"] in msgs[-1]["text"] and msgs[-1]["card"]["type"] == "delivery"
    msgs = say("3 of them were defected")
    assert len(engine.state()["inquiries"]) == n_inq
    if len(inq["order_ids"]) > 1:  # split order: it asks which vendor's, and the vendor's name answers it
        assert "Which order" in msgs[-1]["text"]
        msgs = say(f"the ones from {o['vendor_name']}")
    assert "What would you like me to do?" in msgs[-1]["text"] and "refund" in msgs[-1]["text"] and not msgs[-1].get("card"), \
        "it asks refund / replacement / complaint before drafting anything"
    msgs = say("3")
    card = msgs[-1]["card"]
    assert card["type"] == "vendor_message" and card["data"]["claim"]["qty"] == 3 and card["data"]["claim"]["remedy"] == "complaint_only"
    assert "explanation" in msgs[-1]["text"] or "decide on refund or replacement" in msgs[-1]["text"]


def test_an_old_site_question_never_swallows_a_new_request():
    say("i want to order 1000 switch board of 15V and 3A")
    msgs = say("deliver to Pune in 6 weeks")
    sw = last_inquiry()
    assert sw["draft"].get("site_options") and not sw["draft"].get("site"), msgs[-1]["text"]
    say("what is the difference between MCB and MCCB?")
    say("how are you?")
    say("i need 50 MCB 32A for the BKC office in 3 weeks")
    assert not sw["draft"].get("site"), "the switch request's old site question was not answered by an unrelated order"
    new = last_inquiry()
    assert new["id"] != sw["id"] and new["draft"]["product_type"] == "mcb"


# ── photos: attach in the assistant or in a vendor conversation; they travel with the complaint as evidence

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def _photos(monkeypatch, tmp_path, n=2):
    from procureai.assistant import uploads
    monkeypatch.setattr(uploads, "DIR", tmp_path / "uploads")
    monkeypatch.setattr(uploads, "INDEX", tmp_path / "uploads" / "index.json")
    return [uploads.save(PNG, f"chair{i}.png", PM["email"])["id"] for i in range(n)]


def test_only_real_photos_are_accepted(monkeypatch, tmp_path):
    from procureai.assistant import uploads
    _photos(monkeypatch, tmp_path, 0)
    with pytest.raises(uploads.UploadError):
        uploads.save(b"<html>not a photo</html>", "evil.png", PM["email"])
    m = uploads.save(PNG, "../../etc/x.png", PM["email"])
    assert m["type"] == "image/png" and m["name"] == "x.png" and uploads.path(m["id"]).exists()
    assert uploads.resolve([m["id"]], "someone@else") == [], "you can only attach your own uploads"


def _delivered_order():
    say("i want to order 1000 switch board of 15V and 3A")
    say("deliver to Pune Hinjewadi in 6 weeks")
    say("yes")
    ff(8)
    say("yes")
    ff(60)
    inq = last_inquiry()
    return inq, engine.state()["orders"][inq["order_ids"][0]]


def test_photos_with_a_complaint_go_to_the_vendor_as_evidence(monkeypatch, tmp_path):
    inq, o = _delivered_order()
    ids = _photos(monkeypatch, tmp_path)
    engine.handle_message(PM, f"30 of the {o['quantity']} switch boards from {o['vendor_name']} are damaged, ask for a refund", attachments=ids)
    msgs = engine.chat_view(PM["email"])["messages"]
    assert [a["id"] for a in msgs[-2]["attachments"]] == ids, "the photos show on the user's message"
    card = msgs[-1]["card"]
    assert card["type"] == "vendor_message" and [a["id"] for a in card["data"]["attachments"]] == ids and "photos will be attached" in msgs[-1]["text"]
    say("yes")
    th = inq["threads"][o["vendor_id"]]
    sent = th["messages"][-2] if th["messages"][-1]["from"] != "buyer" else th["messages"][-1]
    assert sent["kind"] == "complaint" and [a["id"] for a in sent["attachments"]] == ids
    assert o["claims"][0]["photos"] and "with 2 photos" in engine.chat_view(PM["email"])["messages"][-1]["text"]


def test_photos_sent_in_the_vendor_conversation_answer_their_request_for_evidence(monkeypatch, tmp_path):
    inq, o = _delivered_order()
    say(f"30 of the {o['quantity']} switch boards from {o['vendor_name']} are damaged, ask for a refund")
    say("yes")
    claim = o["claims"][0]
    claim["status"] = "evidence_needed"  # they asked for photos
    ids = _photos(monkeypatch, tmp_path, 1)
    r = engine.buyer_message(PM, inq["id"], o["vendor_id"], "", ids)
    assert "evidence" in r["note"] and claim["status"] == "evidence_sent"
    last = [m for m in inq["threads"][o["vendor_id"]]["messages"] if m["from"] == "buyer"][-1]
    assert last["attachments"][0]["id"] == ids[0] and "1 photo attached" in last["text"]


def test_photos_alone_ask_what_they_are_for_and_are_kept(monkeypatch, tmp_path):
    ids = _photos(monkeypatch, tmp_path, 1)
    engine.handle_message(PM, "", attachments=ids)
    msgs = engine.chat_view(PM["email"])["messages"]
    assert msgs[-2]["attachments"] and "What is it for?" in msgs[-1]["text"]
    assert engine.state()["user_photos"][PM["email"]]["items"][0]["id"] == ids[0]
    with pytest.raises(engine.GateError):
        engine.handle_message(PM, "   ", attachments=[])


def test_saying_you_have_photos_asks_for_them_instead_of_sending_the_sentence(monkeypatch, tmp_path):
    inq, o = _delivered_order()
    say(f"30 of the {o['quantity']} switch boards from {o['vendor_name']} are damaged, ask for a refund")
    say("yes")
    claim = o["claims"][0]
    claim["status"] = "evidence_needed"
    n = len(inq["threads"][o["vendor_id"]]["messages"])
    msgs = say("i do have photos")
    assert "attach the photos" in msgs[-1]["text"] and len(inq["threads"][o["vendor_id"]]["messages"]) == n, "nothing sent without the photos"
    ids = _photos(monkeypatch, tmp_path, 2)
    engine.handle_message(PM, "here they are, GRN notes 30 broken", attachments=ids)
    sent = [m for m in inq["threads"][o["vendor_id"]]["messages"] if m["from"] == "buyer"][-1]
    assert len(sent["attachments"]) == 2 and "GRN notes 30 broken" in sent["text"] and claim["status"] == "evidence_sent"


def test_asking_for_a_refund_instead_of_the_agreed_replacement_changes_the_same_claim():
    inq, o = _delivered_order()
    say(f"3 of the {o['quantity']} switch boards from {o['vendor_name']} are defective, ask for a replacement")
    say("yes")
    claim = o["claims"][0]
    claim.update(status="accepted", agreed_qty=3, days=12, answered_at=claim["created_at"])  # the vendor agreed to replace 3 in 12 days
    msgs = say("ask them for refund as i dont have 12 days for replacement")
    assert len(o["claims"]) == 1, "no new complaint: same claim, different remedy"
    assert claim["remedy"] == "refund" and claim["qty"] == 3 and claim["status"] == "raised"
    sent = [m for m in inq["threads"][o["vendor_id"]]["messages"] if m["from"] == "buyer"][-1]["text"]
    assert "refund for the 3 units" in sent and "instead of a replacement" in sent and "12 days" in sent
    assert "12 of" not in msgs[-1]["text"] and "late" not in msgs[-1]["text"]


def test_days_are_never_counted_as_units():
    assert engine._durations("i dont have 12 days for replacement") == {12}
    assert engine._durations("3 chairs broke") == set()


def _two_sites():
    first, o1 = _delivered_order()
    say("i want to order 400 switch board of 15V and 3A")
    say("deliver to BKC office in 6 weeks")
    say("yes")
    ff(8)
    say("yes")
    ff(60)
    second = last_inquiry()
    assert second["id"] != first["id"] and second["order_ids"]
    return first, second


def test_recall_asks_which_site_when_the_same_item_was_bought_for_two():
    first, second = _two_sites()
    msgs = say("do you remember the switch boards we ordered")
    assert "Which one do you mean?" in msgs[-1]["text"] and "Hinjewadi" in msgs[-1]["text"] and "BKC" in msgs[-1]["text"]
    msgs = say("the BKC one")
    assert msgs[-1]["card"]["type"] == "delivery"
    assert {d["order_id"] if "order_id" in d else d["id"] for d in msgs[-1]["card"]["data"]} == set(second["order_ids"])
    msgs = say("and the one at hinjewadi?")  # same item, the other site: a question about it, not a new request
    assert {d["order_id"] if "order_id" in d else d["id"] for d in msgs[-1]["card"]["data"]} == set(first["order_ids"])


def test_recall_does_not_ask_when_the_site_is_named():
    first, second = _two_sites()
    msgs = say("do you remember the switch boards we ordered for hinjewadi")
    assert "Which one" not in msgs[-1]["text"]
    assert {d["order_id"] if "order_id" in d else d["id"] for d in msgs[-1]["card"]["data"]} == set(first["order_ids"])


def test_a_po_placed_after_the_needed_by_date_is_not_the_vendors_delay():
    _, o = _delivered_order()
    o["required_by"] = "2020-01-01T00:00:00+00:00"
    assert "vendor NOT late" in engine._timeliness(o) and "days late" not in engine._timeliness(o)


@pytest.mark.parametrize("text,qty", [("by 15 Nov", None), ("need it by 15 November", None), ("20000 nos by 15 Nov", 20000),
                                      ("200 units by 3rd Dec 2028", 200), ("by 15/11/2028", None), ("500 bags of cement", 500)])
def test_a_date_is_never_a_quantity(text, qty):
    from datetime import datetime, timezone
    assert parse.parse_requirement(text, datetime(2028, 10, 8, tzinfo=timezone.utc)).get("quantity") == qty


def test_the_users_counting_unit_is_kept():
    assert parse.find_unit("500 bags of cement") == "bags" and parse.find_unit("20 tonnes of steel") == "tonnes"
    assert parse.find_unit("40 chairs") is None and parse.find_unit("by 15 Nov") is None


def test_a_different_item_is_not_the_open_requests_item():
    assert engine._same_thing("switches", "switch") and not engine._same_thing("bricks", "switch")


def _quoted(monkeypatch, moves):
    """A request out for quotation, with the model's negotiation moves scripted (a function of the facts it's given)."""
    seen = []
    def fake(facts, conv, org, cap, **k):
        seen.append((facts, conv))
        return moves(facts)
    monkeypatch.setattr(brain, "available", lambda: True)
    monkeypatch.setattr(brain, "negotiate", fake)
    monkeypatch.setattr(brain, "understand", lambda *a, **k: {})
    monkeypatch.setattr(brain, "interpret", lambda *a, **k: {})
    monkeypatch.setattr(brain, "converse", lambda *a, **k: "ok")
    monkeypatch.setattr(brain, "queue_polish", lambda *a, **k: None)
    say("i want to order 1000 switch board of 15V and 3A")
    say("deliver to Pune Hinjewadi in 6 weeks")
    say("yes")
    ff(1.5)
    return last_inquiry(), seen


def _price(facts):
    return float(facts["their current price per unit"].replace("₹", "").replace(",", ""))


def test_negotiation_follows_the_models_reading_of_the_conversation(monkeypatch):
    def moves(f):
        p = _price(f)
        if f["rounds we have countered so far"] >= 2:
            return {"decision": "close", "target_unit_price": None, "reason": "they barely moved", "message": None}
        return {"decision": "counter", "target_unit_price": round(p * 0.96), "ask_freight": False, "reason": "they have room",
                "message": f"Thanks. Given the volume, could you do Rs {round(p * 0.96)} per unit? We can confirm quickly."}
    inq, seen = _quoted(monkeypatch, moves)
    assert seen, "the model was asked"
    facts, conv = seen[0]
    assert "their current price per unit" in facts and any(m["role"] == "vendor" for m in conv), "it sees the facts and the conversation"
    th = next(th for th in inq["threads"].values() if th["buyer_rounds"])
    ours = [m for m in th["messages"] if m["from"] == "buyer" and m.get("kind") == "counter_offer"]
    assert ours[0]["data"]["by"] == "qwen" and ours[0]["data"]["reason"] == "they have room"
    assert str(int(ours[0]["data"]["target_unit_price"])) in ours[0]["text"]
    ff(3)
    assert all(t_["buyer_rounds"] <= 2 for t_ in inq["threads"].values()), "it closed when the model said so"


def test_an_unusable_model_price_never_goes_to_the_vendor(monkeypatch):
    # an offer far below their price (an insult) or above it is rejected; the fixed schedule is used for that round
    inq, seen = _quoted(monkeypatch, lambda f: {"decision": "counter", "target_unit_price": _price(f) * 0.5, "reason": "x", "message": "Rs 1 please"})
    for th in inq["threads"].values():
        for m in th["messages"]:
            if m["from"] == "buyer" and m.get("kind") == "counter_offer":
                assert m["data"]["target_unit_price"] >= 0.8 * th["opening_unit_price"]
                assert m["data"].get("by") != "qwen"


def test_brain_negotiate_drops_a_message_with_numbers_not_in_the_facts(monkeypatch):
    monkeypatch.setattr(brain, "available", lambda: True)
    monkeypatch.setattr(brain, "_json", lambda *a, **k: {"decision": "counter", "target_unit_price": 3550,
                                                         "message": "Another supplier gave us 3,100. Can you do 3,550?"})
    mv = REAL_NEGOTIATE({"their current price per unit": "₹3,700"}, [{"role": "vendor", "text": "Our price is 3,700."}], "Org")
    assert mv["decision"] == "counter" and mv["target_unit_price"] == 3550 and mv["message"] is None
    monkeypatch.setattr(brain, "_json", lambda *a, **k: {"decision": "counter", "target_unit_price": 3550,
                                                         "message": "You came down to 3,700, thank you. Could you do 3,550 per unit?"})
    assert REAL_NEGOTIATE({"their current price per unit": "₹3,700"}, [{"role": "vendor", "text": "Our price is 3,700."}], "Org")["message"]


@pytest.mark.parametrize("text,kind,price", [("sorry i cant go below 993", "final", 993), ("no sir, 993 is the lowest", "final", 993),
                                             ("ok 985 last, not below that", "final", 985), ("ok done, agreed", "accept", 950),
                                             ("we can do 975", "revised", 975), ("when do you need it?", "other", None)])
def test_a_vendors_own_words_are_read_as_a_negotiation_move(text, kind, price):
    mv = brain.read_vendor_reply(text, 993, 950, "truckload")  # model off in tests: the rules alone
    assert mv["kind"] == kind and mv["price"] == price


def test_a_person_answering_for_a_vendor_in_plain_words_keeps_the_negotiation_going(monkeypatch):
    say("i want to order 1000 switch board of 15V and 3A")
    say("deliver to Pune Hinjewadi in 6 weeks")
    inq = last_inquiry()
    vid = inq["gates"][inq["gate"]]["data"]["vendor_ids"][0]
    engine.set_portal_mode(vid, True, PM)
    say("yes")
    th = inq["threads"][vid]
    engine.portal_reply(vid, inq["id"], "quotation", "", {"unit_price": 993, "freight": 988}, PM)
    assert th["buyer_rounds"] == 1 and th["awaiting"]["type"] == "counter_offer"
    engine.portal_reply(vid, inq["id"], "message", "sorry i cant go below 993", {}, PM)
    assert th["quotes"][-1]["unit_price"] == 993 and th["quotes"][-1]["final"]  # read as their final price, not left hanging
    assert th["messages"][-1]["from"] in ("buyer", "vendor") and th["status"] in ("final", "negotiating")


def test_our_offer_never_drops_below_our_own_last_offer():
    say("i want to order 1000 switch board of 15V and 3A")
    say("deliver to Pune Hinjewadi in 6 weeks")
    say("yes")
    ff(1.5)
    inq = last_inquiry()
    th = next(t_ for t_ in inq["threads"].values() if t_["quotes"])
    q = dict(th["quotes"][-1], unit_price=596.0)
    th["quotes"].append(q)
    th["last_target"], th["buyer_rounds"] = 590.0, 2
    th["messages"].append({"from": "vendor", "kind": "final_offer", "text": "we'll split the difference. 596 final", "at": th["messages"][-1]["at"]})
    n = len(th["messages"])
    engine._negotiate(inq, th, engine.now())  # the fixed schedule (model off)
    offers = [m["data"]["target_unit_price"] for m in th["messages"][n:] if (m.get("data") or {}).get("target_unit_price")]
    assert all(o >= 590 for o in offers) and th["status"] == "final", (offers, th["status"])  # within 2% of a final: accept theirs


# ── projects: add, change status, and the checks at order approval ──────────

@pytest.fixture
def proj(tmp_path, monkeypatch):
    from procureai.market import projects
    monkeypatch.setattr(projects, "OVERLAY", tmp_path / "projects_overlay.json")
    projects._load.cache_clear()
    yield projects
    projects._load.cache_clear()


def _api():
    from fastapi.testclient import TestClient
    from procureai.backend.main import app
    return TestClient(app)


def test_project_create_validates_and_never_touches_the_data_file(proj):
    before = proj.FILE.read_text()
    with pytest.raises(proj.ProjectError):
        proj.create({"name": "X", "city": "Atlantis", "address": "a", "pincode": "411057", "site_manager": "m"}, by="t")
    with pytest.raises(proj.ProjectError):
        proj.create({"name": "X", "city": "Pune", "address": "a", "pincode": "12", "site_manager": "m"}, by="t")
    p = proj.create({"name": "Baner Tower", "city": "Pune", "address": "Plot 4, Baner", "pincode": "411045", "site_manager": "Ravi 98xxxx",
                     "budget_inr": "5,00,000", "packages": "Civil, MEP"}, by="Arjun (procurement_manager)")
    assert p["id"].startswith("PRJ-PUN-") and p["status"] == "Planned" and p["location_approx"] and p["packages"] == ["Civil", "MEP"]
    assert p["budget_inr"] == 500000
    assert proj.get(p["id"])["name"] == "Baner Tower"
    with pytest.raises(proj.ProjectError):  # duplicate name
        proj.create({"name": "baner tower", "city": "Pune", "address": "a", "pincode": "411045", "site_manager": "m"}, by="t")
    assert proj.FILE.read_text() == before
    assert proj.history(p["id"])[0]["change"] == "created"


def test_completed_status_sets_progress_and_blocks_new_orders(proj):
    pid = "PRJ-PUN-01"
    p = proj.update(pid, {"status": "Completed"}, by="t")
    assert p["status"] == "Completed" and p["progress_pct"] == 100
    assert pid not in [x["id"] for x in proj.active()]
    msgs = say("need 200 office chairs for Hinjewadi DC by next month")
    txt = "\n".join(m["text"] for m in msgs[-2:])
    assert "Completed" in txt and "can't go there" in txt
    assert last_inquiry()["draft"].get("site") != pid


def test_api_project_roles_and_completed_guard(proj):
    c = _api()
    eng = {"actor": ENG, "fields": {"status": "On hold"}}
    assert c.patch("/projects/PRJ-PUN-01", json=eng).status_code == 403
    say("i want to order 1000 switch board of 15V and 3A")
    say("deliver to Pune Hinjewadi in 6 weeks")  # an open request for the site
    r = c.patch("/projects/PRJ-PUN-01", json={"actor": PM, "fields": {"status": "Completed"}})
    assert r.status_code == 409 and "open request" in r.json()["detail"]["message"]
    r = c.patch("/projects/PRJ-PUN-01", json={"actor": PM, "fields": {"status": "Completed"}, "force": True})
    assert r.status_code == 200 and r.json()["status"] == "Completed"
    assert c.get("/projects/PRJ-PUN-01/history").json()[-1]["by"].startswith("Arjun")
    r = c.post("/projects", json={"actor": PM, "fields": {"name": "Y", "city": "Pune", "address": "a", "pincode": "411045", "site_manager": "m",
                                                          "start": "2027-05-01", "end": "2027-01-01"}})
    assert r.status_code == 422


def _to_order_gate():
    say("i want to order 1000 switch board of 15V and 3A")
    say("deliver to Pune Hinjewadi in 6 weeks")
    say("yes")
    ff(8)
    inq = last_inquiry()
    assert inq["gates"][inq["gate"]]["type"] == "place_order"
    return inq


def test_plan_shows_site_budget_impact(proj):
    inq = _to_order_gate()
    plan_msg = next(m for m in reversed(engine.chat_view(PM["email"])["messages"]) if (m.get("card") or {}).get("type") == "plan")
    assert "Budget, Hinjewadi DC" in plan_msg["text"]


def test_no_po_for_a_site_closed_after_the_plan(proj):
    inq = _to_order_gate()
    proj.update("PRJ-PUN-01", {"status": "On hold"}, by="t")
    msgs = say("yes")
    assert not inq["order_ids"] and "On hold" in msgs[-1]["text"]
    proj.update("PRJ-PUN-01", {"status": "Running"}, by="t")
    say("yes")
    assert inq["order_ids"]


def test_expired_quote_is_reconfirmed_before_the_po(proj):
    inq = _to_order_gate()
    ff(20)  # approval sat for weeks: offers are past their 15-day validity
    msgs = say("yes")
    assert not inq["order_ids"] and "validity" in msgs[-1]["text"]
    assert any(m["kind"] == "capacity_query" and "validity" in m["text"] for th in inq["threads"].values() for m in th["messages"])
    ff(3)  # vendors reconfirm in writing, a fresh plan comes back
    assert inq["gates"][inq["gate"]]["type"] == "place_order" and inq["gates"][inq["gate"]]["status"] == "pending"
    say("yes")
    assert inq["order_ids"]


def test_blocked_site_options_are_not_called_local_when_they_are_elsewhere(proj):
    msgs = say("need 40 office chairs for the Noida office by next month")  # Noida office is Completed in the data
    txt = msgs[-1]["text"]
    assert "Completed" in txt and "in Noida**" not in txt and "running or planned" in txt


def test_vendor_ratings_are_realistic_and_track_buyers_stars():
    """Analysed review ratings stay close to what buyers gave; the database's ratings sit where real B2B ratings do."""
    import statistics
    rs, diffs = [], []
    for v in db.vendors_private():
        tr = engine.vendor_trust(v["id"])
        rs.append(tr["vendor_rating"])
        ra = tr["review_analysis"]
        if ra["stated_avg"] and ra["rating"]:
            diffs.append(ra["rating"] - ra["stated_avg"])
        if v.get("blacklisted"):
            assert tr["vendor_rating"] == 1.0
    assert abs(statistics.mean(diffs)) < 0.2
    assert 3.5 <= statistics.median(rs) <= 4.2 and max(rs) < 5.0


def test_thin_evidence_cannot_make_a_perfect_rating():
    from datetime import date
    from procureai.market.trust import trust_report
    v = {"id": "X", "name": "Shop", "type": "dealer", "reviews": [], "history": [], "flags": [], "certifications": [], "products": [],
         "established": 1990, "gst_verified": None, "online": {"supplier_check": None},
         "signals": {"https": True, "phone_consistent": True, "email_on_own_domain": True, "physical_address": True}}
    assert trust_report(v, date(2026, 12, 1))["vendor_rating"] <= 4.4


# ── reviews for map-found businesses: looked up by name + location, only exact matches kept ──

def _osm_vendor(**k):
    base = {"id": "ONL-TEST01", "name": "Sharma Electricals", "city": "Pune", "lat": 18.5913, "lon": 73.7389, "categories": ["led_panel"],
            "contact": {"phone": "+91 98220 11111", "address": "Hinjewadi, Pune"}, "online": {"found_via": "OpenStreetMap", "location_approx": False}}
    return base | k


def test_same_name_needs_the_distinctive_words():
    assert online.same_name("Sharma Electricals", "Sharma Electricals - Justdial")
    assert online.same_name("Sharma Electricals Pvt Ltd", "SHARMA ELECTRICALS, Hinjewadi")
    assert not online.same_name("Sharma Electricals", "Sharma Furniture House")
    assert not online.same_name("Wood Arcade", "Arcade Mall Pune")


def test_lookup_keeps_only_the_same_place(monkeypatch):
    from procureai.market import search_keys
    monkeypatch.setattr(search_keys, "get", lambda k: "x" if k == "google_places" else None)
    places = [
        {"name": "Sharma Electricals", "lat": 18.70, "lon": 73.90, "rating": {"value": 2.1, "count": 9}, "reviews": [], "source_url": "far"},   # ~20 km: another one
        {"name": "Sharma Furniture", "lat": 18.5913, "lon": 73.7389, "rating": {"value": 4.9, "count": 300}, "reviews": [], "source_url": "x"},
        {"name": "Sharma Electricals", "lat": 18.5920, "lon": 73.7395, "rating": {"value": 4.3, "count": 87}, "phone": "+91 98220 11111",
         "reviews": [{"text": "Good stock of LED panels, quick billing.", "rating": 5, "by": "A", "date": "2026-10-01"}], "source_url": "https://maps.google.com/?cid=1"},
    ]
    monkeypatch.setattr(online, "places_search", lambda *a, **k: places)
    res = online.lookup_reviews(_osm_vendor())
    assert len(res["found"]) == 1 and res["found"][0]["ratings"][0]["value"] == 4.3 and res["found"][0]["url"].endswith("cid=1")
    assert any("km away" in s for s in res["skipped"]) and any("different name" in s for s in res["skipped"])


def test_found_reviews_count_in_the_rating_and_a_removed_match_stays_removed(monkeypatch):
    from procureai.market import evidence
    from datetime import date
    from procureai.market.trust import trust_report
    v = _osm_vendor(type="dealer", reviews=[], history=[], flags=[], certifications=[], products=[], established=None, gst_verified=None)
    before = trust_report(evidence.apply(dict(v)), date(2026, 12, 1))
    g = {"source": "Google Maps", "url": "https://maps.google.com/?cid=1", "ratings": [{"source": "Google", "value": 4.4, "best": 5, "count": 120}],
         "reviews": [{"text": "Genuine products and fair rates, delivered to site on time.", "rating": 5, "by": "B", "date": "2026-11-02"}]}
    e = evidence.add_found(v["id"], g, "KayaAI (online lookup)")
    after = trust_report(evidence.apply(dict(v)), date(2026, 12, 1))
    assert after["vendor_rating"] > before["vendor_rating"] and "public ratings" in after["rating_basis"]
    rv = evidence.apply(dict(v))["reviews"][0]
    assert rv["found_online"] and not rv["pasted"]
    evidence.remove(v["id"], e["id"])  # a person says: that's not this business
    assert evidence.add_found(v["id"], g, "KayaAI (online lookup)") is None


def test_lookup_refuses_made_up_database_vendors():
    r = _api().post("/market/vendors/VND-001/find-reviews", json={"actor": PM})
    assert r.status_code == 422 and "simulated" in r.json()["detail"]


def test_picking_a_type_is_not_a_quantity_and_a_correction_fixes_the_same_request(monkeypatch):
    monkeypatch.setattr(brain, "available", lambda: True)
    monkeypatch.setattr(brain, "interpret", lambda text, o, *h: {"intent": "new_requirement", "item": "bulbs", "item_quote": "bulbs"})
    monkeypatch.setattr(brain, "identify_item", lambda text, w, c, specific=False: {**BULB, "name": "bulb", "is_generic": not specific})
    monkeypatch.setattr(brain, "item_options", lambda w: [
        {"name": "LED bulb", "spec": "9 W, B22 base, 6500 K", "use": "offices"}, {"name": "CFL bulb", "spec": "15 W, B22", "use": "old fittings"}])
    say("i want to order bulbs")
    inq = last_inquiry()
    say("1st")
    assert inq["draft"]["product_type"] and not inq["draft"].get("quantity"), "the option number is not a quantity"
    # the model may call the correction a new purchase; it fixes the request being set up instead
    monkeypatch.setattr(brain, "understand", lambda *a, **k: {"intent": "new_requirement", "item": "bulb", "confidence": 0.9})
    n = len(engine.state()["inquiries"])
    say("not 1 unit, i want 20 boxes of bulbs")
    assert len(engine.state()["inquiries"]) == n and inq["draft"]["quantity"] == 20


@pytest.mark.parametrize("text,qty", [("not 1 unit, i want 20 trucks of brick", 20), ("instead of 50 make it 500 bags", 500),
                                      ("no 100 units, 300 units", 300), ("i need 500 bags of cement", 500)])
def test_the_corrected_number_is_not_the_quantity(text, qty):
    assert parse.find_quantity(text, None) == qty


def test_ordinal_choice_is_not_a_bare_quantity():
    assert parse.bare_quantity("1st") is None and parse.bare_quantity("the 2nd one") is None and parse.bare_quantity("200") == 200


def test_a_delivery_is_recorded_once_even_if_two_delivered_messages_cross():
    say("i want to order 1000 switch board of 15V and 3A")
    say("deliver to Pune Hinjewadi in 6 weeks")
    say("yes")
    ff(8)
    say("yes")
    inq = last_inquiry()
    o = engine.state()["orders"][inq["order_ids"][0]]
    ff(60)
    assert o["status"] == "delivered"
    first = o["delivered_at"]
    engine._on_delivery_status(o, inq, {"stage": "delivered", "eta": first, "delivered_at": first}, "Delivered today.", engine.now())
    hist = [h for h in engine.state()["history_overlay"][o["vendor_id"]] if h["order_ref"] == o["id"]]
    assert len(hist) == 1 and o["delivered_at"] == first
    assert sum(1 for m in engine._chat(PM["email"]) if f"**{o['id']}** delivered" in (m["text"] or "")) == 1


def test_timeliness_names_both_the_committed_and_the_needed_date():
    o = {"placed_at": "2028-12-01T10:00:00+00:00", "promised": "2028-12-31T10:00:00+00:00", "delivered_at": "2029-01-03T10:00:00+00:00",
         "required_by": "2029-01-24T10:00:00+00:00"}
    t = engine._timeliness(o)
    assert "late by 3 days against the date they committed to" in t and "21 days before our needed-by date" in t and "not held up" in t
    o["delivered_at"] = "2028-12-30T10:00:00+00:00"
    assert engine._timeliness(o).startswith("on time: 1 days before") or engine._timeliness(o).startswith("on time")


def test_recall_answer_may_not_deny_a_missed_commitment(monkeypatch):
    monkeypatch.setattr(brain, "available", lambda: True)
    said = iter(["No, the vendor was not late.", "Yes, they were late by 3 days against their committed date, but the site was not held up."])
    monkeypatch.setattr(brain, "_chat", lambda *a, **k: next(said))
    rec = "PO-1: delivered on 03 Jan 2029, late by 3 days against the date they committed to (31 Dec 2028), but 21 days before our needed-by date"
    assert brain.recall_answer("was the vendor late?", rec, "Arjun", "Org").startswith("Yes, they were late by 3 days")


def test_a_correction_goes_to_the_request_just_discussed_not_an_old_one_with_that_number():
    say("i want to order 800 switch board of 15V and 3A")  # an old draft of 800, left open
    old = last_inquiry()
    say("I want to order 80 LED panel lights for the Hinjewadi data centre in 5 weeks")
    new = last_inquiry()
    assert new["id"] != old["id"] and new["draft"]["quantity"] == 80
    say("sorry, not 80, I need 800")
    assert new["draft"]["quantity"] == 800 and old["draft"]["quantity"] == 800 and len(engine.state()["inquiries"]) == 2


def _bulb_question(monkeypatch):
    monkeypatch.setattr(brain, "available", lambda: True)
    monkeypatch.setattr(brain, "interpret", lambda text, o, *h: {"intent": "new_requirement", "item": "bulbs", "item_quote": "bulbs"})
    monkeypatch.setattr(brain, "identify_item", lambda text, w, c, specific=False: {**BULB, "name": "bulb", "is_generic": not specific})
    monkeypatch.setattr(brain, "item_options", lambda w: [
        {"name": "LED bulb", "spec": "9 W, B22 base, 6500 K", "use": "offices"},
        {"name": "Fluorescent tube", "spec": "36 W, T8", "use": "warehouses"}])
    say("i want to order bulbs")
    return last_inquiry()


def test_quantity_date_and_site_while_we_ask_the_type_are_kept_and_no_type_is_assumed(monkeypatch):
    inq = _bulb_question(monkeypatch)
    picked = []
    monkeypatch.setattr(brain, "pick_option", lambda *a: picked.append(a) or {"choice": 1, "description": ""})
    say("750 bulbs by the next 2 weeks for the Hinjewadi site")
    assert not inq["draft"].get("unit") or inq["draft"]["unit"] != "truckloads"
    d = inq["draft"]
    assert not picked, "a reply with only quantity / date / site must not be sent to the model to pick a type"
    assert not d.get("product_type") and d.get("clarify"), "the type was assumed"
    assert d["quantity"] == 750 and d.get("deadline") and d.get("site")
    say("1")
    assert d["product_type"] and d["quantity"] == 750 and not d.get("clarify")


def test_asking_for_the_same_item_again_does_not_open_a_second_draft(monkeypatch):
    inq = _bulb_question(monkeypatch)
    n = len(engine.state()["inquiries"])
    say("i want to order bulbs")
    assert len(engine.state()["inquiries"]) == n and last_inquiry()["id"] == inq["id"]


def test_a_type_reply_is_an_answer_even_if_the_model_calls_it_a_new_item(monkeypatch):
    inq = _bulb_question(monkeypatch)
    monkeypatch.setattr(brain, "understand", lambda *a, **k: {"intent": "new_requirement", "item": "LED tube light", "confidence": 0.9})
    monkeypatch.setattr(brain, "pick_option", lambda *a: {"choice": 0, "description": "LED tube light"})
    n = len(engine.state()["inquiries"])
    say("LED tube light")
    assert len(engine.state()["inquiries"]) == n, "answering the type question opened a new request"
    assert inq["draft"].get("product_type") and not inq["draft"].get("clarify")


def test_a_filler_word_does_not_pick_an_option():
    opts = [{"name": "LED strip light for outdoor use"}, {"name": "LED strip light, indoor"}]
    assert engine._option_named("300 for the Chakan warehouse in 3 weeks", opts) is None
    assert engine._option_named("the outdoor one", opts) is opts[0]


def test_the_unit_given_while_we_ask_the_type_is_kept(monkeypatch):
    inq = _bulb_question(monkeypatch)
    say("20 boxes in 3 weeks")
    assert inq["draft"]["quantity"] == 20 and inq["draft"].get("unit") == "boxes" and inq["draft"].get("clarify")


def test_incomplete_inquiries_can_be_deleted_but_sent_ones_stay():
    say("i want to order 1000 switch board of 15V and 3A")
    draft = last_inquiry()
    assert engine.view_inquiry(draft, full=False)["deletable"]
    say("deliver to Pune Hinjewadi in 6 weeks")
    say("yes")
    sent = last_inquiry()
    assert sent["status"] == "rfq_sent" and not engine.deletable(sent)
    other = {"name": "Someone Else", "role": "site_engineer", "email": "other@test"}
    say("i want to order 200 LED tube light 20W")
    mine = last_inquiry()
    assert mine["id"] != sent["id"] and engine.deletable(mine)
    assert engine.delete_inquiries(other, [mine["id"]])["skipped"][0]["reason"] == "not yours"
    r = engine.delete_inquiries(PM, [mine["id"], sent["id"]])
    assert r["deleted"] == [mine["id"]] and r["skipped"][0]["id"] == sent["id"]
    assert mine["id"] not in engine.state()["inquiries"] and sent["id"] in engine.state()["inquiries"]
    assert not [e for e in engine.state()["events"] if e.get("inquiry_id") == mine["id"]]


def test_a_reply_answers_our_newest_question_not_an_old_pending_complaint_draft():
    inq_a, a = _delivered_order()
    msgs = say(f"{a['id']}: 30 are damaged, ask for repayment")
    old_gate = msgs[-1]["gate_id"]
    assert msgs[-1]["card"]["data"]["claim"]["order_id"] == a["id"]  # drafted, never approved: it stays pending
    inq_b, b = _delivered_order()
    assert b["id"] != a["id"]
    msgs = say(f"5 units of {b['id']} were defective")
    assert "What would you like me to do?" in msgs[-1]["text"]
    msgs = say("Just raise a complaint for now, we will act according to what he says")
    claim = msgs[-1]["card"]["data"]["claim"]
    assert (claim["order_id"], claim["qty"], claim["remedy"]) == (b["id"], 5, "complaint_only")
    g = inq_a["gates"][old_gate]
    assert g["status"] == "pending" and g["data"]["claim"]["remedy"] == "refund", "the old draft is untouched"


def test_complaint_only_template_asks_for_an_explanation_and_claims_no_photos():
    from procureai.market import voice
    me = voice.Persona("Arjun Rao", "Arjun", "Demo Infra", "Procurement", "formal", False)
    them = voice.Persona("Sales Team", "Sales", "Radhe Furniture", "Sales", "formal", False, "vendor")
    txt = voice.buyer_complaint(me, them, voice.rng_for("PO-1", "c"), {"po_id": "PO-1", "qty": 99, "item": "Office chair", "delivered": "2027-01-17T10:00:00+00:00",
                                                                     "affected": 12, "issue": "late", "remedy": None, "amount": 51840, "photos": 0})
    assert "explain" in txt and "refund" not in txt and "replace" not in txt and "photo" not in txt.lower() and "inspection" not in txt


def test_asking_for_a_refund_instead_with_a_photo_of_the_defect_changes_the_existing_complaint(monkeypatch, tmp_path):
    inq, o = _delivered_order()
    say(f"{o['id']}: 5 are defective, ask for a replacement")
    say("yes")
    claim = o["claims"][0]
    claim.update(status="accepted", agreed_qty=5, days=10, answered_at=engine._iso(engine.now()))  # they agreed to replace in 10 days
    ids = _photos(monkeypatch, tmp_path)
    engine.handle_message(PM, "we dont have 10 days for replacement could you ask for a refund, also send him this image as a prove of the defect", attachments=ids)
    reply = engine.chat_view(PM["email"])["messages"][-1]["text"]
    assert "How many units" not in reply and len(o["claims"]) == 1, "the same complaint, not a new one"
    assert claim["remedy"] == "refund" and claim["status"] == "raised"
    sent = next(m for m in reversed(inq["threads"][o["vendor_id"]]["messages"]) if m["from"] == "buyer")
    assert [a["id"] for a in sent["attachments"]] == ids and "refund" in sent["text"] and "10 days" in sent["text"]
    assert "could you ask" not in sent["text"] and "As requested" not in sent["text"], "our chat instructions are not pasted to the vendor"


def test_a_chat_reply_never_claims_a_message_was_sent():
    for out in ("Sent a message to Narmix Trading Corp insisting on a refund. They will be informed of the urgency.",
                "I've told them you need a refund.", "Here's a message to send: ..."):
        assert brain.ACTED.search(out), out
    assert not brain.ACTED.search("Narmix offered a replacement within 6 days; I'd insist on the refund.")


def test_nice_after_news_is_not_answered_like_a_greeting():
    assert brain.fallback_reply("nice", "Arjun Rao") in ("Glad that worked out.", "Good to hear. Anything else I can help with?")
    assert brain.fallback_reply("thanks", "Arjun Rao").startswith(("You're welcome", "Happy to help"))
    assert brain.fallback_reply("hi", "Arjun Rao").startswith(("Hi", "Hello", "Hey"))
