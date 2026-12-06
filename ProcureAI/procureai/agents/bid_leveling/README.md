# Bid Leveling Agent

Compares vendor quotations on a common scope. Arithmetic is **deterministic Python** — missing transportation/installation is never silently treated as ₹0.

## Run

```bash
python -c "from procureai.agents.bid_leveling import BidLevelingAgent; ..."
# MCP tool: level_vendor_bids
# REST: POST /agents/bid-leveling
```

## Model

Uses shared `LLMProvider` (Ollama `qwen2.5:3b` when available). Core leveling does not require the LLM.

| | |
|---|---|
| Approx. API cost | $0 local |
| Typical latency | < 50 ms on sample quotes (deterministic path) |
