"""REST API for the KayaAI assistant, vendor database, vendor agents, orders and the simulated clock."""

from __future__ import annotations

import asyncio
from typing import Any, Literal, Optional

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from procureai.assistant import engine, uploads
from procureai.market import db, evidence, online, projects
from procureai.market.trust import trust_report

router = APIRouter(tags=["kaya"])


class Actor(BaseModel):
    name: str
    role: str
    email: str


class MessageIn(BaseModel):
    text: str = Field(default="", max_length=4000)
    actor: Actor
    site: Optional[str] = None  # "Order for this site" on a project page
    attachments: list[str] = Field(default_factory=list, max_length=10)  # ids from POST /uploads


class DecisionIn(BaseModel):
    decision: Literal["approve", "reject"]
    actor: Actor
    data: dict[str, Any] = Field(default_factory=dict)


class ClockIn(BaseModel):
    actor: Actor
    advance_days: Optional[float] = Field(default=None, ge=0, le=120)
    one_day_real_seconds: Optional[float] = Field(default=None, gt=0)
    paused: Optional[bool] = None


class AiSwitchIn(BaseModel):
    actor: Actor
    enabled: bool


class SearchKeyIn(BaseModel):
    actor: Actor
    provider: Literal["google_places", "brave", "tavily"]
    key: Optional[str] = Field(default=None, max_length=300)


class PortalMode(BaseModel):
    actor: Actor
    human: bool


class PortalReply(BaseModel):
    actor: Actor
    inquiry_id: str
    action: Literal["quotation", "revised_quotation", "final_offer", "accept", "regret", "capacity_reply", "order_ack", "delivery_status", "message"]
    text: str = Field(default="", max_length=3000)
    fields: dict[str, Any] = Field(default_factory=dict)


class BuyerMessage(BaseModel):
    actor: Actor
    text: str = Field(default="", max_length=3000)
    attachments: list[str] = Field(default_factory=list, max_length=10)


class EvidenceIn(BaseModel):
    actor: Actor
    text: str = Field(min_length=3, max_length=12000)
    source: Optional[str] = Field(default=None, max_length=40)
    url: Optional[str] = Field(default=None, max_length=500)


class VendorMessage(BaseModel):
    type: Literal["catalogue_query"] = "catalogue_query"
    product_type: Optional[str] = None


def _guard(fn):
    try:
        return fn()
    except engine.GateError as e:
        raise HTTPException(e.status, e.message)


# ── assistant ──────────────────────────────────────────────────────────────
@router.get("/assistant/thread")
def thread(user: str, all: bool = False) -> dict[str, Any]:
    engine.tick()
    return engine.chat_view(user, everything=all)


@router.post("/assistant/clear")
def clear(user: str) -> dict[str, Any]:
    """Clears the chat window only; every message stays stored."""
    return {"ok": True, "hidden": engine.clear_chat(user)}


@router.post("/assistant/restore")
def restore(user: str) -> dict[str, Any]:
    engine.restore_chat(user)
    return {"ok": True}


@router.post("/assistant/message")
def message(body: MessageIn) -> dict[str, Any]:
    _guard(lambda: engine.handle_message(body.actor.model_dump(), body.text.strip(), site=body.site, attachments=body.attachments))
    return engine.chat_view(body.actor.email)


@router.post("/uploads")
async def upload(user: str = Form(...), files: list[UploadFile] = File(...)) -> list[dict[str, Any]]:
    """Photos for a message (evidence for a vendor, etc.). Stored on this machine only."""
    if len(files) > uploads.MAX_PER_MESSAGE:
        raise HTTPException(422, f"At most {uploads.MAX_PER_MESSAGE} photos at a time.")
    out = []
    for f in files:
        data = await f.read(uploads.MAX_BYTES + 1)
        try:
            out.append(uploads.save(data, f.filename or "photo", user))
        except uploads.UploadError as e:
            raise HTTPException(422, str(e))
    return out


@router.get("/files/{fid}")
def file(fid: str) -> FileResponse:
    p, m = uploads.path(fid), uploads.get(fid)
    if not p or not m:
        raise HTTPException(404, "No such file")
    return FileResponse(p, media_type=m["type"], headers={"Content-Disposition": "inline", "X-Content-Type-Options": "nosniff",
                                                          "Cache-Control": "private, max-age=86400"})


