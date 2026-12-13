"""Outgoing email. With SMTP_HOST unset, messages are written to the log (handy for a single-owner server)."""
from __future__ import annotations

import asyncio
import logging
import smtplib
from email.message import EmailMessage

from .config import Settings

log = logging.getLogger("bot_inbox.mail")


class Mailer:
    def __init__(self, settings: Settings):
        self.s = settings
        self.outbox: list[dict] = []  # last messages, kept for tests and the log backend

    async def send(self, to: str, subject: str, body: str) -> None:
        self.outbox.append({"to": to, "subject": subject, "body": body})
        del self.outbox[:-50]
        if not self.s.smtp_host:
            log.warning("email (no SMTP configured) to=%s subject=%r\n%s", to, subject, body)
            return
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = self.s.smtp_from, to, subject
        msg.set_content(body)
        try:
            await asyncio.to_thread(self._send_sync, msg)
        except (OSError, smtplib.SMTPException):
            log.exception("could not send email to %s", to)

    def _send_sync(self, msg: EmailMessage) -> None:
        with smtplib.SMTP(self.s.smtp_host, self.s.smtp_port, timeout=15) as smtp:
            if self.s.smtp_starttls:
                smtp.starttls()
            if self.s.smtp_user:
                smtp.login(self.s.smtp_user, self.s.smtp_password)
            smtp.send_message(msg)
