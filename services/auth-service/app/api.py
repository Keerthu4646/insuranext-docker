from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy import select

from insurance_common.audit import record_audit
from insurance_common.security import ROLE_ADMIN, Principal, get_principal, require_roles

from . import domain
from .models import User
from .schemas import (
    CreateStaffRequest,
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    TokenPair,
    UpdateUserRequest,
    UserOut,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _ctx(request: Request):
    return request.app.state.ctx


@router.get("/.well-known/jwks.json", summary="Public signing keys (JWKS)")
def jwks(request: Request) -> dict:
    return _ctx(request).extras["keys"].jwks()


@router.post("/register", status_code=status.HTTP_201_CREATED, response_model=UserOut, summary="Self-register a customer")
def register(body: RegisterRequest, request: Request) -> User:
    ctx = _ctx(request)
    with ctx.db.session() as s:
        return domain.create_user(s, ctx, body.email, body.password, ["customer"], None)  # BR-AUTH-1


@router.post("/login", response_model=TokenPair, summary="Exchange credentials for tokens")
def login(body: LoginRequest, request: Request) -> TokenPair:
    ctx = _ctx(request)
    with ctx.db.session() as s:
        return domain.login(s, ctx, body.email, body.password)


@router.post("/refresh", response_model=TokenPair, summary="Rotate refresh token")
def refresh(body: RefreshRequest, request: Request) -> TokenPair:
    ctx = _ctx(request)
    with ctx.db.session() as s:
        return domain.refresh(s, ctx, body.refresh_token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, summary="Revoke refresh token")
def logout(body: RefreshRequest, request: Request) -> Response:
    ctx = _ctx(request)
    with ctx.db.session() as s:
        domain.logout(s, ctx, body.refresh_token)
    return Response(status_code=204)


@router.get("/me", response_model=UserOut, summary="Current user")
def me(request: Request, principal: Principal = Depends(get_principal)) -> User:
    ctx = _ctx(request)
    with ctx.db.session() as s:
        return domain.get_user(s, principal.user_id)


@router.post("/users", status_code=status.HTTP_201_CREATED, response_model=UserOut, summary="Create staff or customer user (admin)")
def create_staff(body: CreateStaffRequest, request: Request, principal: Principal = Depends(require_roles(ROLE_ADMIN))) -> User:
    ctx = _ctx(request)
    with ctx.db.session() as s:
        return domain.create_user(s, ctx, body.email, body.password, list(body.roles), principal)


@router.get("/users", response_model=list[UserOut], summary="List users (admin)")
def list_users(request: Request, role: str | None = None, _: Principal = Depends(require_roles(ROLE_ADMIN))) -> list[User]:
    ctx = _ctx(request)
    with ctx.db.session() as s:
        users = list(s.scalars(select(User).order_by(User.created_at.desc()).limit(500)))
        return [u for u in users if role is None or role in u.roles]


@router.patch("/users/{user_id}", response_model=UserOut, summary="Update user status/roles (admin)")
def update_user(user_id: str, body: UpdateUserRequest, request: Request, principal: Principal = Depends(require_roles(ROLE_ADMIN))) -> User:
    ctx = _ctx(request)
    with ctx.db.session() as s:
        user = domain.get_user(s, user_id)
        changes = body.model_dump(exclude_none=True)
        if "roles" in changes:
            user.roles = sorted(set(changes["roles"]))
        if "is_active" in changes:
            user.is_active = changes["is_active"]
        record_audit(s, ctx, principal, "user.update", "user", user.id, details=changes)
        return user
