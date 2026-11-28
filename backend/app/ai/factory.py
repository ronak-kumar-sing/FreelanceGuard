"""Factory for instantiating LLM and embedding clients from application settings."""

from app.ai.embeddings import EmbeddingClient, GeminiEmbeddingClient, OllamaEmbeddingClient
from app.ai.llm_client import LLMClient, LLMUnavailable
from app.ai.providers.gemini import GeminiClient
from app.ai.providers.ollama import OllamaClient
from app.config import Settings


def make_llm_client(settings: Settings) -> LLMClient:
    """Create an LLM client based on the configured provider."""
    if settings.llm_provider == "ollama":
        return OllamaClient(
            base_url=settings.ollama_base_url,
            model=settings.ollama_model,
            timeout_seconds=settings.llm_timeout_seconds,
        )
    if settings.llm_provider == "gemini":
        if settings.gemini_api_key is None:
            raise LLMUnavailable("Set GEMINI_API_KEY in .env to use Gemini")
        return GeminiClient(
            api_key=settings.gemini_api_key,
            model=settings.gemini_model,
            timeout_seconds=settings.llm_timeout_seconds,
        )
    raise ValueError(f"Unknown LLM provider: {settings.llm_provider}")


def make_embedding_client(settings: Settings) -> EmbeddingClient:
    """Create an embedding client based on application settings."""
    if settings.embedding_provider == "ollama":
        return OllamaEmbeddingClient(
            base_url=settings.ollama_base_url,
            model=settings.embedding_model,
            timeout_seconds=settings.llm_timeout_seconds,
        )
    if settings.embedding_provider == "gemini":
        if settings.gemini_api_key is None:
            raise LLMUnavailable("Set GEMINI_API_KEY in .env to use Gemini embeddings")
        return GeminiEmbeddingClient(
            api_key=settings.gemini_api_key,
            model=settings.gemini_embedding_model,
            timeout_seconds=float(settings.llm_timeout_seconds),
        )
    raise ValueError(f"Unknown embedding provider: {settings.embedding_provider}")
