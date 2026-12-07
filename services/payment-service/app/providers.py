"""Payment provider adapter. Only tokens/VPAs ever reach this layer (BR-PAY-4)."""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol


@dataclass(frozen=True)
class ProviderResult:
    success: bool
    provider_ref: str | None
    failure_reason: str | None = None


class PaymentProvider(Protocol):
    name: str

    def charge(self, amount: Decimal, currency: str, method: str, instrument: str, reference: str) -> ProviderResult: ...
    def refund(self, provider_ref: str, amount: Decimal) -> ProviderResult: ...


class MockPaymentProvider:
    """Deterministic sandbox: card tokens starting `tok_fail` and VPAs at `@fail` are declined."""

    name = "mock"

    def charge(self, amount: Decimal, currency: str, method: str, instrument: str, reference: str) -> ProviderResult:
        if instrument.startswith("tok_fail") or instrument.endswith("@fail"):
            return ProviderResult(False, None, "Declined by issuer")
        return ProviderResult(True, f"mock_{secrets.token_hex(8)}")

    def refund(self, provider_ref: str, amount: Decimal) -> ProviderResult:
        return ProviderResult(True, f"mock_rf_{secrets.token_hex(8)}")


def build_provider(name: str) -> PaymentProvider:
    if name == "mock":
        return MockPaymentProvider()
    raise ValueError(f"Unknown payment provider {name!r}")
