"""Authentication domain logic (BR-AUTH-1..5)."""

from __future__ import annotations

import hashlib
import logging
import secrets
import time
import uuid
from datetime import timedelta

import bcrypt
import jwt
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from insurance_common.audit import record_audit
from insurance_common.db import aware, utcnow
from insurance_common.errors import Conflict, NotFound, Unauthorized
from insurance_common.events import emit_event
from insurance_common.security import Principal
from insurance_common.service import ServiceContext

from .models import RefreshToken, User
from .schemas import TokenPair

log = logging.getLogger("auth")

# Constant-time dummy hash so unknown emails take as long as wrong passwords (no user enumeration).
_DUMMY_HASH = bcrypt.hashpw(b"dummy-password-1A", bcrypt.gensalt(rounds=12)).decode()


def hash_password(pw: str, rounds: int = 12) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt(rounds=rounds)).decode()


def verify_password(pw: str, hashed: str) -> bool:
    return bcrypt.checkpw(pw.encode(), hashed.encode())


def _sha256(v: str) -> str:
    return hashlib.sha256(v.encode()).hexdigest()


def create_user(s: Session, ctx: ServiceContext, email: str, password: str, roles: list[str], actor: Principal | str | None) -> User:
    email = email.lower()
    if s.scalar(select(User).where(User.email == email)):
        raise Conflict("Email already registered", code="email_taken")
    user = User(email=email, password_hash=hash_password(password, ctx.settings.bcrypt_rounds), roles=sorted(set(roles)))
    s.add(user)
    s.flush()
    emit_event(s, ctx, "user.registered", {"user_id": user.id, "email": user.email, "roles": user.roles})
    record_audit(s, ctx, actor or user.id, "user.create", "user", user.id, details={"roles": user.roles})
    return user


def issue_tokens(s: Session, ctx: ServiceContext, user: User) -> TokenPair:
    settings = ctx.settings
    keys = ctx.extras["keys"]
    now = int(time.time())
    claims = {
        "sub": user.id,
        "email": user.email,
        "roles": user.roles,
        "tenant": settings.tenant_id,
        "typ": "access",
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": now,
        "exp": now + settings.access_token_ttl_seconds,
        "jti": str(uuid.uuid4()),
    }
    access = jwt.encode(claims, keys.private_pem, algorithm="RS256", headers={"kid": keys.kid})
    refresh = secrets.token_urlsafe(48)
    s.add(RefreshToken(user_id=user.id, token_hash=_sha256(refresh), expires_at=utcnow() + timedelta(days=settings.refresh_token_ttl_days)))
    return TokenPair(access_token=access, refresh_token=refresh, expires_in=settings.access_token_ttl_seconds, roles=user.roles)


def login(s: Session, ctx: ServiceContext, email: str, password: str) -> TokenPair:
    settings = ctx.settings
    user = s.scalar(select(User).where(User.email == email.lower()))
    if user is None:
        verify_password(password, _DUMMY_HASH)
        raise Unauthorized("Invalid email or password", code="invalid_credentials")
    now = utcnow()
    if user.locked_until and aware(user.locked_until) > now:
        record_audit(s, ctx, user.id, "auth.login", "user", user.id, outcome="LOCKED")
        raise Unauthorized("Account temporarily locked", code="account_locked")
    if not user.is_active:
        raise Unauthorized("Account disabled", code="account_disabled")
    if not verify_password(password, user.password_hash):
        user.failed_attempts += 1
        if user.failed_attempts >= settings.max_failed_logins:  # BR-AUTH-3
            user.locked_until = now + timedelta(minutes=settings.lockout_minutes)
            user.failed_attempts = 0
        record_audit(s, ctx, user.id, "auth.login", "user", user.id, outcome="FAILURE")
        s.commit()  # persist the counter even though we raise
        raise Unauthorized("Invalid email or password", code="invalid_credentials")
    user.failed_attempts = 0
    user.locked_until = None
    user.last_login_at = now
    record_audit(s, ctx, user.id, "auth.login", "user", user.id)
    return issue_tokens(s, ctx, user)


def refresh(s: Session, ctx: ServiceContext, token: str) -> TokenPair:
    rt = s.scalar(select(RefreshToken).where(RefreshToken.token_hash == _sha256(token)))
    if rt is None:
        raise Unauthorized("Invalid refresh token", code="invalid_token")
    if rt.revoked_at is not None:
        # Reuse of a rotated token => likely theft: revoke the whole family (BR-AUTH-4).
        s.execute(update(RefreshToken).where(RefreshToken.user_id == rt.user_id, RefreshToken.revoked_at.is_(None)).values(revoked_at=utcnow()))
        record_audit(s, ctx, rt.user_id, "auth.refresh_reuse", "user", rt.user_id, outcome="FAILURE")
        s.commit()
        raise Unauthorized("Refresh token reuse detected", code="token_reuse")
    if aware(rt.expires_at) < utcnow():
        raise Unauthorized("Refresh token expired", code="token_expired")
    user = s.get(User, rt.user_id)
    if user is None or not user.is_active:
        raise Unauthorized("Account disabled", code="account_disabled")
    rt.revoked_at = utcnow()
    return issue_tokens(s, ctx, user)


def logout(s: Session, ctx: ServiceContext, token: str) -> None:
    rt = s.scalar(select(RefreshToken).where(RefreshToken.token_hash == _sha256(token)))
    if rt and rt.revoked_at is None:
        rt.revoked_at = utcnow()
        record_audit(s, ctx, rt.user_id, "auth.logout", "user", rt.user_id)


def get_user(s: Session, user_id: str) -> User:
    user = s.get(User, user_id)
    if user is None:
        raise NotFound("User not found")
    return user


def bootstrap_admin(ctx: ServiceContext) -> None:
    """BR-AUTH-5: create the first admin from env on first start only."""
    st = ctx.settings
    if not (st.bootstrap_admin_email and st.bootstrap_admin_password):
        return
    with ctx.db.session() as s:
        if s.scalar(select(User).where(User.email == st.bootstrap_admin_email.lower())):
            return
        create_user(s, ctx, st.bootstrap_admin_email, st.bootstrap_admin_password, ["admin"], "bootstrap")
        log.info("bootstrap admin created")
