# ADR 002: LLM Resilience, Fallback Routing & Structured Outputs

- **Status:** Accepted
- **Context:** External LLM APIs suffer transient timeouts, rate limits, and malformed JSON responses, which break executive analytics workflows.
- **Decision:**
  1. **Structured Outputs (`backend/ai/structured.py`)**: Every LLM response must pass strict schema validation (`StructuredAIPlan`), normalizing code fences and clamping simulation deltas (`[-95%, +500%]`, `1..36` months).
  2. **Retry + Fallback Engine (`backend/resilience/retry.py`)**: `ResilienceEngine` executes the primary LLM with bounded exponential backoff and automatically fails over to a secondary provider (`fallback_llm`) on exhaustion, surfacing a transparent warning badge in the UI.
  3. **Zero-Key Deterministic Bilingual Mock (`LocalMockLLMProvider`)**: Enables instant local, CI, and portfolio demonstrations without external API secrets.
- **Consequences:** Predictable JSON contracts across all layers and graceful degradation under provider outages.
