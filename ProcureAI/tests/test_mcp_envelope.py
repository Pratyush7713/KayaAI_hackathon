"""Every KayaAI MCP tool answers with data, sources, confidence and a human hand-off flag."""
import json

from procureai.mcp_servers import server as srv


def _check(d):
    assert set(d) >= {"status", "data", "sources", "confidence"}
    c = d["confidence"]
    assert 0 <= c["score"] <= 1 and c["level"] in ("high", "medium", "low")
    assert isinstance(c["human_review_required"], bool)
    assert d["status"] == ("needs_human_review" if c["human_review_required"] else "completed")


def test_search_has_sources_and_confidence():
    d = json.loads(srv.search_vendor_database(city="Pune"))
    _check(d)
    assert d["data"] and len(d["sources"]) == len(d["data"])
    assert all(s["source"] for s in d["sources"])


def test_no_match_hands_off_to_a_person():
    d = json.loads(srv.search_vendor_database(city="Atlantis"))
    _check(d)
    assert d["status"] == "needs_human_review" and d["confidence"]["score"] == 0


def test_trust_freight_and_inquiries():
    vid = json.loads(srv.search_vendor_database(city="Pune"))["data"][0]["id"]
    for raw in (srv.vendor_trust_report(vid), srv.estimate_freight(vid, "Mumbai", 500), srv.inquiry_status()):
        _check(json.loads(raw))
    assert json.loads(srv.vendor_trust_report("NOPE"))["status"] == "needs_human_review"
