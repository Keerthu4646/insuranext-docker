"""Delivery channel adapters (open question Q5)."""

from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

from insurance_common.logging import mask_value

log = logging.getLogger("delivery")


class ConsoleEmail:
    def send(self, to: str, subject: str, body: str) -> None:
        log.info("EMAIL to=%s subject=%s", mask_value(to), subject)


class ConsoleSms:
    def send(self, to: str, body: str) -> None:
        log.info("SMS to=%s len=%s", mask_value(to), len(body))


class SmtpEmail:
    def __init__(self, host: str, port: int, username: str | None, password: str | None, sender: str) -> None:
        self.host, self.port, self.username, self.password, self.sender = host, port, username, password, sender

    def send(self, to: str, subject: str, body: str) -> None:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = self.sender, to, subject
        msg.set_content(body)
        with smtplib.SMTP(self.host, self.port, timeout=10) as smtp:
            smtp.starttls()
            if self.username:
                smtp.login(self.username, self.password or "")
            smtp.send_message(msg)


def build_email(settings):
    if settings.notification_email_provider == "smtp" and settings.smtp_host:
        return SmtpEmail(settings.smtp_host, settings.smtp_port, settings.smtp_username, settings.smtp_password, settings.smtp_from)
    return ConsoleEmail()


def build_sms(settings):
    return ConsoleSms()
