"""Acceptance criteria AC-DOC-16..21: document summary (BR-DOC-10) and PDF download (BR-DOC-11)."""

from conftest import POLICY, publish

from app.summary import parse

AI_SUMMARY = """This is your Health Shield policy schedule; cover runs from 2026-12-05 to 2027-12-04 [1].
- Your sum insured is INR 500,000.00 [3].
- Pay INR 17,257.50 once a year to keep cover [6].
- This point has no source.
- The insurer is InsuraNext Ltd. [99]
- Your premium includes 18% GST [5]."""


def schedule_id(client, app, headers):
    publish(app, "policy.activated", POLICY)
    return client.get("/documents", params={"doc_type": "POLICY_SCHEDULE"}, headers=headers).json()[0]["id"]


def test_ac_doc_16_ai_summary_cites_sections_and_drops_uncited_points(ai_app, ai_client, customer, chat):
    chat.reply = AI_SUMMARY
    doc_id = schedule_id(ai_client, ai_app, customer)
    r = ai_client.post(f"/documents/{doc_id}/summary", headers=customer)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "ai" and body["model"] == "gpt-test" and not body["cached"]
    assert body["headline"].startswith("This is your Health Shield policy schedule")
    assert len(body["points"]) == 3  # uncited point and the invalid [99] citation are removed by the guardian
    assert all("[" in p for p in body["points"])
    assert [s["section_id"] for s in body["sections"]] == ["summary", "coverage", "premium", "payment"]
    system, user = chat.calls[-1]
    assert "ONLY the numbered sections" in system and "[3] Coverage" in user


def test_ac_doc_17_summary_is_cached_per_document_version(ai_app, ai_client, customer, chat):
    chat.reply = AI_SUMMARY
    doc_id = schedule_id(ai_client, ai_app, customer)
    ai_client.post(f"/documents/{doc_id}/summary", headers=customer)
    calls = len(chat.calls)
    again = ai_client.post(f"/documents/{doc_id}/summary", headers=customer).json()
    assert again["cached"] and len(chat.calls) == calls


def test_ac_doc_18_summary_falls_back_to_extractive(ai_app, ai_client, customer, chat):
    chat.fail = True
    doc_id = schedule_id(ai_client, ai_app, customer)
    body = ai_client.post(f"/documents/{doc_id}/summary", headers=customer).json()
    assert body["status"] == "extractive" and body["model"] is None
    assert body["headline"].startswith("Policy POL-HEALTH-2026-00001234 (Health Shield) is ACTIVE.") and body["headline"].endswith("[1]")
    assert body["points"][0].startswith("Coverage: Product: Health Shield (HEALTH); Sum insured: INR 500,000.00")
    assert not any(p.startswith(("Summary", "Parties", "Contact")) for p in body["points"])
    assert all(len(p) < 260 for p in body["points"])


def test_ac_doc_19_summary_without_llm_and_access_control(app, client, customer, other):
    doc_id = schedule_id(client, app, customer)
    assert client.post(f"/documents/{doc_id}/summary", headers=customer).json()["status"] == "extractive"
    assert client.post(f"/documents/{doc_id}/summary", headers=other).status_code == 404


def test_ac_doc_20_pdf_download(app, client, customer, other):
    doc_id = schedule_id(client, app, customer)
    r = client.get(f"/documents/{doc_id}/pdf", headers=customer)
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF") and len(r.content) > 1500
    assert 'filename="Policy-Schedule-POL-HEALTH-2026-00001234.pdf"' in r.headers["content-disposition"]
    assert client.get(f"/documents/{doc_id}/pdf", headers=other).status_code == 404


def test_ac_doc_21_pdf_for_long_product_terms(client, customer):
    terms = client.get("/documents", params={"doc_type": "PRODUCT_TERMS"}, headers=customer).json()
    for t in terms:
        r = client.get(f"/documents/{t['id']}/pdf", headers=customer)
        assert r.status_code == 200 and r.content.startswith(b"%PDF")


def test_parse_summary_text():
    head, points = parse("Headline [1].\n\n- a [2]\n* b [3]\nignored trailing line")
    assert head == "Headline [1]." and points == ["a [2]", "b [3]"]
