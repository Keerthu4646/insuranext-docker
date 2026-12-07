"""Azure adapters: exact requests sent to Azure AI Foundry (OpenAI v1 API) and Blob Storage, with mocked HTTP."""

import json

import httpx
import pytest

from app.config import Settings
from app.embedding import AzureOpenAIEmbedder, build_embedder
from app.llm import AzureOpenAIChat, build_chat_model, build_openai_client, foundry_base_url
from app.storage import AzureBlobStore, DatabaseOnlyStore, blob_path, build_store
from insurance_common.testing import base_test_env


def settings(**kw):
    return Settings(
        **(base_test_env("document-service") | {"azure_openai_endpoint": "https://insuranext-ai.openai.azure.com/", "azure_openai_api_key": "test-key-not-real"} | kw)
    )


class Recorder:
    def __init__(self):
        self.requests: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        body = json.loads(request.content)
        if request.url.path.endswith("/embeddings"):
            data = [{"object": "embedding", "index": i, "embedding": [3.0, 4.0] + [0.0] * 6} for i, _ in enumerate(body["input"])]
            return httpx.Response(200, json={"object": "list", "data": data, "model": body["model"], "usage": {"prompt_tokens": 5, "total_tokens": 5}})
        return httpx.Response(
            200,
            json={
                "id": "c1",
                "object": "chat.completion",
                "created": 0,
                "model": "gpt-5-mini-2025-08-07",
                "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": " Answer [1] "}}],
                "usage": {"prompt_tokens": 50, "completion_tokens": 7, "total_tokens": 57},
            },
        )


def client_for(rec, st):
    return build_openai_client(st, http_client=httpx.Client(transport=httpx.MockTransport(rec.handler)))


@pytest.mark.parametrize(
    "endpoint,expected",
    [
        ("https://res.openai.azure.com/", "https://res.openai.azure.com/openai/v1/"),
        ("https://res.services.ai.azure.com", "https://res.services.ai.azure.com/openai/v1/"),
        ("https://res.openai.azure.com/openai/v1/", "https://res.openai.azure.com/openai/v1/"),
    ],
)
def test_foundry_base_url(endpoint, expected):
    assert foundry_base_url(endpoint) == expected


def test_embeddings_request_uses_v1_endpoint_deployment_and_key():
    rec, st = Recorder(), settings()
    emb = AzureOpenAIEmbedder(client_for(rec, st), "text-embedding-3-small")
    vecs = emb.embed_many(["a", "b"])
    req = rec.requests[0]
    assert str(req.url) == "https://insuranext-ai.openai.azure.com/openai/v1/embeddings"
    assert "api-version" not in str(req.url)
    assert req.headers["authorization"] == "Bearer test-key-not-real"
    body = json.loads(req.content)
    assert body["model"] == "text-embedding-3-small" and body["input"] == ["a", "b"]
    assert vecs[0][:2] == [0.6, 0.8]  # normalised
    assert emb.name == "azure-openai:text-embedding-3-small"


def test_embeddings_are_batched():
    rec, st = Recorder(), settings()
    emb = AzureOpenAIEmbedder(client_for(rec, st), "text-embedding-3-small")
    assert len(emb.embed_many([f"t{i}" for i in range(130)])) == 130 and len(rec.requests) == 3


def test_chat_request_shape_works_for_reasoning_models():
    rec, st = Recorder(), settings()
    chat = AzureOpenAIChat(client_for(rec, st), "insuranext-chat", max_output_tokens=500)
    result = chat.complete("system rules", "question")
    body = json.loads(rec.requests[0].content)
    assert str(rec.requests[0].url) == "https://insuranext-ai.openai.azure.com/openai/v1/chat/completions"
    assert body["model"] == "insuranext-chat" and body["max_completion_tokens"] == 500 and "temperature" not in body
    assert body["messages"][0] == {"role": "system", "content": "system rules"}
    assert result.text == "Answer [1]" and result.input_tokens == 50 and result.output_tokens == 7


def test_chat_temperature_only_when_configured():
    rec, st = Recorder(), settings()
    AzureOpenAIChat(client_for(rec, st), "insuranext-chat", temperature=0.1).complete("s", "u")
    assert json.loads(rec.requests[0].content)["temperature"] == 0.1


def test_factories_select_adapters():
    st = settings(embedder="azure-openai", llm_provider="azure-openai")
    assert build_embedder(st, object).name == "azure-openai:text-embedding-3-small"
    assert build_chat_model(st, object).name == "azure-openai:gpt-5-nano"  # default deployment
    assert build_chat_model(settings(), object) is None
    assert build_embedder(settings(), object).name == "hashing-512"
    with pytest.raises(ValueError):
        build_openai_client(settings(azure_openai_endpoint=""))