@router.post("/assistant/gates/{gate_id}")
def gate(gate_id: str, body: DecisionIn) -> dict[str, Any]:
    _guard(lambda: engine.decide(body.actor.model_dump(), gate_id, body.decision, body.data))
    return engine.chat_view(body.actor.email)


@router.get("/assistant/ai")
def ai_status() -> dict[str, Any]:
    from procureai.assistant import brain
    from procureai.market import learned

    return {**brain.status(), "learned_items": [{"key": k, **{f: t[f] for f in ("label", "unit", "hsn", "gst_pct", "reference_price", "domain", "source")}}
                                                for k, t in learned.load().items()]}


@router.post("/assistant/ai")
def ai_switch(body: AiSwitchIn) -> dict[str, Any]:
    """Turn the local model on or off without a restart; everything keeps working on the rule-based engine."""
    from procureai.assistant import brain

    if body.actor.role not in ("admin", "procurement_manager"):
        raise HTTPException(403, "Only administrators or procurement managers can switch the AI model.")
    brain.set_enabled(body.enabled)
    return ai_status()


# ── online search providers (keys are write-only: the API reports only whether one is set) ──
@router.get("/assistant/search-keys")
def search_keys_status() -> dict[str, Any]:
    from procureai.market import online, search_keys

    return {"providers": search_keys.status(), "sources": online.sources(), "online_enabled": online.ENABLED}


def _keys_guard(actor: Actor) -> None:
    if actor.role not in ("admin", "procurement_manager"):
        raise HTTPException(403, "Only an administrator or procurement manager can change search API keys.")


@router.put("/assistant/search-keys")
def set_search_key(body: SearchKeyIn) -> dict[str, Any]:
    from procureai.market import search_keys

    _keys_guard(body.actor)
    search_keys.set_key(body.provider, (body.key or "").strip() or None)
    return search_keys_status()


@router.post("/assistant/search-keys/test")
def test_search_key(body: SearchKeyIn) -> dict[str, Any]:
    """Run one small public query ("electrical shop Mumbai") with the stored key. No procurement data is sent."""
    from procureai.market import online, search_keys

    _keys_guard(body.actor)
    if not search_keys.get(body.provider):
        return {"ok": False, "message": "No key set."}
    try:
        if body.provider == "google_places":
            n = len(online.places_search("electrical shop Mumbai", 19.076, 72.8777, limit=3))
        else:
            n = len(online.web_search("electrical wholesale supplier Mumbai", provider=body.provider, raise_errors=True))
        return {"ok": n > 0, "message": f"Works: {n} result(s) for a test query." if n else "The key was accepted but returned no results."}
    except Exception as e:
        msg = str(e)
        for k in filter(None, [search_keys.get(body.provider)]):
            msg = msg.replace(k, "…")
        return {"ok": False, "message": msg[:200]}


@router.post("/assistant/read")
def read(user: str) -> dict[str, Any]:
    engine.mark_read(user)
    return {"ok": True}


# ── inquiries & orders ─────────────────────────────────────────────────────
@router.get("/inquiries")
def inquiries(user: Optional[str] = None) -> list[dict[str, Any]]:
    engine.tick()
    rows = [engine.view_inquiry(i, full=False) for i in engine.state()["inquiries"].values() if not user or i["user"] == user]
    return sorted(rows, key=lambda r: r["created_at"], reverse=True)


class DeleteInquiriesIn(BaseModel):
    actor: Actor
    ids: list[str]


@router.post("/inquiries/delete")
def delete_inquiries(body: DeleteInquiriesIn) -> dict[str, Any]:
    """Delete incomplete requests that never reached a vendor; anything already sent is skipped with the reason."""
    return engine.delete_inquiries(body.actor.model_dump(), body.ids)


@router.get("/inquiries/{iid}")
def inquiry(iid: str) -> dict[str, Any]:
    engine.tick()
    inq = engine.state()["inquiries"].get(iid)
    if not inq:
        raise HTTPException(404, "Unknown inquiry")
    return engine.view_inquiry(inq)


