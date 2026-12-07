from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from insurance_common.db import JSONType, infra_models, new_id, utcnow


class Base(DeclarativeBase):
    pass


INFRA = infra_models(Base)


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    doc_type: Mapped[str] = mapped_column(String(20), index=True)
    schema_version: Mapped[str] = mapped_column(String(10), default="1.0")
    template_version: Mapped[str] = mapped_column(String(10))
    version: Mapped[int] = mapped_column(Integer, default=1)
    customer_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)  # NULL = public (PRODUCT_TERMS)
    policy_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)
    quote_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)
    product: Mapped[str | None] = mapped_column(String(10), index=True, nullable=True)
    title: Mapped[str] = mapped_column(String(200))
    meta: Mapped[dict] = mapped_column(JSONType)
    sections: Mapped[list] = mapped_column(JSONType)
    markdown: Mapped[str] = mapped_column(Text)
    checksum: Mapped[str] = mapped_column(String(64))
    source_event_id: Mapped[str | None] = mapped_column(String(36), unique=True, nullable=True)
    storage_path: Mapped[str | None] = mapped_column(String(300), nullable=True)  # Azure Blob path when DOCUMENT_STORE=azure-blob
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class Chunk(Base):
    __tablename__ = "chunks"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id"), index=True)
    section_id: Mapped[str] = mapped_column(String(40))
    section_title: Mapped[str] = mapped_column(String(120))
    text: Mapped[str] = mapped_column(Text)
    chunk_index: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    embedding: Mapped[list | None] = mapped_column(JSONType, nullable=True)  # NULL while the embedding call is pending
    embedding_model: Mapped[str] = mapped_column(String(80), index=True, default="hashing-512", server_default="hashing-512")
    doc_type: Mapped[str] = mapped_column(String(20), index=True)
    product: Mapped[str | None] = mapped_column(String(10), index=True, nullable=True)
    customer_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)
    policy_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)


class PolicyRef(Base):
    """Minimal policy read model so receipts can reference product and policy number."""

    __tablename__ = "policy_refs"
    policy_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    customer_id: Mapped[str] = mapped_column(String(36))
    product: Mapped[str] = mapped_column(String(10))
    policy_number: Mapped[str | None] = mapped_column(String(32), nullable=True)
    insured_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
