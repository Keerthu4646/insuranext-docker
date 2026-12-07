import logging
import re
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import PlainTextResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from insurance_common.audit import record_audit
from insurance_common.errors import NotFound, UpstreamError
from insurance_common.guardrails import check_prompt
from insurance_common.security import ALL_ROLES, ROLE_ADMIN, Principal, require_roles

from . import assistant, domain, summary
from . import doc_templates as T  # noqa: N812
from .models import Document
from .pdf import render_pdf

router = APIRouter(prefix="/documents", tags=["documents"])
DocType = Literal["QUOTE", "POLICY_SCHEDULE", "NOTICE", "RECEIPT", "PRODUCT_TERMS", "CLAIM_DECISION"]
reader = require_roles(*ALL_ROLES)


class Section(BaseModel):
    id: str
    title: str
    content: str


class DocumentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    doc_type: DocType
    title: str
    product: str | None
    policy_id: str | None
    quote_id: str | None
    version: int
    template_version: str
    created_at: datetime


class DocumentOut(DocumentSummary):
    customer_id: str | None
    schema_version: str
    checksum: str
    storage_path: str | None = Field(description="Azure Blob path of the Markdown copy (null when stored in the database only)")
    meta: dict[str, Any]
    sections: list[Section]


class SearchFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    doc_type: DocType | None = None
    product: Literal["HEALTH", "MOTOR", "LIFE"] | None = None
    policy_id: str | None = None


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    query: str = Field(min_length=3, max_length=500)
    top_k: int = Field(default=5, ge=1, le=20)
    filters: SearchFilters = Field(default_factory=SearchFilters)


class Citation(BaseModel):
    document_id: str
    section_id: str
    doc_type: DocType
    template_version: str
    version: int
    checksum: str


class SearchHit(BaseModel):
    document_id: str
    doc_type: DocType
    title: str
    product: str | None
    policy_id: str | None
    section_id: str
    section_title: str
    text: str
    score: float
    citation: Citation


class SearchResponse(BaseModel):
    query: str
    hits: list[SearchHit]


class RagContext(BaseModel):
    query: str
    context: str = Field(description="Prompt-ready context; every passage is tagged with its [n] citation index")
    citations: list[Citation]
    instructions: str


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=3, max_length=500)
    top_k: int = Field(default=5, ge=1, le=8)
    filters: SearchFilters = Field(default_factory=SearchFilters)


class AskCitation(BaseModel):
    n: int = Field(description="Number used in the answer text, e.g. [1]")
    document_id: str
    section_id: str
    doc_type: DocType
    title: str
    section_title: str
    version: int
    checksum: str
    excerpt: str


class AskResponse(BaseModel):
    question: str
    answer: str
    status: Literal["answered", "no_answer", "extractive"]
    grounded: bool = Field(description="True when every claim is backed by a cited source")
    model: str | None
    citations: list[AskCitation]
    retrieved: int
    latency_ms: int
    guardrails: list[str] = Field(
        default_factory=list,
        description="Guardrail decisions for this answer, e.g. input:redacted_pan, access:blocked_records, output:unsupported_amount",
    )


class ReindexRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reembed: bool = True
    upload_missing: bool = True


class ReindexResult(BaseModel):
    embedding_model: str
    document_store: str
    chunks_reembedded: int
    documents_uploaded: int
    chunks_pending: int
    documents_missing_in_store: int


class RagStatus(BaseModel):
    embedding_model: str
    answer_model: str | None
    document_store: str
    answers: Literal["ai", "extractive"]


class SummarySection(BaseModel):
    n: int = Field(description="Number used in the summary text, e.g. [3]")
    section_id: str
    section_title: str


class SummaryResponse(BaseModel):
    document_id: str
    title: str
    status: Literal["ai", "extractive"] = Field(description="ai = written by the Foundry chat model; extractive = first sentence of each section")
    model: str | None
    headline: str
    points: list[str] = Field(description="Plain-language key points; each ends with [n] section citations")
    sections: list[SummarySection]
    checksum: str = Field(description="Checksum of the document version that was summarised")
    cached: bool
    latency_ms: int