def test_empty_env_values_are_treated_as_unset():
    assert settings(azure_openai_api_key="", llm_temperature="").azure_openai_api_key is None


class FakeContainer:
    container_name = "insuranext-documents"

    def __init__(self):
        self.uploads = {}

    def upload_blob(self, name, data, overwrite, metadata, content_settings):
        self.uploads[name] = (data, metadata, content_settings.content_type, overwrite)

    def create_container(self):
        from azure.core.exceptions import ResourceExistsError

        raise ResourceExistsError("exists")


def test_azure_blob_store_uploads_markdown_and_json_with_metadata():
    c = FakeContainer()
    store = AzureBlobStore(c)
    store.ensure_ready()  # existing container is fine
    path = blob_path("insuranext", None, "PRODUCT_TERMS", "doc-1", 2)
    assert path == "insuranext/public/PRODUCT_TERMS/doc-1/v2"
    assert store.save(path, "# Title", {"a": 1}, {"doc_type": "PRODUCT_TERMS", "version": 2, "policy_id": None}) == f"{path}.md"
    md, meta, ctype, overwrite = c.uploads[f"{path}.md"]
    assert md == b"# Title" and ctype.startswith("text/markdown") and meta == {"doc_type": "PRODUCT_TERMS", "version": "2"} and overwrite
    assert json.loads(c.uploads[f"{path}.json"][0]) == {"a": 1}


def test_build_store_from_settings():
    assert isinstance(build_store(settings()), DatabaseOnlyStore)
    conn = "DefaultEndpointsProtocol=https;AccountName=stinsuranext;AccountKey=" + "A" * 88 + ";EndpointSuffix=core.windows.net"  # secret-scan: ignore
    store = build_store(settings(document_store="azure-blob", azure_storage_connection_string=conn))
    assert isinstance(store, AzureBlobStore) and store.container.container_name == "insuranext-documents"
    with pytest.raises(ValueError):
        build_store(settings(document_store="azure-blob"))


def test_min_score_default_depends_on_embedder():
    assert settings().effective_min_score == 0.12
    assert settings(embedder="azure-openai").effective_min_score == 0.25
    assert settings(embedder="azure-openai", rag_min_score="0.4").effective_min_score == 0.4


def test_foundry_local_needs_no_key():
    rec = Recorder()
    st = settings(azure_openai_endpoint="http://localhost:5272/v1", azure_openai_api_key="")
    AzureOpenAIChat(client_for(rec, st), "phi-4-mini").complete("s", "u")
    assert str(rec.requests[0].url) == "http://localhost:5272/v1/chat/completions"
    assert rec.requests[0].headers["authorization"] == "Bearer not-needed"


def test_foundry_base_url_accepts_portal_urls():
    from app.llm import foundry_base_url

    assert foundry_base_url("https://r.openai.azure.com/") == "https://r.openai.azure.com/openai/v1/"
    assert foundry_base_url("https://r.services.ai.azure.com/openai/v1/responses") == "https://r.services.ai.azure.com/openai/v1/"
    assert foundry_base_url("https://r.services.ai.azure.com/openai/v1/chat/completions") == "https://r.services.ai.azure.com/openai/v1/"
    assert foundry_base_url("https://r.openai.azure.com/openai/v1") == "https://r.openai.azure.com/openai/v1/"
    assert foundry_base_url("http://localhost:5272/v1") == "http://localhost:5272/v1/"


def test_reasoning_effort_is_sent_and_dropped_if_the_deployment_rejects_it():
    rec, st = Recorder(), settings()
    chat = AzureOpenAIChat(client_for(rec, st), "gpt-5-nano", reasoning_effort="low")
    chat.complete("s", "u")
    assert json.loads(rec.requests[0].content)["reasoning_effort"] == "low"

    calls: list[dict] = []

    def picky(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        calls.append(body)
        if "reasoning_effort" in body:
            return httpx.Response(400, json={"error": {"message": "Unrecognized request argument supplied: reasoning_effort", "code": "invalid"}})
        return rec.handler(request)

    from openai import OpenAI

    client = OpenAI(base_url="https://x.openai.azure.com/openai/v1/", api_key="k", max_retries=0, http_client=httpx.Client(transport=httpx.MockTransport(picky)))
    chat = AzureOpenAIChat(client, "classic-model", reasoning_effort="low")
    assert chat.complete("s", "u").text == "Answer [1]"
    assert "reasoning_effort" in calls[0] and "reasoning_effort" not in calls[1] and chat.reasoning_effort is None
