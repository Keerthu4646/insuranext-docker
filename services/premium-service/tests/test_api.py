"""Acceptance criteria AC-PRM-* (docs/specs/premium-service.md)."""

from app.rules import SEED_RULESET_V1
from insurance_common.events import relay_outbox

CALC = {"product": "HEALTH", "sum_insured": "500000", "term_years": 1, "payment_frequency": "ANNUAL", "insured": {"date_of_birth": "1995-01-01", "smoker": False}}


def test_ac_prm_1_calculate_returns_breakdown_with_version(client, customer):
    r = client.post("/premium/calculate", json=CALC, headers=customer)
    assert r.status_code == 200
    b = r.json()["breakdown"]
    assert b["rule_set_version"] == 1 and b["currency"] == "INR"
    assert b["gross_annual_premium"] == "8850.00"  # 7500 net + 18% GST
    assert r.json()["calculation_id"]


def test_ac_prm_2_unauthenticated_rejected(client):
    assert client.post("/premium/calculate", json=CALC).status_code == 401


def test_ac_prm_3_ineligible_returns_422_with_rule(client, customer):
    r = client.post("/premium/calculate", json={**CALC, "sum_insured": "1"}, headers=customer)
    assert r.status_code == 422 and r.json()["rule"] == "BR-PRM-4"


def test_ac_prm_4_customers_cannot_manage_rule_sets(client, customer):
    assert client.get("/premium/rule-sets", headers=customer).status_code == 403
    assert client.post("/premium/rule-sets", json={"config": SEED_RULESET_V1}, headers=customer).status_code == 403


def test_ac_prm_5_maker_checker_and_activation(client, app, admin_a, admin_b, customer):
    cfg = {**SEED_RULESET_V1, "tax_rate": "0.12"}
    v = client.post("/premium/rule-sets", json={"config": cfg, "notes": "GST change"}, headers=admin_a).json()["version"]
    assert v == 2
    denied = client.post(f"/premium/rule-sets/{v}/activate", headers=admin_a)
    assert denied.status_code == 403 and denied.json()["code"] == "maker_checker"
    ok = client.post(f"/premium/rule-sets/{v}/activate", headers=admin_b)
    assert ok.status_code == 200 and ok.json()["status"] == "ACTIVE"
    sets = {r["version"]: r["status"] for r in client.get("/premium/rule-sets", headers=admin_a).json()}
    assert sets == {1: "RETIRED", 2: "ACTIVE"}
    calc = client.post("/premium/calculate", json=CALC, headers=customer).json()["breakdown"]
    assert calc["rule_set_version"] == 2 and calc["tax_amount"] == "900.00"
    relay_outbox(app.state.ctx)
    assert any(e.event_type == "premium.ruleset.activated" for e in app.state.ctx.bus.published)
    audit = client.get("/premium/audit-log", headers=admin_a).json()
    assert {"ruleset.create", "ruleset.activate"} <= {a["action"] for a in audit}
    assert any(a["outcome"] == "DENIED" for a in audit)


def test_ac_prm_6_active_rule_sets_are_immutable(client, admin_a):
    r = client.put("/premium/rule-sets/1", json={"config": SEED_RULESET_V1}, headers=admin_a)
    assert r.status_code == 409


def test_ac_prm_7_invalid_config_rejected(client, admin_a):
    cfg = {**SEED_RULESET_V1, "tax_rate": "7"}
    assert client.post("/premium/rule-sets", json={"config": cfg}, headers=admin_a).status_code == 422


def test_products_endpoint_lists_limits(client, customer):
    r = client.get("/premium/products", headers=customer).json()
    assert {p["product"] for p in r} == {"HEALTH", "MOTOR", "LIFE"}
    motor = next(p for p in r if p["product"] == "MOTOR")
    assert "no_claim_bonus" in motor["risk_factors"]