def _audit_search(s, ctx, p: Principal, action: str, body: "SearchRequest", hits: list[dict]) -> None:
    """Governance: who retrieved which documents (query text is redacted by the audit layer)."""
    record_audit(
        s,
        ctx,
        p,
        action,
        "document",
        None,
        details={"query_chars": len(body.query), "filters": body.filters.model_dump(exclude_none=True), "documents": sorted({h["document_id"] for h in hits})},
    )


def _get(s, p: Principal, doc_id: str, ctx=None, action: str | None = None) -> Document:
    """Record-access guardrail: denied attempts on an existing document are audited in their own transaction;
    successful reads of a customer's document are logged as `action` (BR-AI-3)."""
    d = s.get(Document, doc_id)
    if d is not None and not domain.can_read(p, d.customer_id):
        if ctx is not None:
            with ctx.db.session() as s2:
                record_audit(s2, ctx, p, "document.access_denied", "document", d.id, outcome="DENIED")
        d = None
    if d is None:
        raise NotFound("Document not found")
    if ctx is not None and action and d.customer_id is not None:
        record_audit(s, ctx, p, action, "document", d.id)
    return d


@router.get("", response_model=list[DocumentSummary], summary="List documents (own + product terms for customers)")
def list_documents(
    request: Request,
    doc_type: DocType | None = None,
    policy_id: str | None = None,
    customer_id: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    p: Principal = Depends(reader),
) -> list[DocumentSummary]:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        q = select(Document).order_by(Document.created_at.desc()).limit(limit)
        # Product terms: only the current wording is listed (older versions stay stored for audit, BR-DOC-9)
        q = q.where((Document.doc_type != "PRODUCT_TERMS") | (Document.template_version == T.TEMPLATE_VERSION))
        if not p.is_staff:
            q = q.where((Document.customer_id == p.user_id) | (Document.customer_id.is_(None)))
        elif customer_id:
            q = q.where(Document.customer_id == customer_id)
        if doc_type:
            q = q.where(Document.doc_type == doc_type)
        if policy_id:
            q = q.where(Document.policy_id == policy_id)
        return [DocumentSummary.model_validate(d) for d in s.scalars(q)]


@router.post("/search", response_model=SearchResponse, summary="Semantic search over documents (RAG retrieval)")
def search(body: SearchRequest, request: Request, p: Principal = Depends(reader)) -> SearchResponse:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        hits = domain.search(s, ctx, p, body.query, body.top_k, body.filters.model_dump())
        _audit_search(s, ctx, p, "document.search", body, hits)
        return SearchResponse(query=body.query, hits=[SearchHit.model_validate(h) for h in hits])


@router.post("/rag-context", response_model=RagContext, summary="Grounding context bundle for an LLM")
def rag_context(body: SearchRequest, request: Request, p: Principal = Depends(reader)) -> RagContext:
    ctx = request.app.state.ctx
    query = check_prompt(body.query, field_name="query").text  # context leaves the platform for an LLM: BR-AI-1..2
    with ctx.db.session() as s:
        hits, _ = domain.owned_hits(domain.search(s, ctx, p, query, body.top_k, body.filters.model_dump()), p)
        _audit_search(s, ctx, p, "document.rag_context", body, hits)
    passages = [f"[{i}] ({h['doc_type']} / {h['title']} / {h['section_title']})\n{h['text']}" for i, h in enumerate(hits, 1)]
    return RagContext(
        query=body.query,
        context="\n\n".join(passages),
        citations=[Citation.model_validate(h["citation"]) for h in hits],
        instructions="Answer only from the context. Cite passages as [n]. If the context does not contain the answer, say you don't know.",
    )


