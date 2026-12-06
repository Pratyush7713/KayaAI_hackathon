# ProcureAI Specialist Agents

Each specialist under `procureai/agents/` is independently runnable via:

- Python API (`Agent().run(input_model)`)
- REST (`/agents/...`)
- MCP (`python -m procureai.mcp_servers.server`)

## Shared contract

Input/output: Pydantic models in `procureai/schemas/`.  
Envelope: `AgentRunResult` with `result`, `evidence`, `confidence`, `human_review`, `missing_information`, `meta` (model, duration_ms, tool_calls).

## Per-agent notes

| Agent | Deterministic core | LLM role |
|---|---|---|
| Bid leveling | All money math in Python | Optional quote parsing later |
| Compliance | Comparison rules in Python | Optional datasheet extraction |
| Discovery | Catalogue match only | Optional online enrichment (disabled offline) |
| Prequal | Scorecard rules; missing ≠ fail | Optional doc classification |
| Delivery risk | Date/slack rules + ranges | Optional commitment extraction |

See root README for models, cost, and demo.
