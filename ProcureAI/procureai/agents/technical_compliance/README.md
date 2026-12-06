# Spec & Submittal Compliance Agent

Parameter-by-parameter comparison with rules: `exact`, `min`, `max`, `tolerance`, `cert`. Every result cites document/page evidence when provided. Missing evidence ≠ compliant.

## MCP / API

- Tool: `check_technical_compliance`
- REST: `POST /agents/compliance`

## Model / cost

Local Ollama optional; comparison rules are deterministic. **$0** token cost locally; latency typically < 50 ms on sample submittals.
