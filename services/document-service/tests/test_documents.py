"""Acceptance criteria AC-DOC-* (docs/specs/document-service.md)."""

import hashlib
import json

from conftest import POLICY, publish

from app.doc_templates import SECTION_IDS, TEMPLATE_VERSION
from insurance_common.events import relay_outbox


def test_ac_doc_1_activation_generates_structured_schedule(client, app, customer):
    publish(app, "policy.activated", POLICY)
    docs = client.get("/documents", params={"doc_type": "POLICY_SCHEDULE"}, headers=customer).json()
    assert len(docs) == 1
    d = client.get(f"/documents/{docs[0]['id']}", headers=customer).json()
    assert [s["id"] for s in d["sections"]] == SECTION_IDS["POLICY_SCHEDULE"]
    assert d["meta"]["policy_id"] == POLICY["id"] and d["meta"]["template_version"] == TEMPLATE_VERSION
    expected = hashlib.sha256(json.dumps({"meta": d["meta"], "sections": d["sections"]}, sort_keys=True).encode()).hexdigest()
    assert d["checksum"] == expected
    md = client.get(f"/documents/{d['id']}/markdown", headers=customer).text
    assert md.startswith("---\n") and "doc_type: POLICY_SCHEDULE" in md and "{#premium}" in md and "POL-HEALTH-2026-00001234" in md
    relay_outbox(app.state.ctx)
    assert any(e.event_type == "document.generated" for e in app.state.ctx.bus.published)


def test_ac_doc_2_all_generated_types_are_consistent(client, app, underwriter):
    quote = {
        **{
            k: POLICY[k]
            for k in ("customer_id", "product", "sum_insured", "term_years", "payment_frequency", "insured", "motor", "premium_breakdown", "installment_amount")
        },
        "id": "44444444-4444-4444-4444-444444444444",
        "valid_until": "2026-12-31",
    }
    publish(app, "quote.created", quote)
    publish(app, "policy.approved", {**POLICY, "status": "APPROVED"})
    publish(app, "policy.rejected", {**POLICY, "id": "55555555-5555-5555-5555-555555555555", "status": "REJECTED", "decision_reason": "High BMI"})
    publish(app, "policy.activated", POLICY)
    publish(
        app,
        "payment.completed",
        {
            "id": "66666666-6666-6666-6666-666666666666",
            "policy_id": POLICY["id"],
            "customer_id": "cust-1",
            "amount": "17257.50",
            "currency": "INR",
            "method_masked": "card ****4242",
            "provider_ref": "mock_1",
            "paid_at": "2026-12-01T10:00:00+00:00",
        },
    )
    docs = client.get("/documents", headers=underwriter).json()
    by_type = {}
    for d in docs:
        by_type.setdefault(d["doc_type"], []).append(d)
    assert {"QUOTE", "NOTICE", "POLICY_SCHEDULE", "RECEIPT", "PRODUCT_TERMS"} == set(by_type)
    for d in docs:
        full = client.get(f"/documents/{d['id']}", headers=underwriter).json()
        assert [s["id"] for s in full["sections"]] == SECTION_IDS[d["doc_type"]]
    receipt = client.get(f"/documents/{by_type['RECEIPT'][0]['id']}", headers=underwriter).json()
    assert "POL-HEALTH-2026-00001234" in receipt["sections"][2]["content"]


def test_ac_doc_3_search_enforces_ownership(client, app, customer, other):
    publish(app, "policy.activated", POLICY)
    mine = client.post("/documents/search", json={"query": "policy schedule start date end date"}, headers=customer).json()
    assert any(h["doc_type"] == "POLICY_SCHEDULE" for h in mine["hits"])
    theirs = client.post("/documents/search", json={"query": "policy schedule start date end date POL-HEALTH"}, headers=other).json()
    assert all(h["doc_type"] == "PRODUCT_TERMS" for h in theirs["hits"])
    doc_id = (
        mine["hits"][0]["document_id"]
        if mine["hits"][0]["doc_type"] != "PRODUCT_TERMS"
        else next(h["document_id"] for h in mine["hits"] if h["doc_type"] == "POLICY_SCHEDULE")
    )
    assert client.get(f"/documents/{doc_id}", headers=other).status_code == 404


def test_ac_doc_4_search_returns_relevant_section_with_citation(client, customer):
    r = client.post(
        "/documents/search", json={"query": "What is the waiting period for pre-existing conditions?", "filters": {"product": "HEALTH"}}, headers=customer
    ).json()
    top = r["hits"][0]
    assert top["doc_type"] == "PRODUCT_TERMS" and top["section_id"] == "waiting_periods"
    assert set(top["citation"]) == {"document_id", "section_id", "doc_type", "template_version", "version", "checksum"}


def test_ac_doc_5_motor_claim_question(client, customer):
    r = client.post("/documents/search", json={"query": "how do I report an accident claim for my car", "top_k": 3}, headers=customer).json()
    assert r["hits"][0]["product"] == "MOTOR" and r["hits"][0]["section_id"] in ("claims", "claim_documents")


def test_ac_doc_6_rag_context_bundle(client, customer):
    r = client.post("/documents/rag-context", json={"query": "life insurance suicide exclusion", "top_k": 2}, headers=customer).json()
    assert r["context"].startswith("[1] (PRODUCT_TERMS") and len(r["citations"]) == 2 and "Cite passages" in r["instructions"]


def test_ac_doc_7_duplicate_event_does_not_duplicate_document(client, app, customer):
    env = publish(app, "policy.activated", POLICY)
    assert app.state.ctx.consumer.handle(env) is False
    assert len(client.get("/documents", params={"doc_type": "POLICY_SCHEDULE"}, headers=customer).json()) == 1


def test_unauthenticated_rejected(client):
    assert client.post("/documents/search", json={"query": "anything"}).status_code == 401


def test_ac_doc_9_richer_terms_and_old_versions_retired(client, app, customer):
    from sqlalchemy import select

    from app import domain
    from app.models import Chunk, Document

    terms = [d for d in client.get("/documents", params={"doc_type": "PRODUCT_TERMS"}, headers=customer).json()]
    assert len(terms) == 3 and all(d["template_version"] == TEMPLATE_VERSION for d in terms)
    health = client.get(f"/documents/{next(d['id'] for d in terms if d['product'] == 'HEALTH')}", headers=customer).json()
    assert [s["id"] for s in health["sections"]] == SECTION_IDS["PRODUCT_TERMS"]
    assert "Grievance Officer" in next(s["content"] for s in health["sections"] if s["id"] == "grievance")

    # an older wording that is still stored must not be listed or searchable
    ctx = app.state.ctx
    with ctx.db.session() as s:
        old = s.scalars(select(Document).where(Document.doc_type == "PRODUCT_TERMS")).first()
        title, sections = old.title, old.sections
        copy = domain.store_document(s, ctx, doc_type="PRODUCT_TERMS", title=title, sections=sections, customer_id=None, product="LIFE", notify=False)
        copy.template_version = "1.0"
        copy_id = copy.id
    with ctx.db.session() as s:
        assert domain.retire_old_product_terms(s) > 0
    with ctx.db.session() as s:
        assert s.scalars(select(Chunk).where(Chunk.document_id == copy_id)).first() is None
    assert copy_id not in {d["id"] for d in client.get("/documents", headers=customer).json()}
