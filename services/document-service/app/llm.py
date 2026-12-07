"""Azure AI Foundry clients (OpenAI v1 endpoint) and the chat model used to write answers."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Protocol

log = logging.getLogger("llm")


LOCAL_HOSTS = ("localhost", "127.0.0.1", "host.docker.internal")


def foundry_base_url(endpoint: str) -> str:
    """Azure AI Foundry: https://<res>.openai.azure.com or https://<res>.services.ai.azure.com -> .../openai/v1/.
    Any URL already ending in /v1 (e.g. Foundry Local http://localhost:5272/v1) is used as-is."""
    e = endpoint.strip().rstrip("/")
    # Accept URLs copied from the portal with a path, e.g. .../openai/v1/responses or .../openai/v1/chat/completions
    if "/openai/" in e or e.endswith("/openai"):
        e = e[: e.index("/openai")]
        return e + "/openai/v1/"
    if e.endswith("/v1"):
        return e + "/"
    for suffix in ("/responses", "/chat/completions", "/embeddings"):
        if e.endswith("/v1" + suffix):
            return e[: -len(suffix)] + "/"
    return e + "/openai/v1/"


def is_local(endpoint: str) -> bool:
    from urllib.parse import urlparse  # noqa: PLC0415

    return (urlparse(endpoint).hostname or "") in LOCAL_HOSTS


def build_openai_client(settings, http_client=None):
    """OpenAI SDK pointed at the Azure AI Foundry v1 endpoint (no api-version needed).

    Auth: API key if AZURE_OPENAI_API_KEY is set, otherwise Microsoft Entra ID through
    DefaultAzureCredential (managed identity in Azure, `az login` on a developer machine).
    """
    from openai import OpenAI  # noqa: PLC0415

    if not settings.azure_openai_endpoint:
        raise ValueError("AZURE_OPENAI_ENDPOINT is required for EMBEDDER/LLM_PROVIDER=azure-openai")
    if settings.azure_openai_api_key:
        api_key = settings.azure_openai_api_key
    elif is_local(settings.azure_openai_endpoint):
        api_key = "not-needed"  # Foundry Local on your own PC does not use keys
    else:
        from azure.identity import DefaultAzureCredential, get_bearer_token_provider  # noqa: PLC0415

        api_key = get_bearer_token_provider(DefaultAzureCredential(), settings.azure_openai_token_scope)
    return OpenAI(
        base_url=foundry_base_url(settings.azure_openai_endpoint),
        api_key=api_key,
        timeout=settings.azure_openai_timeout_seconds,
        max_retries=2,
        http_client=http_client,
    )


@dataclass(frozen=True)
class ChatResult:
    text: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0


class ChatModel(Protocol):
    name: str

    def complete(self, system: str, user: str) -> ChatResult: ...


class AzureOpenAIChat:
    def __init__(self, client, deployment: str, max_output_tokens: int = 2500, temperature: float | None = None, reasoning_effort: str | None = None) -> None:
        self.client = client
        self.deployment = deployment
        self.max_output_tokens = max_output_tokens
        self.temperature = temperature
        self.reasoning_effort = reasoning_effort
        self.name = f"azure-openai:{deployment}"

    def complete(self, system: str, user: str) -> ChatResult:
        kwargs: dict = {
            "model": self.deployment,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            # max_completion_tokens works for both classic and reasoning (GPT-5 family) models
            "max_completion_tokens": self.max_output_tokens,
        }
        if self.temperature is not None:
            kwargs["temperature"] = self.temperature
        if self.reasoning_effort:
            kwargs["reasoning_effort"] = self.reasoning_effort
        try:
            resp = self.client.chat.completions.create(**kwargs)
        except Exception as e:
            # A non-reasoning deployment rejects reasoning_effort: drop it once and remember.
            if "reasoning_effort" in kwargs and "reasoning" in str(e).lower():
                log.warning("deployment %s does not accept reasoning_effort; retrying without it", self.deployment)
                self.reasoning_effort = None
                kwargs.pop("reasoning_effort")
                resp = self.client.chat.completions.create(**kwargs)
            else:
                raise
        usage = getattr(resp, "usage", None)
        return ChatResult(
            text=(resp.choices[0].message.content or "").strip(),
            model=getattr(resp, "model", None) or self.deployment,
            input_tokens=getattr(usage, "prompt_tokens", 0) or 0,
            output_tokens=getattr(usage, "completion_tokens", 0) or 0,
        )


def build_chat_model(settings, client_factory) -> ChatModel | None:
    if settings.llm_provider == "none":
        return None
    if settings.llm_provider == "azure-openai":
        return AzureOpenAIChat(
            client_factory(),
            settings.azure_openai_chat_deployment,
            settings.llm_max_output_tokens,
            settings.llm_temperature,
            settings.llm_reasoning_effort,
        )
    raise ValueError(f"Unknown LLM_PROVIDER {settings.llm_provider!r}")
