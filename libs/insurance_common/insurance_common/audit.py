"""Audit trail (governance BR-GOV-1). Domain actions are written to the service's audit_log table
in the same transaction as the change; every mutating HTTP request is also logged by middleware."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .context import request_id_var
from .logging import redact
from .security import ROLE_ADMIN, Principal, require_roles

if TYPE_CHECKING:
    from .service import ServiceContext

log = logging.getLogger("audit")

SYSTEM_ACTOR = "system"


def record_audit(
    session: Session,
    ctx: ServiceContext,
    actor: Principal | str | None,
    action: str,
    resource_type: str,
    resource_id: str | None,
    outcome: str = "SUCCESS",
    details: dict[str, Any] | None = None,
) -> None:
    if isinstance(actor, Principal):
        actor_id, roles = actor.user_id, ",".join(sorted(actor.roles))
    else:
        actor_id, roles = actor or SYSTEM_ACTOR, ""
    safe_details = redact(details) if details else None
    session.add(
        ctx.infra.AuditLog(
            actor_id=actor_id,
            actor_roles=roles,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            outcome=outcome,
            request_id=request_id_var.get(),
            details=safe_details,
        )
    )
    log.info("audit %s %s/%s %s", action, resource_type, resource_id, outcome, extra={"data": {"actor": actor_id, "details": safe_details}})


def audit_router(prefix: str) -> APIRouter:
    """Admin-only read access to this service's audit log: GET {prefix}/audit-log."""
    router = APIRouter(prefix=prefix, tags=["governance"])

    @router.get("/audit-log", summary="List audit entries (admin)")
    def list_audit(
        request: Request,
        action: str | None = None,
        resource_id: str | None = None,
        limit: int = Query(100, ge=1, le=500),
        _: Principal = Depends(require_roles(ROLE_ADMIN)),
    ) -> list[dict[str, Any]]:
        ctx = request.app.state.ctx
        A = ctx.infra.AuditLog
        with ctx.db.session() as s:
            q = select(A).order_by(A.id.desc()).limit(limit)
            if action:
                q = q.where(A.action == action)
            if resource_id:
                q = q.where(A.resource_id == resource_id)
            return [
                {
                    "id": r.id,
                    "occurred_at": r.occurred_at.isoformat(),
                    "actor_id": r.actor_id,
                    "actor_roles": r.actor_roles,
                    "action": r.action,
                    "resource_type": r.resource_type,
                    "resource_id": r.resource_id,
                    "outcome": r.outcome,
                    "request_id": r.request_id,
                    "details": r.details,
                }
                for r in s.scalars(q)
            ]

    return router
