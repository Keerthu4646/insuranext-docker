"""Acceptance criteria AC-DOC-8..15: Azure Blob storage, embeddings, /documents/ask (docs/specs/document-service.md)."""

from conftest import POLICY, publish

from app.assistant import validate_citations
from app.chunking import split_text
from app.embedding import HashingEmbedder

OTHER_POLICY = {**POLICY, "id": "77777777-7777-7777-7777-777777777777", "customer_id": "cust-2", "policy_number": "POL-HEALTH-2026-99999999", "end_date": "2030-01-01"}


def ask(client, headers, question, **kw):
    return client.post("/documents/ask", json={"question": question, **kw}, headers=headers)


# ------------------------------------------------------------------ storage
def test_ac_doc_8_documents_are_stored_in_blob_with_metadata(ai_app, ai_client, customer, blob):
    publish(ai_app, "policy.activated", POLICY)
    doc = ai_client.get("/documents", params={"doc_type": "POLICY_SCHEDULE"}, headers=customer).json()[0]
    full = ai_client.get(f"/documents/{doc['id']}", headers=customer).json()
    path = full["storage_path"]
    assert path == f"insuranext/cust-1/POLICY_SCHEDULE/{doc['id']}/v1.md"
    assert blob.blobs[path]["metadata"]["checksum"] == full["checksum"]
    assert blob.blobs[path.replace(".md", ".json")]["data"]["sections"][0]["id"] == "summary"
    assert "public/PRODUCT_TERMS" in " ".join(blob.blobs)  # product terms stored too


def test_ac_doc_9_markdown_is_served_from_blob(ai_app, ai_client, customer, blob):
    publish(ai_app, "policy.activated", POLICY)
    doc = ai_client.get("/documents", params={"doc_type": "POLICY_SCHEDULE"}, headers=customer).json()[0]
    path = ai_client.get(f"/documents/{doc['id']}", headers=customer).json()["storage_path"]
    blob.blobs[path]["data"] = "FROM BLOB"
    assert ai_client.get(f"/documents/{doc['id']}/markdown", headers=customer).text == "FROM BLOB"


def test_ac_doc_10_blob_outage_never_loses_a_document_and_reindex_uploads_it(ai_app, ai_client, customer, admin, blob):
    blob.fail = True
    publish(ai_app, "policy.activated", POLICY)
    doc = ai_client.get("/documents", params={"doc_type": "POLICY_SCHEDULE"}, headers=customer).json()[0]
    assert ai_client.get(f"/documents/{doc['id']}", headers=customer).json()["storage_path"] is None
    assert ai_client.get(f"/documents/{doc['id']}/markdown", headers=customer).text.startswith("---")  # database copy
    blob.fail = False
    r = ai_client.post("/documents/reindex", json={}, headers=admin).json()
    assert r["documents_uploaded"] >= 1 and r["documents_missing_in_store"] == 0
    assert ai_client.get(f"/documents/{doc['id']}", headers=customer).json()["storage_path"]


# ------------------------------------------------------------------ embeddings / reindex
def test_ac_doc_11_failed_embeddings_are_pending_then_reindexed(ai_app, ai_client, customer, admin):
    emb = ai_app.state.ctx.extras["embedder"]
    original = emb.embed_many
    emb.embed_many = lambda texts: (_ for _ in ()).throw(ConnectionError("embedding API down"))
    publish(ai_app, "policy.activated", POLICY)  # document still created
    emb.embed_many = original
    assert ai_client.get("/documents", params={"doc_type": "POLICY_SCHEDULE"}, headers=customer).json()
    assert ai_client.post("/documents/reindex", json={}, headers=customer).status_code == 403
    r = ai_client.post("/documents/reindex", json={}, headers=admin).json()
    assert r["chunks_reembedded"] == 8 and r["chunks_pending"] == 0
    hits = ai_client.post("/documents/search", json={"query": "period of insurance start end date"}, headers=customer).json()["hits"]
    assert any(h["doc_type"] == "POLICY_SCHEDULE" for h in hits)


def test_ac_doc_12_vectors_from_different_models_are_never_compared(ai_app, ai_client, customer, admin):
    publish(ai_app, "policy.activated", POLICY)
    ai_app.state.ctx.extras["embedder"] = HashingEmbedder(256)  # simulate switching model
    assert ai_client.post("/documents/search", json={"query": "period of insurance"}, headers=customer).json()["hits"] == []
    r = ai_client.post("/documents/reindex", json={}, headers=admin).json()
    assert r["embedding_model"] == "hashing-256" and r["chunks_pending"] == 0
    assert ai_client.post("/documents/search", json={"query": "period of insurance"}, headers=customer).json()["hits"]


