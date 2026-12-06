"""Show what Amber gets: connect to KayaAI's MCP server as a client and print one answer.

Run from the ProcureAI folder:
    .venv/bin/python scripts/mcp_demo.py [city]

It starts the MCP server over stdio (as Amber would), lists the tools, calls
search_vendor_database and vendor_trust_report, and prints the status, the confidence
and the first sources of each answer.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

logging.disable(logging.INFO)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def show(name: str, d: dict) -> None:
    c = d["confidence"]
    print(f"\n── {name} ──")
    print(f"status: {d['status']}")
    print(f"confidence: {c['score']} ({c['level']}): {c['rationale']}")
    if c["human_review_required"]:
        print(f"hand-off to a person: {c['human_review_reason']}")
    for s in d["sources"][:3]:
        print("source:", json.dumps({k: v for k, v in s.items() if k in ("type", "source", "url", "factor", "note")}, ensure_ascii=False))


async def main(city: str) -> None:
    env = {**os.environ, "PYTHONPATH": ROOT, "OFFLINE_MODE": "true"}
    params = StdioServerParameters(command=sys.executable, args=["-m", "procureai.mcp_servers.server"], env=env, cwd=ROOT)
    async with stdio_client(params, errlog=open(os.devnull, "w")) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            tools = (await s.list_tools()).tools
            print(f"Connected to KayaAI over MCP: {len(tools)} tools")
            print("  " + ", ".join(t.name for t in tools))
            found = json.loads((await s.call_tool("search_vendor_database", {"city": city})).content[0].text)
            show(f"search_vendor_database(city={city!r}): {len(found['data'])} vendors", found)
            if found["data"]:
                v = found["data"][0]
                tr = json.loads((await s.call_tool("vendor_trust_report", {"vendor_id": v["id"]})).content[0].text)
                t = tr["data"]["trust"]
                show(f"vendor_trust_report({v['id']}): {v['name']}, trust {t['score']}/100, rating {t['vendor_rating']}/5", tr)
            none = json.loads((await s.call_tool("search_vendor_database", {"city": "Atlantis"})).content[0].text)
            show("search_vendor_database(city='Atlantis')", none)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "Pune"))