@router.get("/inquiries/{iid}/threads/{vid}")
def vendor_thread(iid: str, vid: str) -> dict[str, Any]:
    engine.tick()
    inq = engine.state()["inquiries"].get(iid)
    if not inq or vid not in inq["threads"]:
        raise HTTPException(404, "No conversation with that vendor on this inquiry")
    return engine.thread_view(inq, vid)


@router.get("/orders")
def orders() -> list[dict[str, Any]]:
    engine.tick()
    return sorted((engine.view_order(o) for o in engine.state()["orders"].values()), key=lambda o: o["placed_at"], reverse=True)


@router.get("/orders/{oid}")
def order(oid: str) -> dict[str, Any]:
    engine.tick()
    o = engine.state()["orders"].get(oid)
    if not o:
        raise HTTPException(404, "Unknown order")
    return engine.view_order(o)


@router.get("/activity")
def activity(limit: int = Query(100, le=500)) -> list[dict[str, Any]]:
    engine.tick()
    return engine.activity(limit)


@router.get("/chats")
def chats() -> list[dict[str, Any]]:
    """Every conversation between our agent and a vendor or customer, latest first."""
    engine.tick()
    with engine.LOCK:
        return engine.all_chats()


@router.get("/chats/detail")
def chat_detail(key: str) -> dict[str, Any]:
    engine.tick()
    with engine.LOCK:
        c = engine.chat_detail(key)
    if not c:
        raise HTTPException(404, "No such conversation")
    return c


# ── vendor database (public view only) ─────────────────────────────────────
@router.get("/market/meta")
def meta() -> dict[str, Any]:
    return {"cities": db.cities(), "product_types": db.product_types(), "freight_model": db.freight_model(),
            "vendor_count": len(db.vendors_private()), "organisation": engine.ORG}


@router.get("/market/vendors")
def vendors(q: Optional[str] = None, city: Optional[str] = None, product_type: Optional[str] = None, kind: Optional[str] = None) -> list[dict[str, Any]]:
    today = engine.now().date()
    out = []
    for v in db.vendors_private():
        if city and v["city"] != city or kind and v["type"] != kind or product_type and product_type not in v["categories"]:
            continue
        if q and q.lower() not in (v["name"] + " " + v["city"]).lower():
            continue
        pub = engine.vendor_public(v["id"])
        tr = trust_report(pub, today)
        out.append({k: pub[k] for k in ("id", "name", "type", "city", "state", "established", "categories", "gst_verified", "certifications", "blacklisted")}
                   | {"products": len(pub["products"]), 
                      "trust": {k: tr[k] for k in engine.TRUST_KEYS},
                      "online": bool(v.get("online"))})
    return sorted(out, key=lambda r: -r["trust"]["score"])


@router.get("/market/vendors/{vid}")
def vendor(vid: str, to_city: Optional[str] = None) -> dict[str, Any]:
    v = db.vendor_private(vid)
    if not v:
        raise HTTPException(404, "Unknown vendor")
    card = engine.trust_card(vid)
    pub = engine.vendor_public(vid)
    card["products"] = pub["products"]
    card["vendor"]["contact"] = pub["contact"]
    card["vendor"]["gstin_stated"] = pub.get("gstin_stated")
    card["reviews"] = pub["reviews"]
    from procureai.market import project_history
    site = {r["ref"]: pid for pid, rows in project_history.links().items() for r in rows if r["vendor_id"] == vid}
    ours = {o["id"]: (engine.state()["inquiries"].get(o["inquiry_id"]) or {}).get("project_id") for o in engine.state()["orders"].values() if o["vendor_id"] == vid}
    card["history"] = [dict(h, project_id=(pid := site.get(h["order_ref"]) or ours.get(h["order_ref"])),
                            project_name=(projects.get(pid) or {}).get("short") if pid else None) for h in pub["history"]]
    if to_city and to_city in db.cities():
        km = db.road_km(v, db.cities()[to_city])
        card["freight_to"] = {"city": to_city, "km": km, "example_100kg": db.freight(100, km), "example_5t": db.freight(5000, km)}
    orders = [engine.view_order(o) for o in engine.state()["orders"].values() if o["vendor_id"] == vid]
    card["orders"] = orders
    card["conversations"] = engine.vendor_conversations(vid)
    card["evidence"] = [{k: e.get(k) for k in ("id", "added_at", "added_by", "source", "url", "ratings", "reviews", "phones", "address", "found_online")}
                        for e in evidence.for_vendor(vid)]
    card["evidence_check"] = v.get("evidence")
    card["review_lookup"] = online.cache_get("reviews", vid, 7) if v.get("online") else None
    card["lookup_available"] = bool(v.get("online")) and len(online.sources()) > 1
    card["portal_human"] = engine._human(vid)
    return card


