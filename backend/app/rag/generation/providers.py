"""The answer model chosen by RAG_LLM_PROVIDER: local Gemma through Ollama (default), Claude with a subscription login through the Claude
Agent SDK ("claude", the team_pulse flow), or Claude with an API key through the Anthropic API ("claude_api")."""
from app.rag.generation.ollama_llm import LlmClient, OllamaLlm
from app.rag.settings import RagSettings


def make_llm(settings: RagSettings) -> LlmClient:
    if settings.llm_provider == "claude":
        from app.rag.generation.claude_code_llm import ClaudeCodeLlm

        return ClaudeCodeLlm(settings)
    if settings.llm_provider == "claude_api":
        from app.rag.generation.claude_llm import ClaudeLlm

        return ClaudeLlm(settings)
    return OllamaLlm(settings)


def is_claude(settings: RagSettings) -> bool:
    return settings.llm_provider in ("claude", "claude_api")


def model_name(settings: RagSettings) -> str:
    """The model recorded in answers, metrics and the cache key."""
    return settings.claude_model if is_claude(settings) else settings.llm_model
