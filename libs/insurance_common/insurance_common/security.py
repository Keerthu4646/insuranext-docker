"""JWT (RS256) verification and role-based access control dependencies."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .context import actor_var
from .errors import Forbidden, Unauthorized

ROLE_CUSTOMER = "customer"
ROLE_UNDERWRITER = "underwriter"
ROLE_ADMIN = "admin"
STAFF_ROLES = (ROLE_UNDERWRITER, ROLE_ADMIN)
ALL_ROLES = (ROLE_CUSTOMER, ROLE_UNDERWRITER, ROLE_ADMIN)


@dataclass(frozen=True)
class Principal:
    user_id: str
    email: str | None
    roles: frozenset[str]
    tenant: str
    token: str

    def has_any(self, *roles: str) -> bool:
        return bool(self.roles.intersection(roles))

    @property
    def is_staff(self) -> bool:
        return self.has_any(*STAFF_ROLES)


class TokenVerifier:
    def __init__(
        self,
        *,
        issuer: str,
        audience: str,
        tenant: str,
        public_key_pem: str | None = None,
        jwks_url: str | None = None,
    ) -> None:
        if not public_key_pem and not jwks_url:
            raise ValueError("Either JWT_PUBLIC_KEY or AUTH_JWKS_URL must be configured")
        self.issuer, self.audience, self.tenant = issuer, audience, tenant
        self._public_key = public_key_pem
        self._jwks = jwt.PyJWKClient(jwks_url, cache_keys=True, lifespan=300) if jwks_url and not public_key_pem else None

    def _key_for(self, token: str):
        if self._public_key:
            return self._public_key
        assert self._jwks is not None
        return self._jwks.get_signing_key_from_jwt(token).key

    def verify(self, token: str) -> Principal:
        try:
            claims = jwt.decode(
                token,
                self._key_for(token),
                algorithms=["RS256"],
                audience=self.audience,
                issuer=self.issuer,
                options={"require": ["exp", "iat", "sub", "iss", "aud"]},
            )
        except jwt.ExpiredSignatureError as e:
            raise Unauthorized("Token expired", code="token_expired") from e
        except (jwt.InvalidTokenError, jwt.PyJWKClientError) as e:
            raise Unauthorized("Invalid token", code="invalid_token") from e
        if claims.get("typ") != "access":
            raise Unauthorized("Not an access token", code="invalid_token")
        if claims.get("tenant") != self.tenant:
            raise Unauthorized("Token issued for another tenant", code="invalid_tenant")
        return Principal(
            user_id=str(claims["sub"]),
            email=claims.get("email"),
            roles=frozenset(claims.get("roles", [])),
            tenant=claims["tenant"],
            token=token,
        )


_bearer = HTTPBearer(auto_error=False)


async def get_principal(request: Request, creds: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> Principal:
    if creds is None or creds.scheme.lower() != "bearer":
        raise Unauthorized("Missing bearer token")
    # Runs on the event loop so the actor context var propagates to the (threadpool) endpoint and logs.
    principal = request.app.state.ctx.verifier.verify(creds.credentials)
    request.state.principal = principal
    actor_var.set(principal.user_id)
    return principal


def require_roles(*roles: str) -> Callable[..., Principal]:
    async def _dep(principal: Principal = Depends(get_principal)) -> Principal:
        if not principal.has_any(*roles):
            raise Forbidden(f"Requires one of roles: {', '.join(roles)}")
        return principal

    return _dep
