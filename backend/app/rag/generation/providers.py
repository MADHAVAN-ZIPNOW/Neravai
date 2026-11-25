"""The answer model chosen by RAG_LLM_PROVIDER: Claude with a subscription login through the Claude Agent SDK ("claude", the default) or
Claude with an API key through the Anthropic API ("claude_api"). Claude is the only provider (docs/llm-policy.md)."""
from app.rag.generation.llm_types import LlmClient
from app.rag.settings import RagSettings


def make_llm(settings: RagSettings) -> LlmClient:
    if settings.llm_provider == "claude_api":
        from app.rag.generation.claude_llm import ClaudeLlm

        return ClaudeLlm(settings)
    from app.rag.generation.claude_code_llm import ClaudeCodeLlm

    return ClaudeCodeLlm(settings)


def is_claude(settings: RagSettings) -> bool:
    return True  # Claude is the only provider; kept so the callers that branch on it keep working


def model_name(settings: RagSettings) -> str:
    """The model recorded in answers, metrics and the cache key."""
    return settings.claude_model
