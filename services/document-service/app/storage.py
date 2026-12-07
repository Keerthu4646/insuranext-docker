"""Document storage adapters.

The database row is always the source of truth. With DOCUMENT_STORE=azure-blob every document is
also written to Azure Blob Storage as Markdown (human/LLM readable) and JSON (structured), with
blob metadata for filtering. Layout:

    <container>/<tenant>/<customer_id | public>/<DOC_TYPE>/<document_id>/v<version>.md
    <container>/<tenant>/<customer_id | public>/<DOC_TYPE>/<document_id>/v<version>.json
"""

from __future__ import annotations

import json
import logging
from typing import Any, Protocol

log = logging.getLogger("storage")


class DocumentStore(Protocol):
    name: str

    def save(self, path: str, markdown: str, structured: dict[str, Any], metadata: dict[str, str]) -> str: ...
    def read_markdown(self, path: str) -> str | None: ...
    def ensure_ready(self) -> None: ...


def blob_path(tenant: str, customer_id: str | None, doc_type: str, document_id: str, version: int) -> str:
    return f"{tenant}/{customer_id or 'public'}/{doc_type}/{document_id}/v{version}"


class DatabaseOnlyStore:
    """Local default: nothing leaves PostgreSQL."""

    name = "database"

    def save(self, path: str, markdown: str, structured: dict[str, Any], metadata: dict[str, str]) -> str | None:  # type: ignore[override]
        return None

    def read_markdown(self, path: str) -> str | None:
        return None

    def ensure_ready(self) -> None:
        return None


class AzureBlobStore:
    name = "azure-blob"

    def __init__(self, container_client) -> None:
        self.container = container_client

    def ensure_ready(self) -> None:
        from azure.core.exceptions import ResourceExistsError  # noqa: PLC0415

        try:
            self.container.create_container()
            log.info("created blob container %s", self.container.container_name)
        except ResourceExistsError:
            pass

    def save(self, path: str, markdown: str, structured: dict[str, Any], metadata: dict[str, str]) -> str:
        from azure.storage.blob import ContentSettings  # noqa: PLC0415

        safe_meta = {k: str(v) for k, v in metadata.items() if v is not None}
        self.container.upload_blob(
            f"{path}.md",
            markdown.encode("utf-8"),
            overwrite=True,
            metadata=safe_meta,
            content_settings=ContentSettings(content_type="text/markdown; charset=utf-8"),
        )
        self.container.upload_blob(
            f"{path}.json",
            json.dumps(structured, ensure_ascii=False, default=str).encode("utf-8"),
            overwrite=True,
            metadata=safe_meta,
            content_settings=ContentSettings(content_type="application/json"),
        )
        return f"{path}.md"

    def read_markdown(self, path: str) -> str | None:
        return self.container.download_blob(path).readall().decode("utf-8")


def build_store(settings) -> DocumentStore:
    if settings.document_store == "database":
        return DatabaseOnlyStore()
    if settings.document_store != "azure-blob":
        raise ValueError(f"Unknown DOCUMENT_STORE {settings.document_store!r}")
    from azure.storage.blob import BlobServiceClient  # noqa: PLC0415

    if settings.azure_storage_connection_string:
        service = BlobServiceClient.from_connection_string(settings.azure_storage_connection_string)
    elif settings.azure_storage_account_url:
        from azure.identity import DefaultAzureCredential  # noqa: PLC0415

        service = BlobServiceClient(settings.azure_storage_account_url, credential=DefaultAzureCredential())
    else:
        raise ValueError("DOCUMENT_STORE=azure-blob needs AZURE_STORAGE_CONNECTION_STRING or AZURE_STORAGE_ACCOUNT_URL")
    return AzureBlobStore(service.get_container_client(settings.azure_storage_container))