@router.post("/market/vendors/{vid}/evidence")
def add_evidence(vid: str, body: EvidenceIn) -> dict[str, Any]:
    """Ratings/reviews a person found on Google, Justdial, IndiaMART... and pasted in. Parsed locally; nothing is sent anywhere."""
    v = db.vendor_private(vid)
    if not v:
        raise HTTPException(404, "Unknown vendor")
    from procureai.assistant import brain

    try:
        e = evidence.add(vid, body.text, body.source, body.actor.name, body.url,
                         chat_json=(lambda m: brain._json(m, max_tokens=900)) if brain.available() else None, name=v["name"])
    except ValueError as err:
        raise HTTPException(422, str(err))
    tr = engine.vendor_trust(vid)
    return {"entry": {k: e[k] for k in ("id", "source", "ratings", "reviews", "phones", "address")},
            "vendor_rating": tr["vendor_rating"], "rating_basis": tr["rating_basis"], "trust_score": tr["score"]}


class LookupIn(BaseModel):
    actor: Actor
    vendor_ids: list[str] = Field(default_factory=list, max_length=200)
    refresh: bool = False


def _lookup_one(vid: str, by: str, refresh: bool = False) -> dict[str, Any]:
    from procureai.assistant import brain
    v = db.vendor_private(vid)
    if refresh:
        online.cache_put("reviews", vid, None)
    res = online.lookup_reviews(v, chat_json=(lambda m: brain._json(m, max_tokens=900)) if brain.available() else None)
    added = [e for g in res["found"] if (e := evidence.add_found(vid, g, by))]
    return res | {"added": [{"source": e["source"], "url": e["url"], "ratings": e["ratings"], "reviews": len(e["reviews"])} for e in added]}


def _lookup_guard(vid: str) -> dict[str, Any]:
    v = db.vendor_private(vid)
    if not v:
        raise HTTPException(404, "Unknown vendor")
    if not v.get("online"):
        raise HTTPException(422, "This vendor is part of the simulated demo market (made-up business), so there is nothing real to look up. "
                                 "Online lookup works for vendors KayaAI found on the map or the web.")
    if len(online.sources()) < 2:
        raise HTTPException(412, "No search provider is set up. Add a Google Places key (best: Google rating and reviews) or a Brave/Tavily "
                                 "key in Settings → AI infrastructure. Until then you can paste ratings you find yourself.")
    return v


@router.post("/market/vendors/{vid}/find-reviews")
def find_reviews(vid: str, body: LookupIn) -> dict[str, Any]:
    """Look this business up by name and location (Google Places, web listings) and keep matching ratings and reviews."""
    _lookup_guard(vid)
    res = _lookup_one(vid, f"KayaAI lookup, asked by {body.actor.name}", body.refresh)
    tr = engine.vendor_trust(vid)
    return res | {"vendor_rating": tr["vendor_rating"], "rating_basis": tr["rating_basis"], "trust_score": tr["score"]}


_BATCH: dict[str, Any] = {"running": False}


@router.post("/market/online/find-reviews")
def find_reviews_all(body: LookupIn) -> dict[str, Any]:
    """Look up every online vendor that has no public rating yet (runs in the background; poll the GET)."""
    import threading
    if _BATCH.get("running"):
        return _BATCH
    if len(online.sources()) < 2:
        raise HTTPException(412, "No search provider is set up. Add a Google Places, Brave or Tavily key in Settings → AI infrastructure.")
    ids = body.vendor_ids or [v["id"] for v in online.load()
                              if not any(e.get("found_online") for e in evidence.for_vendor(v["id"])) or body.refresh]
    _BATCH.clear()
    _BATCH.update(running=True, total=len(ids), done=0, with_reviews=0, errors=[], started_by=body.actor.name)

    def run():
        try:
            for vid in ids:
                try:
                    r = _lookup_one(vid, f"KayaAI lookup, asked by {body.actor.name}", body.refresh)
                    _BATCH["with_reviews"] += bool(r["added"])
                except Exception as e:
                    _BATCH["errors"].append(f"{vid}: {e}")
                _BATCH["done"] += 1
        finally:
            _BATCH["running"] = False
    threading.Thread(target=run, daemon=True).start()
    return dict(_BATCH)


