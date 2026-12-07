from pydantic import field_validator

from insurance_common.config import ServiceSettings


class Settings(ServiceSettings):
    service_name: str = "document-service"
    support_email: str = "support@insuranext.example"
    support_phone: str = "+911800000000"
    insurer_name: str = "InsuraNext Ltd."

    # ---- Document storage --------------------------------------------------------------
    # "database": documents live only in PostgreSQL (local default).
    # "azure-blob": every generated document is also stored in Azure Blob Storage (.md + .json).
    document_store: str = "database"
    azure_storage_connection_string: str | None = None  # dev/test: from the storage account "Access keys"
    azure_storage_account_url: str | None = None  # prod: https://<account>.blob.core.windows.net + managed identity
    azure_storage_container: str = "insuranext-documents"

    # ---- Models (Azure AI Foundry, OpenAI v1 endpoint) ---------------------------------
    embedder: str = "hashing"  # hashing (local, no Azure) | azure-openai
    llm_provider: str = "none"  # none (extractive answers) | azure-openai
    azure_openai_endpoint: str | None = None  # https://<resource>.openai.azure.com  (/openai/v1/ is appended)
    azure_openai_api_key: str | None = None  # leave empty to use Microsoft Entra ID (managed identity / az login)
    azure_openai_token_scope: str = "https://cognitiveservices.azure.com/.default"  # noqa: S105 - OAuth scope, not a secret
    azure_openai_embedding_deployment: str = "text-embedding-3-small"
    azure_openai_chat_deployment: str = "gpt-5-nano"  # the deployment NAME in Foundry (gpt-5-nano: cheapest GPT-5)
    azure_openai_timeout_seconds: float = 60.0
    embedding_dim: int = 512  # hashing embedder only

    # ---- RAG behaviour -------------------------------------------------------------------
    rag_top_k: int = 5
    auto_reindex: bool = True  # re-embed vectors from a previous embedding model at startup (background)
    rag_min_score: float | None = None  # hits below this similarity are ignored; default depends on the embedder

    @property
    def effective_min_score(self) -> float:
        # Real embedding models give unrelated text a cosine of roughly 0.1-0.25; the local hashing embedder scores lower.
        if self.rag_min_score is not None:
            return self.rag_min_score
        return 0.25 if self.embedder == "azure-openai" else 0.12

    # GPT-5 models (gpt-5-nano) are reasoning models: this budget covers thinking AND the answer.
    llm_max_output_tokens: int = 2500
    llm_temperature: float | None = None  # leave unset for reasoning models that reject temperature
    llm_reasoning_effort: str | None = None  # minimal | low | medium | high (GPT-5 family); "low" keeps answers fast and cheap
    chunk_max_chars: int = 1200
    chunk_overlap_chars: int = 150

    @field_validator(
        "azure_storage_connection_string",
        "azure_storage_account_url",
        "azure_openai_endpoint",
        "azure_openai_api_key",
        "llm_temperature",
        "llm_reasoning_effort",
        "rag_min_score",
        mode="before",
    )
    @classmethod
    def _empty_is_none(cls, v):
        # docker compose passes unset variables as empty strings
        return None if v in ("", None) else v
