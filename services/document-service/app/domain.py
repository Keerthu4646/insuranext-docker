"""Document generation, storage, indexing and retrieval (BR-DOC-1..8).

Ingestion pipeline (runs inside the event handler that creates the document):
    template -> document row (source of truth) -> Azure Blob copy -> chunks -> embeddings
External failures (Blob, embedding API) never lose a document: the row is saved, the chunk is marked
`pending`, and POST /documents/reindex completes the work later.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from insurance_common.db import utcnow
from insurance_common.events import EventEnvelope, emit_event
from insurance_common.security import Principal
from insurance_common.service import ServiceContext

from . import doc_templates as T  # noqa: N812
from .chunking import split_text
from .embedding import cosine
from .models import Chunk, Document, PolicyRef
from .storage import blob_path

log = logging.getLogger("documents")
PENDING = "pending"


def _checksum(meta: dict, sections: list[dict]) -> str:
    return hashlib.sha256(json.dumps({"meta": meta, "sections": sections}, sort_keys=True, default=str).encode()).hexdigest()


def render_markdown(meta: dict, title: str, sections: list[dict], checksum: str) -> str:
    fm = "\n".join(f"{k}: {json.dumps(v) if not isinstance(v, str) else v}" for k, v in {**meta, "checksum": checksum}.items())
    body = "\n\n".join(f"## {i}. {s['title']} {{#{s['id']}}}\n\n{s['content']}" for i, s in enumerate(sections, 1))
    return f"---\n{fm}\n---\n\n# {title}\n\n{body}\n"


def store_document(
    s: Session,
    ctx: ServiceContext,
    *,
    doc_type: str,
    title: str,
    sections: list[dict],
    customer_id: str | None,
    policy_id: str | None = None,
    quote_id: str | None = None,
    product: str | None = None,
    source_event_id: str | None = None,
    notify: bool = True,
) -> Document:
    expected = T.SECTION_IDS[doc_type]
    assert [x["id"] for x in sections] == expected, f"{doc_type} sections must be {expected}"  # BR-DOC-2 structural guardian
    prior = (
        s.scalar(
            select(func.max(Document.version)).where(
                Document.doc_type == doc_type, Document.policy_id == policy_id if policy_id else Document.quote_id == quote_id, Document.product == product
            )
        )
        if (policy_id or quote_id)
        else None
    )
    doc = Document(
        doc_type=doc_type,
        template_version=T.TEMPLATE_VERSION,
        version=(prior or 0) + 1,
        customer_id=customer_id,
        policy_id=policy_id,
        quote_id=quote_id,
        product=product,
        title=title,
        sections=sections,
        source_event_id=source_event_id,
        markdown="",
        checksum="",
        meta={},
    )
    s.add(doc)
    s.flush()
    meta = {
        "document_id": doc.id,
        "doc_type": doc_type,
        "schema_version": doc.schema_version,
        "template_version": T.TEMPLATE_VERSION,
        "version": doc.version,
        "tenant": ctx.settings.tenant_id,
        "product": product,
        "customer_id": customer_id,
        "policy_id": policy_id,
        "quote_id": quote_id,
        "generated_at": utcnow().isoformat(),
        "language": "en-IN",
    }
    doc.meta = meta
    doc.checksum = _checksum(meta, sections)
    doc.markdown = render_markdown(meta, title, sections, doc.checksum)
    upload_document(ctx, doc)
    index_document(s, ctx, doc)
    if notify and customer_id:
        emit_event(s, ctx, "document.generated", {"document_id": doc.id, "doc_type": doc_type, "customer_id": customer_id, "policy_id": policy_id, "title": title})
    return doc


def upload_document(ctx: ServiceContext, doc: Document) -> None:
    """Copy the document to Azure Blob Storage (no-op for the database-only store)."""
    store = ctx.extras["store"]
    if store.name == "database":
        return
    path = blob_path(ctx.settings.tenant_id, doc.customer_id, doc.doc_type, doc.id, doc.version)
    structured = {"meta": doc.meta, "title": doc.title, "sections": doc.sections, "checksum": doc.checksum}
    metadata = {
        "doc_type": doc.doc_type,
        "document_id": doc.id,
        "version": doc.version,
        "template_version": doc.template_version,
        "checksum": doc.checksum,
        "product": doc.product,
        "policy_id": doc.policy_id,
    }
    try:
        doc.storage_path = store.save(path, doc.markdown, structured, metadata)
    except Exception:
        log.exception("blob upload failed for %s; POST /documents/reindex will retry", doc.id)


def index_document(s: Session, ctx: ServiceContext, doc: Document) -> None:
    """Split sections into chunks and embed them (one batched embedding call per document)."""
    st = ctx.settings
    pieces: list[tuple[dict, int, str]] = []
    for sec in doc.sections:
        for i, part in enumerate(split_text(sec["content"], st.chunk_max_chars, st.chunk_overlap_chars)):
            # Each chunk carries its title context so it is self-describing when retrieved alone.
            pieces.append((sec, i, f"{doc.title} — {sec['title']}: {part}"))
    embedder = ctx.extras["embedder"]
    try:
        vectors: list[list[float] | None] = list(embedder.embed_many([t for _, _, t in pieces]))
        model = embedder.name
    except Exception:
        log.exception("embedding failed for %s; chunks marked pending", doc.id)
        vectors, model = [None] * len(pieces), PENDING
    for (sec, i, text), vec in zip(pieces, vectors, strict=True):
        s.add(
            Chunk(
                document_id=doc.id,
                section_id=sec["id"],
                section_title=sec["title"],
                chunk_index=i,
                text=text,
                embedding=vec,
                embedding_model=model,
                doc_type=doc.doc_type,
                product=doc.product,
                customer_id=doc.customer_id,
                policy_id=doc.policy_id,
            )
        )


def reindex(ctx: ServiceContext, *, reembed: bool = True, upload_missing: bool = True, batch: int = 64) -> dict[str, Any]:
    """Re-embed chunks produced by another (or a failed) embedder and upload documents missing from Blob."""
    embedder, store = ctx.extras["embedder"], ctx.extras["store"]
    seed_product_terms(ctx)
    reembedded = uploaded = 0
    if reembed:
        while True:
            with ctx.db.session() as s:
                rows = list(s.scalars(select(Chunk).where(Chunk.embedding_model != embedder.name).limit(batch)))
                if not rows:
                    break
                vectors = embedder.embed_many([c.text for c in rows])  # raises -> caller gets 502, progress so far is kept
                for c, v in zip(rows, vectors, strict=True):
                    c.embedding, c.embedding_model = v, embedder.name
                reembedded += len(rows)
    if upload_missing and store.name != "database":
        with ctx.db.session() as s:
            for doc in s.scalars(select(Document).where(Document.storage_path.is_(None))):
                upload_document(ctx, doc)
                uploaded += 1 if doc.storage_path else 0
    with ctx.db.session() as s:
        pending = s.scalar(select(func.count()).select_from(Chunk).where(Chunk.embedding_model != embedder.name)) or 0
        missing = s.scalar(select(func.count()).select_from(Document).where(Document.storage_path.is_(None))) if store.name != "database" else 0
    return {
        "embedding_model": embedder.name,
        "document_store": store.name,
        "chunks_reembedded": reembedded,
        "documents_uploaded": uploaded,
        "chunks_pending": pending,
        "documents_missing_in_store": missing or 0,
    }


def auto_reindex(ctx: ServiceContext) -> None:
    """Startup hook: after switching embedding model (e.g. turning on Azure AI Foundry), old vectors can't be
    compared with new ones (BR-DOC-6). Re-embed them in the background so search keeps working without a manual
    POST /documents/reindex. Failures are logged; the admin endpoint remains the fallback."""
    if not ctx.settings.auto_reindex or ctx.settings.environment == "test":
        return
    embedder = ctx.extras["embedder"]
    with ctx.db.session() as s:
        stale = s.scalar(select(func.count()).select_from(Chunk).where(Chunk.embedding_model != embedder.name)) or 0
    if not stale:
        return

    def run() -> None:
        try:
            log.info("auto-reindex: %d chunk(s) were embedded with another model; re-embedding with %s", stale, embedder.name)
            log.info("auto-reindex finished: %s", reindex(ctx, reembed=True, upload_missing=True))
        except Exception:
            log.exception("auto-reindex failed; run POST /documents/reindex as admin")

    threading.Thread(target=run, name="auto-reindex", daemon=True).start()


def ensure_store(ctx: ServiceContext) -> None:
    try:
        ctx.extras["store"].ensure_ready()
    except Exception:
        log.exception("document store not ready; uploads will be retried by /documents/reindex")


def seed_product_terms(ctx: ServiceContext) -> None:
    with ctx.db.session() as s:
        for product in T.PRODUCT_TERMS:
            exists = s.scalar(
                select(Document.id).where(Document.doc_type == "PRODUCT_TERMS", Document.product == product, Document.template_version == T.TEMPLATE_VERSION)
            )
            if not exists:
                title, sections = T.terms_doc(product)
                store_document(s, ctx, doc_type="PRODUCT_TERMS", title=title, sections=sections, customer_id=None, product=product, notify=False)
        retire_old_product_terms(s)


def retire_old_product_terms(s: Session) -> int:
    """Older product-terms versions stay stored for audit, but are removed from the search index so answers
    always cite the current wording (BR-DOC-9)."""
    old_ids = select(Document.id).where(Document.doc_type == "PRODUCT_TERMS", Document.template_version != T.TEMPLATE_VERSION)
    removed = 0
    for chunk in s.scalars(select(Chunk).where(Chunk.document_id.in_(old_ids))):
        s.delete(chunk)
        removed += 1
    if removed:
        log.info("retired %d chunks of superseded product terms", removed)
    return removed


def can_read(p: Principal, doc_customer_id: str | None) -> bool:
    return doc_customer_id is None or p.is_staff or doc_customer_id == p.user_id  # BR-DOC-3


def search(s: Session, ctx: ServiceContext, p: Principal, query: str, top_k: int, filters: dict[str, Any], min_score: float = 0.0) -> list[dict[str, Any]]:
    embedder = ctx.extras["embedder"]
    # Only compare vectors made by the same embedding model (BR-DOC-6).
    stmt = select(Chunk, Document).join(Document, Document.id == Chunk.document_id).where(Chunk.embedding_model == embedder.name)
    if not p.is_staff:  # BR-DOC-3 enforced in the query itself, not post-filtered
        stmt = stmt.where(or_(Chunk.customer_id == p.user_id, Chunk.customer_id.is_(None)))
    for field in ("doc_type", "product", "policy_id"):
        if filters.get(field):
            stmt = stmt.where(getattr(Chunk, field) == filters[field])
    q = embedder.embed(query)
    scored = [(cosine(q, c.embedding), c, d) for c, d in s.execute(stmt.limit(20000)).all() if c.embedding]
    scored.sort(key=lambda x: x[0], reverse=True)
    hits: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for score, c, d in scored:
        if len(hits) >= top_k or score <= max(min_score, 0.0):
            break
        if (d.id, c.section_id) in seen:  # one hit per section; best-scoring chunk wins
            continue
        seen.add((d.id, c.section_id))
        hits.append(
            {
                "document_id": d.id,
                "doc_type": d.doc_type,
                "title": d.title,
                "product": d.product,
                "policy_id": d.policy_id,
                "customer_id": d.customer_id,  # used by the record-access guardrail before any model call
                "section_id": c.section_id,
                "section_title": c.section_title,
                "text": c.text,
                "score": round(score, 4),
                "citation": {
                    "document_id": d.id,
                    "section_id": c.section_id,
                    "doc_type": d.doc_type,
                    "template_version": d.template_version,
                    "version": d.version,
                    "checksum": d.checksum,
                },  # BR-DOC-4
            }
        )
    return hits


# ------------------------------------------------------------------ event handlers


def _ref(s: Session, p: dict) -> None:
    r = s.get(PolicyRef, p["id"]) or PolicyRef(policy_id=p["id"], customer_id=p["customer_id"], product=p["product"])
    r.policy_number = p.get("policy_number") or r.policy_number
    r.insured_name = (p.get("insured") or {}).get("full_name")
    s.merge(r)


def on_quote(env: EventEnvelope, s: Session, ctx: ServiceContext) -> None:
    q = env.payload
    title, sections = T.quote_doc(q, ctx.settings)
    store_document(
        s, ctx, doc_type="QUOTE", title=title, sections=sections, customer_id=q["customer_id"], quote_id=q["id"], product=q["product"], source_event_id=env.event_id
    )


def on_decision(env: EventEnvelope, s: Session, ctx: ServiceContext) -> None:
    p = env.payload
    _ref(s, p)
    title, sections = T.notice_doc(p, env.event_type == "policy.approved", ctx.settings)
    store_document(
        s, ctx, doc_type="NOTICE", title=title, sections=sections, customer_id=p["customer_id"], policy_id=p["id"], product=p["product"], source_event_id=env.event_id
    )


def on_activated(env: EventEnvelope, s: Session, ctx: ServiceContext) -> None:
    p = env.payload
    _ref(s, p)
    title, sections = T.schedule_doc(p, ctx.settings)
    store_document(
        s,
        ctx,
        doc_type="POLICY_SCHEDULE",
        title=title,
        sections=sections,
        customer_id=p["customer_id"],
        policy_id=p["id"],
        product=p["product"],
        source_event_id=env.event_id,
    )


def on_payment(env: EventEnvelope, s: Session, ctx: ServiceContext) -> None:
    pay = env.payload
    ref = s.get(PolicyRef, pay["policy_id"])
    title, sections = T.receipt_doc(pay, {"policy_number": ref.policy_number, "product": ref.product} if ref else None, ctx.settings)
    store_document(
        s,
        ctx,
        doc_type="RECEIPT",
        title=title,
        sections=sections,
        customer_id=pay["customer_id"],
        policy_id=pay["policy_id"],
        product=ref.product if ref else None,
        source_event_id=env.event_id,
    )


HANDLERS = {
    "quote.created": on_quote,
    "policy.submitted": lambda env, s, ctx: _ref(s, env.payload),
    "policy.approved": on_decision,
    "policy.rejected": on_decision,
    "policy.activated": on_activated,
    "payment.completed": on_payment,
}


def owned_hits(hits: list[dict], p: Principal) -> tuple[list[dict], int]:
    """Record-access guardrail (BR-AI-3), defence in depth on top of the SQL ownership filter: only public
    documents and the caller's own documents may reach a model for a customer. Returns (kept, blocked)."""
    if p.is_staff:
        return hits, 0
    kept = [h for h in hits if h.get("customer_id") in (None, p.user_id)]
    return kept, len(hits) - len(kept)