@router.get("/market/online/find-reviews")
def find_reviews_status() -> dict[str, Any]:
    return dict(_BATCH)


@router.delete("/market/vendors/{vid}/evidence/{eid}")
def delete_evidence(vid: str, eid: str) -> dict[str, Any]:
    if not evidence.remove(vid, eid):
        raise HTTPException(404, "Unknown entry")
    return {"ok": True}


# ── projects (our sites) ───────────────────────────────────────────────────

def _project_stats(pid: str) -> dict[str, Any]:
    st = engine.state()
    inqs = [i for i in st["inquiries"].values() if i.get("project_id") == pid or i["draft"].get("site") == pid]
    ids = {i["id"] for i in inqs}
    orders = [o for o in st["orders"].values() if o["inquiry_id"] in ids]
    return {"requests": len(inqs), "open_requests": sum(1 for i in inqs if i["status"] not in ("completed", "cancelled")),
            "orders": len(orders), "deliveries_pending": sum(1 for o in orders if o["status"] != "delivered"),
            "ordered_value": sum(o["total"] for o in orders), "inquiries": inqs, "order_rows": orders}


@router.get("/projects")
def project_list() -> list[dict[str, Any]]:
    out = []
    for p in projects.all_projects():
        stt = _project_stats(p["id"])
        out.append(p | {k: v for k, v in stt.items() if k not in ("inquiries", "order_rows")})
    return out


@router.get("/projects/{pid}")
def project(pid: str) -> dict[str, Any]:
    p = projects.get(pid)
    if not p:
        raise HTTPException(404, "Unknown project")
    stt = _project_stats(pid)
    return p | {k: v for k, v in stt.items() if k not in ("inquiries", "order_rows")} | {
        "inquiries": [engine.view_inquiry(i, full=False) for i in sorted(stt["inquiries"], key=lambda x: x["created_at"], reverse=True)],
        "orders": [engine.view_order(o) for o in sorted(stt["order_rows"], key=lambda x: x["placed_at"], reverse=True)],
        "map_url": f"https://www.openstreetmap.org/?mlat={p['lat']}&mlon={p['lon']}#map=15/{p['lat']}/{p['lon']}"} | _past(pid)


class ProjectIn(BaseModel):
    actor: Actor
    fields: dict[str, Any] = Field(default_factory=dict)
    force: bool = False


PROJECT_EDITORS = ("admin", "procurement_manager", "project_manager")


def _project_call(actor: Actor, fn):
    if actor.role not in PROJECT_EDITORS:
        raise HTTPException(403, "Only an Admin, Procurement Manager or Project Manager can add or change projects.")
    try:
        return fn()
    except projects.ProjectError as e:
        raise HTTPException(e.status, str(e))


@router.post("/projects")
def project_create(body: ProjectIn) -> dict[str, Any]:
    return _project_call(body.actor, lambda: projects.create(body.fields, by=f"{body.actor.name} ({body.actor.role})"))


@router.patch("/projects/{pid}")
def project_update(pid: str, body: ProjectIn) -> dict[str, Any]:
    if not projects.get(pid):
        raise HTTPException(404, "Unknown project")
    if body.actor.role not in PROJECT_EDITORS:
        raise HTTPException(403, "Only an Admin, Procurement Manager or Project Manager can add or change projects.")
    new = body.fields.get("status")
    if new in ("Completed", "On hold") and projects.get(pid)["status"] != new and not body.force:
        stt = _project_stats(pid)
        if stt["open_requests"] or stt["deliveries_pending"]:
            raise HTTPException(409, {"message": f"This site still has {stt['open_requests']} open request(s) and "
                                                 f"{stt['deliveries_pending']} undelivered order(s). Marking it {new} stops new orders "
                                                 "for it; open requests and orders already placed are not cancelled.",
                                      "open_requests": stt["open_requests"], "deliveries_pending": stt["deliveries_pending"]})
    return _project_call(body.actor, lambda: projects.update(pid, body.fields, by=f"{body.actor.name} ({body.actor.role})"))


