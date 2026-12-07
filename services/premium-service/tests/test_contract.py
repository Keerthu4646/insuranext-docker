"""Contract test: implementation must match the committed OpenAPI spec (specs/openapi.yaml)."""

from pathlib import Path

from insurance_common.testing import assert_matches_contract

SPEC = Path(__file__).resolve().parents[1] / "specs" / "openapi.yaml"


def test_openapi_contract_has_no_drift(app):
    assert_matches_contract(app, str(SPEC))


def test_every_operation_declares_auth_or_is_public(app):
    """Guardian: every non-public operation must be protected by the bearer scheme."""
    public = {"/auth/register", "/auth/login", "/auth/refresh", "/auth/logout", "/auth/.well-known/jwks.json"}
    for path, ops in app.openapi()["paths"].items():
        for method, op in ops.items():
            if path in public:
                continue
            assert op.get("security"), f"{method.upper()} {path} has no security requirement"
