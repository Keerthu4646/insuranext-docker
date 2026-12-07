from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from insurance_common.audit import record_audit
from insurance_common.db import utcnow
from insurance_common.errors import BusinessRuleViolation, NotFound
from insurance_common.security import ROLE_ADMIN, ROLE_CUSTOMER, Principal, require_roles

from . import domain
from .models import Contact, Notification, Template

router = APIRouter(prefix="/notifications", tags=["notifications"])
Channel = Literal["IN_APP", "EMAIL", "SMS"]


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    customer_id: str
    channel: Channel
    template_key: str
    subject: str
    body: str
    status: Literal["SENT", "FAILED", "SKIPPED"]
    status_detail: str | None
    sent_by: str
    created_at: datetime
    read_at: datetime | None


class TemplateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subject: str = Field(min_length=3, max_length=200)
    body: str = Field(min_length=3, max_length=5000)
    sms_body: str | None = Field(default=None, max_length=320)
    channels: list[Channel] = Field(min_length=1)
    is_active: bool = True


class TemplateOut(TemplateIn):
    model_config = ConfigDict(from_attributes=True)
    key: str
    updated_by: str
    updated_at: datetime


class BroadcastRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    audience: Literal["ALL", "SELECTED"]
    customer_ids: list[str] = Field(default_factory=list, max_length=1000)
    channels: list[Channel] = Field(default_factory=lambda: ["IN_APP"], min_length=1)
    subject: str = Field(min_length=3, max_length=200)
    body: str = Field(min_length=3, max_length=5000)

    @model_validator(mode="after")
    def _targets(self) -> "BroadcastRequest":
        if self.audience == "SELECTED" and not self.customer_ids:
            raise ValueError("customer_ids required when audience is SELECTED")
        return self


class BroadcastResult(BaseModel):
    recipients: int
    notifications_created: int


@router.get("/me", response_model=list[NotificationOut], summary="My in-app inbox")
def inbox(request: Request, unread_only: bool = False, p: Principal = Depends(require_roles(ROLE_CUSTOMER))) -> list[NotificationOut]:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        q = select(Notification).where(Notification.customer_id == p.user_id, Notification.channel == "IN_APP").order_by(Notification.created_at.desc()).limit(200)
        if unread_only:
            q = q.where(Notification.read_at.is_(None))
        return [NotificationOut.model_validate(n) for n in s.scalars(q)]


@router.post("/me/{notification_id}/read", response_model=NotificationOut, summary="Mark as read")
def mark_read(notification_id: str, request: Request, p: Principal = Depends(require_roles(ROLE_CUSTOMER))) -> NotificationOut:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        n = s.get(Notification, notification_id)
        if n is None or n.customer_id != p.user_id:
            raise NotFound("Notification not found")
        n.read_at = n.read_at or utcnow()
        return NotificationOut.model_validate(n)


@router.get("", response_model=list[NotificationOut], summary="All notifications (admin)")
def list_all(
    request: Request,
    customer_id: str | None = None,
    channel: Channel | None = None,
    template_key: str | None = None,
    limit: int = Query(200, ge=1, le=1000),
    _: Principal = Depends(require_roles(ROLE_ADMIN)),
) -> list[NotificationOut]:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        q = select(Notification).order_by(Notification.created_at.desc()).limit(limit)
        if customer_id:
            q = q.where(Notification.customer_id == customer_id)
        if channel:
            q = q.where(Notification.channel == channel)
        if template_key:
            q = q.where(Notification.template_key == template_key)
        return [NotificationOut.model_validate(n) for n in s.scalars(q)]


@router.post("/send", status_code=status.HTTP_201_CREATED, response_model=BroadcastResult, summary="Send / broadcast a notification (admin)")
def send(body: BroadcastRequest, request: Request, p: Principal = Depends(require_roles(ROLE_ADMIN))) -> BroadcastResult:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        targets = list(s.scalars(select(Contact.customer_id))) if body.audience == "ALL" else list(dict.fromkeys(body.customer_ids))
        if not targets:
            raise BusinessRuleViolation("No recipients", rule="BR-NOT-3", code="no_recipients")
        created = 0
        for cid in targets:
            created += len(domain.deliver(s, ctx, cid, "broadcast", {"subject": body.subject, "body": body.body}, sent_by=p.user_id, channels=body.channels))
        record_audit(
            s,
            ctx,
            p,
            "notification.broadcast",
            "notification",
            None,  # BR-NOT-3
            details={"audience": body.audience, "recipients": len(targets), "channels": body.channels, "subject": body.subject},
        )
        return BroadcastResult(recipients=len(targets), notifications_created=created)


@router.get("/templates", response_model=list[TemplateOut], summary="List templates (admin)")
def list_templates(request: Request, _: Principal = Depends(require_roles(ROLE_ADMIN))) -> list[TemplateOut]:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        return [TemplateOut.model_validate(t) for t in s.scalars(select(Template).order_by(Template.key))]


@router.put("/templates/{key}", response_model=TemplateOut, summary="Create or update a template (admin)")
def upsert_template(key: str, body: TemplateIn, request: Request, p: Principal = Depends(require_roles(ROLE_ADMIN))) -> TemplateOut:
    ctx = request.app.state.ctx
    if not key.replace(".", "").replace("_", "").isalnum() or len(key) > 60:
        raise BusinessRuleViolation("Invalid template key", code="invalid_key")
    with ctx.db.session() as s:
        t = s.get(Template, key) or Template(key=key)
        t.subject, t.body, t.sms_body, t.channels, t.is_active, t.updated_by = body.subject, body.body, body.sms_body, body.channels, body.is_active, p.user_id
        t.updated_at = utcnow()
        s.merge(t)
        s.flush()
        record_audit(s, ctx, p, "template.upsert", "template", key)
        return TemplateOut.model_validate(s.get(Template, key))
