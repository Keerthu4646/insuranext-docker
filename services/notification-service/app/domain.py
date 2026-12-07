"""Rendering, delivery and event handlers (BR-NOT-1..3)."""

from __future__ import annotations

import logging
from string import Template as StrTemplate
from typing import Any

from sqlalchemy.orm import Session

from insurance_common.events import EventEnvelope
from insurance_common.service import ServiceContext

from .models import Contact, Notification, Template
from .templates import DEFAULT_TEMPLATES

log = logging.getLogger("notification")


def render(text: str, variables: dict[str, Any]) -> str:
    # BR-NOT-2: unknown placeholders are left untouched, never raise.
    return StrTemplate(text).safe_substitute({k: ("" if v is None else str(v)) for k, v in variables.items()})


def deliver(
    s: Session,
    ctx: ServiceContext,
    customer_id: str,
    template_key: str,
    variables: dict[str, Any],
    *,
    event_id: str | None = None,
    sent_by: str = "system",
    channels: list[str] | None = None,
) -> list[Notification]:
    tpl = s.get(Template, template_key)
    if tpl is None or not tpl.is_active:
        log.info("template %s inactive/missing – skipping", template_key)
        return []
    contact = s.get(Contact, customer_id)
    variables = {"full_name": (contact.full_name if contact and contact.full_name else "Customer"), **variables}
    subject, body = render(tpl.subject, variables), render(tpl.body, variables)
    out = []
    for channel in channels or tpl.channels:
        status, detail = "SENT", None
        try:
            if channel == "EMAIL":
                if contact and contact.email:
                    ctx.extras["email"].send(contact.email, subject, body)
                else:
                    status, detail = "SKIPPED", "no email on file"
            elif channel == "SMS":
                if contact and contact.phone:
                    ctx.extras["sms"].send(contact.phone, render(tpl.sms_body or tpl.body, variables))
                else:
                    status, detail = "SKIPPED", "no phone on file"
        except Exception as e:  # delivery failures are recorded, never crash the consumer
            log.exception("delivery failed")
            status, detail = "FAILED", type(e).__name__
        n = Notification(
            customer_id=customer_id,
            channel=channel,
            template_key=template_key,
            subject=subject,
            body=body,
            status=status,
            status_detail=detail,
            event_id=event_id,
            sent_by=sent_by,
        )
        s.add(n)
        out.append(n)
    return out


def seed_templates(ctx: ServiceContext) -> None:
    with ctx.db.session() as s:
        for key, t in DEFAULT_TEMPLATES.items():
            if s.get(Template, key) is None:
                s.add(Template(key=key, subject=t["subject"], body=t["body"], sms_body=t.get("sms_body"), channels=t["channels"]))


# ------------------------------------------------------------------ handlers


def on_customer(env: EventEnvelope, s: Session, ctx: ServiceContext) -> None:
    p = env.payload
    c = s.get(Contact, p["customer_id"]) or Contact(customer_id=p["customer_id"])
    c.email, c.phone, c.full_name = p.get("email"), p.get("phone"), p.get("full_name")
    s.merge(c)


def on_lifecycle(env: EventEnvelope, s: Session, ctx: ServiceContext) -> None:
    p = env.payload
    variables = dict(p)
    variables["policy_id"] = p.get("policy_id") or p.get("id")
    if env.event_type.startswith("policy."):
        variables["policy_id"] = p["id"]
    deliver(s, ctx, p["customer_id"], env.event_type, variables, event_id=env.event_id)


def on_document(env: EventEnvelope, s: Session, ctx: ServiceContext) -> None:
    p = env.payload
    if p.get("customer_id"):
        deliver(s, ctx, p["customer_id"], "document.generated", p, event_id=env.event_id)


HANDLERS = {
    "customer.created": on_customer,
    "customer.updated": on_customer,
    **dict.fromkeys(
        (
            "policy.submitted",
            "policy.approved",
            "policy.rejected",
            "policy.activated",
            "policy.cancelled",
            "payment.completed",
            "payment.failed",
            "payment.refunded",
            "claim.submitted",
            "claim.info_requested",
            "claim.approved",
            "claim.rejected",
            "claim.withdrawn",
        ),
        on_lifecycle,
    ),
    "document.generated": on_document,
}
