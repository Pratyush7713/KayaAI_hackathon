# Vendor & Product Discovery Agent

Offline-first discovery against the curated local catalogue (`data/sample/vendors/catalog.json`). Never invents companies or model numbers. Product matches explain equivalence vs shortfalls from catalog specs only.

## MCP / API

- Tool: `discover_vendors_and_products`
- REST: `POST /agents/discovery`

Online mode does **not** scrape the open web inventively; it documents limitations instead.