# ------------------------------------------------------------------ generation
def test_ac_doc_13_answer_is_grounded_and_cited(ai_app, ai_client, customer, chat):
    publish(ai_app, "policy.activated", POLICY)
    r = ask(ai_client, customer, "When does my health cover end?")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "answered" and body["grounded"] is True and body["model"] == "gpt-test"
    assert body["answer"] == "Your cover ends on 4 Dec 2027 [1]."
    assert body["citations"][0]["n"] == 1 and body["citations"][0]["document_id"]
    system, user = chat.calls[0]
    assert "Use ONLY the numbered sources" in system and "Question: When does my health cover end?" in user
    assert user.count("\n[") >= 1 and "[1]" in user


def test_ac_doc_14_other_customers_documents_never_reach_the_model(ai_app, ai_client, customer, chat):
    publish(ai_app, "policy.activated", POLICY)
    publish(ai_app, "policy.activated", OTHER_POLICY)
    ask(ai_client, customer, "What is my policy number and when does it end?")
    _, user = chat.calls[0]
    assert "POL-HEALTH-2026-99999999" not in user and "2030" not in user


def test_ac_doc_15_no_relevant_sources_means_no_model_call(ai_app, ai_client, customer, chat):
    r = ask(ai_client, customer, "zzqx blorf wibble")
    assert r.json()["status"] == "no_answer" and "couldn't find" in r.json()["answer"] and chat.calls == []


def test_invalid_citations_are_removed_and_uncited_answers_flagged(ai_app, ai_client, customer, chat):
    publish(ai_app, "policy.activated", POLICY)
    chat.reply = "Your cover ends in 2027 [1][9]."
    body = ask(ai_client, customer, "When does my cover end?").json()
    assert body["answer"] == "Your cover ends in 2027 [1]." and [c["n"] for c in body["citations"]] == [1]
    chat.reply = "Probably next year."
    body = ask(ai_client, customer, "When does my cover end?").json()
    assert body["status"] == "answered" and body["grounded"] is False


def test_model_says_not_found(ai_app, ai_client, customer, chat):
    publish(ai_app, "policy.activated", POLICY)
    chat.reply = "I couldn't find this in your documents."
    assert ask(ai_client, customer, "Does my policy cover space travel?").json()["status"] == "no_answer"


def test_model_outage_returns_502(ai_app, ai_client, customer, chat):
    publish(ai_app, "policy.activated", POLICY)
    chat.fail = True
    r = ask(ai_client, customer, "When does my cover end?")
    assert r.status_code == 502 and r.json()["code"] == "assistant_unavailable"


def test_extractive_answer_without_a_model(client, app, customer):
    publish(app, "policy.activated", POLICY)
    body = ask(client, customer, "waiting period for pre-existing conditions").json()
    assert body["status"] == "extractive" and body["model"] is None and body["answer"].endswith("[1]")
    assert client.get("/documents/rag-status", headers=customer).json() == {
        "embedding_model": "hashing-512",
        "answer_model": None,
        "document_store": "database",
        "answers": "extractive",
    }


def test_ask_is_audited_without_question_text(ai_app, ai_client, customer, admin):
    publish(ai_app, "policy.activated", POLICY)
    ask(ai_client, customer, "When does my cover end?")
    entry = ai_client.get("/documents/audit-log", params={"action": "document.ask"}, headers=admin).json()[0]
    assert entry["details"]["status"] == "answered" and entry["details"]["question_chars"] == len("When does my cover end?")
    assert "When does my cover end" not in str(entry)


def test_ask_validation(ai_client, customer):
    assert ai_client.post("/documents/ask", json={"question": "hi"}, headers=customer).status_code == 422
    assert ai_client.post("/documents/ask", json={"question": "valid question", "prompt": "x"}, headers=customer).status_code == 422
    assert ai_client.post("/documents/ask", json={"question": "valid question"}).status_code == 401


# ------------------------------------------------------------------ units
def test_validate_citations_unit():
    assert validate_citations("A [1] B [3] C [2]", 2) == ("A [1] B  C [2]", [1, 2])


def test_chunking_keeps_short_sections_and_splits_long_ones():
    assert split_text("short text", 1200, 150) == ["short text"]
    long = " ".join(f"Sentence number {i} explains a rule of the policy." for i in range(80))
    parts = split_text(long, 400, 60)
    assert len(parts) > 5 and all(len(p) <= 400 for p in parts)


def test_auto_reindex_reembeds_vectors_from_another_model(app, client):
    import time

    from sqlalchemy import select

    from app.domain import auto_reindex
    from app.models import Chunk

    ctx = app.state.ctx
    with ctx.db.session() as s:
        for c in s.scalars(select(Chunk)):
            c.embedding_model = "old-model"
    ctx.settings.environment = "dev"  # the hook is off in tests by default
    try:
        auto_reindex(ctx)
        for _ in range(50):
            with ctx.db.session() as s:
                if not s.scalars(select(Chunk).where(Chunk.embedding_model == "old-model")).first():
                    break
            time.sleep(0.05)
        with ctx.db.session() as s:
            assert s.scalars(select(Chunk).where(Chunk.embedding_model == "old-model")).first() is None
    finally:
        ctx.settings.environment = "test"