@router.get("/projects/{pid}/history")
def project_history_log(pid: str) -> list[dict[str, Any]]:
    return projects.history(pid)


def _past(pid: str) -> dict[str, Any]:
    """Orders for this site from before KayaAI (vendor order history), with today's rating of each vendor."""
    from procureai.market import project_history
    rows = project_history.links().get(pid, [])
    summ = project_history.summary(rows)
    for x in summ.get("vendors", []):
        tr = engine.vendor_trust(x["vendor_id"])
        x.update(rating=tr.get("vendor_rating"), trust_score=tr["score"], trust_level=tr["level"], on_time_rate=tr.get("on_time_rate"))
    return {"past_orders": rows, "past_summary": summ}


# ── vendor portal: test the assistant by replying as a vendor ─────────────

@router.get("/portal/vendors")
def portal_vendors() -> list[dict[str, Any]]:
    return engine.portal_vendors()


@router.get("/portal/{vid}")
def portal(vid: str) -> dict[str, Any]:
    return _guard(lambda: engine.portal_view(vid))


@router.post("/portal/{vid}/mode")
def portal_mode(vid: str, body: PortalMode) -> dict[str, Any]:
    return _guard(lambda: engine.set_portal_mode(vid, body.human, body.actor.model_dump()))


@router.post("/inquiries/{iid}/threads/{vid}/messages")
def buyer_message(iid: str, vid: str, body: BuyerMessage) -> dict[str, Any]:
    """The user writes to a vendor in the conversation themselves (e.g. a last price of their own)."""
    return _guard(lambda: engine.buyer_message(body.actor.model_dump(), iid, vid, body.text, body.attachments))


@router.post("/portal/{vid}/reply")
def portal_reply(vid: str, body: PortalReply) -> dict[str, Any]:
    return _guard(lambda: engine.portal_reply(vid, body.inquiry_id, body.action, body.text, body.fields, body.actor.model_dump()))


@router.post("/vendor-agents/{vid}/messages")
def vendor_agent(vid: str, body: VendorMessage) -> dict[str, Any]:
    """Talk to a vendor's agent directly (catalogue questions). Negotiation happens inside inquiries."""
    v = db.vendor_private(vid)
    if not v:
        raise HTTPException(404, "Unknown vendor")
    from procureai.market.vendor_agent import VendorAgent

    reply = VendorAgent(v).handle(body.model_dump(), {}, engine.now())
    return {"vendor_id": vid, "vendor_name": v["name"], **reply}


# ── simulation ─────────────────────────────────────────────────────────────
@router.get("/market/clock")
def get_clock() -> dict[str, Any]:
    return engine.clock().view()


@router.post("/market/clock")
def set_clock(body: ClockIn) -> dict[str, Any]:
    if body.actor.role not in ("admin", "procurement_manager"):
        raise HTTPException(403, "Only administrators or procurement managers can change the simulation clock.")
    with engine.LOCK:
        c = engine.clock()
        if body.one_day_real_seconds:
            c.set_speed(86400 / body.one_day_real_seconds)
        if body.paused is not None:
            c.pause(body.paused)
        if body.advance_days:
            c.advance(body.advance_days)
        engine.save()
    engine.tick()
    return engine.clock().view()


@router.post("/market/reset")
def reset(actor: Actor) -> dict[str, Any]:
    if actor.role not in ("admin", "procurement_manager"):
        raise HTTPException(403, "Only an administrator or procurement manager can reset the demo data.")
    engine.reset()
    return {"ok": True}


async def ticker() -> None:
    """Keeps the simulation moving without anyone in the chat: quotations arrive,
    negotiations continue and delivery follow-ups happen on schedule."""
    from procureai.assistant import brain

    brain.warm_up()
    while True:
        try:
            await asyncio.to_thread(engine.tick)
        except Exception:  # never let the background loop die
            pass
        await asyncio.sleep(2)
