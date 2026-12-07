"""Document / RAG service. Run: uvicorn app.main:create_app --factory"""

from functools import lru_cache
from typing import Any

from fastapi import FastAPI

from insurance_common.service import create_service_app

from .api import router
from .claims import HANDLERS as CLAIM_HANDLERS
from .config import Settings
from .domain import HANDLERS, auto_reindex, ensure_store, seed_product_terms
from .embedding import build_embedder
from .llm import build_chat_model, build_openai_client
from .models import INFRA, Base
from .storage import build_store


def create_app(settings: Settings | None = None, **overrides: Any) -> FastAPI:
    settings = settings or Settings()
    given = overrides.pop("extras", {})

    @lru_cache(maxsize=1)
    def openai_client():  # one Azure AI Foundry client shared by embeddings and chat
        return build_openai_client(settings)

    extras = {
        "store": given.get("store") or build_store(settings),
        "embedder": given.get("embedder") or build_embedder(settings, openai_client),
        "llm": given["llm"] if "llm" in given else build_chat_model(settings, openai_client),
    }
    return create_service_app(
        settings=settings,
        title="Document / RAG Service",
        description=(
            "Generates structured, versioned documents from events, stores them (PostgreSQL + Azure Blob Storage), "
            "embeds them with Azure AI Foundry and answers questions with citations (RAG)."
        ),
        routers=[router],
        metadata=Base.metadata,
        infra=INFRA,
        audit_prefix="/documents",
        handlers={**HANDLERS, **CLAIM_HANDLERS},
        startup=[ensure_store, seed_product_terms, auto_reindex],
        extras=extras,
        **overrides,
    )
