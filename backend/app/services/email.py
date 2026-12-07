"""Outgoing email (Phase 4). Two senders:

- EMAIL_PROVIDER=console: MOCK. Keeps the last messages in memory (tests read them) and, in
  development only, logs them so a developer can click the reset link.
- EMAIL_PROVIDER=resend: real delivery through Resend's HTTP API (POST /emails). Retries only
  429 and 5xx, with backoff, under one Idempotency-Key so a retry can never send twice.

Never log a message body, recipient or link outside development: a reset link is a credential.
Sending runs as a background task after the response, so a failure is logged, never raised."""

import asyncio
import logging
import uuid
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

import httpx

from app.core.config import get_settings

log = logging.getLogger("app.email")


@dataclass(frozen=True)
class EmailMessage:
    to: str
    subject: str
    text: str


class EmailSender(Protocol):
    name: str

    async def send(self, message: EmailMessage) -> None: ...


class ConsoleEmailSender:
    """Mock delivery: nothing leaves the machine."""

    name = "console"

    def __init__(self) -> None:
        self.outbox: deque[EmailMessage] = deque(maxlen=50)

    async def send(self, message: EmailMessage) -> None:
        self.outbox.append(message)
        settings = get_settings()
        if settings.mock_email_dir:
            await asyncio.to_thread(_write_mail_drop, Path(settings.mock_email_dir), message)
        if settings.environment == "development":
            log.warning("MOCK EMAIL (not sent) to=%s subject=%s\n%s", message.to,
                        message.subject, message.text)
        else:
            log.info("mock email queued subject=%s", message.subject)


def _write_mail_drop(folder: Path, message: EmailMessage) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{datetime.now(UTC):%Y%m%dT%H%M%S%f}.txt"
    (folder / name).write_text(
        f"To: {message.to}\nSubject: {message.subject}\n\n{message.text}\n", "utf-8")


RESEND_URL = "https://api.resend.com/emails"
RETRY_DELAYS = (1.0, 2.0, 4.0)      # Resend's guidance: back off on 429 / 5xx, same key


class ResendEmailSender:
    """Real delivery through Resend. Plain text only (no tracking pixels or links rewritten)."""

    name = "resend"

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None,
                 sleep=asyncio.sleep) -> None:
        self._transport = transport
        self._sleep = sleep

    async def send(self, message: EmailMessage) -> None:
        settings = get_settings()
        key = settings.resend_api_key.get_secret_value() if settings.resend_api_key else ""
        headers = {"Authorization": f"Bearer {key}", "Idempotency-Key": str(uuid.uuid4()),
                   "User-Agent": "learnpath-ai-backend"}
        payload = {"from": settings.email_from, "to": [message.to],
                   "subject": message.subject, "text": message.text}
        async with httpx.AsyncClient(timeout=settings.email_timeout_seconds,
                                     transport=self._transport) as client:
            for attempt, delay in enumerate((*RETRY_DELAYS, None), start=1):
                try:
                    response = await client.post(RESEND_URL, json=payload, headers=headers)
                except httpx.HTTPError as exc:
                    outcome = f"network error {type(exc).__name__}"
                else:
                    if response.status_code < 300:
                        log.info("email sent provider=resend subject=%s attempt=%d",
                                 message.subject, attempt)
                        return
                    outcome = f"HTTP {response.status_code} {_error_name(response)}"
                    if response.status_code != 429 and response.status_code < 500:
                        break                       # 4xx: retrying can't help (key, domain…)
                if delay is None:
                    break
                await self._sleep(delay)
        log.error("email NOT sent provider=resend subject=%s after %d attempt(s): %s",
                  message.subject, attempt, outcome)


def _error_name(response: httpx.Response) -> str:
    """Resend's error name only (e.g. validation_error); never the whole body."""
    try:
        name = response.json().get("name")
    except ValueError:
        return ""
    return name if isinstance(name, str) and name.replace("_", "").isalnum() else ""


_console = ConsoleEmailSender()
_resend = ResendEmailSender()


def get_email_sender() -> EmailSender | None:
    """FastAPI dependency: the configured sender, or None when email isn't set up."""
    provider = get_settings().email_provider
    return _console if provider == "console" else _resend if provider == "resend" else None


def console_outbox() -> deque[EmailMessage]:
    return _console.outbox
