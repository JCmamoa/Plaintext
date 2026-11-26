"""AI Layer package: LLM providers, structured output validation, and cost accounting."""

from backend.ai.llm_client import (
    AnthropicProvider,
    BaseLLMProvider,
    LLMProviderError,
    LLMResult,
    LocalMockLLMProvider,
    OpenAICompatibleProvider,
    build_llm_providers,
    calculate_cost_usd,
    estimate_tokens,
)
from backend.ai.structured import (
    PYDANTIC_AVAILABLE,
    SimulationParametersSchema,
    StructuredAIPlanSchema,
    StructuredOutputError,
    parse_structured_plan,
)

__all__ = [
    "AnthropicProvider",
    "BaseLLMProvider",
    "LLMProviderError",
    "LLMResult",
    "LocalMockLLMProvider",
    "OpenAICompatibleProvider",
    "PYDANTIC_AVAILABLE",
    "SimulationParametersSchema",
    "StructuredAIPlanSchema",
    "StructuredOutputError",
    "build_llm_providers",
    "calculate_cost_usd",
    "estimate_tokens",
    "parse_structured_plan",
]