@router.post("/ask", response_model=AskResponse, summary="Ask a question; answer generated from your documents with citations (RAG)")
def ask(body: AskRequest, request: Request, p: Principal = Depends(reader)) -> AskResponse:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        return AskResponse.model_validate(assistant.answer(s, ctx, p, body.question, body.top_k, body.filters.model_dump()))


@router.get("/rag-status", response_model=RagStatus, summary="Which storage and models the RAG pipeline is using")
def rag_status(request: Request, _: Principal = Depends(reader)) -> RagStatus:
    x = request.app.state.ctx.extras
    llm = x.get("llm")
    return RagStatus(embedding_model=x["embedder"].name, answer_model=llm.name if llm else None, document_store=x["store"].name, answers="ai" if llm else "extractive")


@router.post("/reindex", response_model=ReindexResult, summary="Re-embed chunks and upload missing documents to Blob (admin)")
def reindex(body: ReindexRequest, request: Request, p: Principal = Depends(require_roles(ROLE_ADMIN))) -> ReindexResult:
    ctx = request.app.state.ctx
    try:
        result = domain.reindex(ctx, reembed=body.reembed, upload_missing=body.upload_missing)
    except Exception as e:
        raise UpstreamError("Embedding service unavailable; progress so far is saved, run reindex again", code="reindex_incomplete") from e
    with ctx.db.session() as s:
        record_audit(s, ctx, p, "document.reindex", "document", None, details=result)
    return ReindexResult.model_validate(result)


@router.get("/{document_id}", response_model=DocumentOut, summary="Get structured document")
def get_document(document_id: str, request: Request, p: Principal = Depends(reader)) -> DocumentOut:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        return DocumentOut.model_validate(_get(s, p, document_id, ctx, "document.view"))


@router.get(
    "/{document_id}/markdown", response_class=PlainTextResponse, summary="Rendered markdown with front matter", responses={200: {"content": {"text/markdown": {}}}}
)
def get_markdown(document_id: str, request: Request, p: Principal = Depends(reader)) -> PlainTextResponse:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        doc = _get(s, p, document_id, ctx, "document.view")
        markdown, path = doc.markdown, doc.storage_path
    if path:  # serve the stored copy from Azure Blob; fall back to the database copy if Blob is unreachable
        try:
            markdown = ctx.extras["store"].read_markdown(path) or markdown
        except Exception:
            logging.getLogger("documents").warning("blob read failed for %s; served database copy", document_id)
    return PlainTextResponse(markdown, media_type="text/markdown")


@router.post("/{document_id}/summary", response_model=SummaryResponse, summary="Plain-language AI summary of one document, with section citations")
def summarize_document(document_id: str, request: Request, p: Principal = Depends(reader)) -> SummaryResponse:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        doc = _get(s, p, document_id, ctx)
        result = summary.summarize(ctx, doc)
        record_audit(
            s,
            ctx,
            p,
            "document.summarize",
            "document",
            doc.id,
            details={k: result[k] for k in ("status", "model", "cached", "latency_ms", "input_tokens", "output_tokens")},
        )
    return SummaryResponse.model_validate(result)


@router.get(
    "/{document_id}/pdf",
    response_class=Response,
    summary="Download the document as a branded PDF",
    responses={200: {"content": {"application/pdf": {}}}},
)
def download_pdf(document_id: str, request: Request, p: Principal = Depends(reader)) -> Response:
    ctx = request.app.state.ctx
    st = ctx.settings
    with ctx.db.session() as s:
        doc = _get(s, p, document_id, ctx)
        data = render_pdf(doc, st.insurer_name, f"Questions? Email {st.support_email} or call {st.support_phone}.")
        record_audit(s, ctx, p, "document.download_pdf", "document", doc.id, details={"bytes": len(data), "version": doc.version})
        filename = re.sub(r"[^A-Za-z0-9_-]+", "-", doc.title).strip("-")[:80] or "document"
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{filename}.pdf"', "Cache-Control": "no-store"})
