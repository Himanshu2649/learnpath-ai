"""Outgoing email (Phase 4). Only a MOCK sender exists today: EMAIL_PROVIDER=console keeps the
last messages in memory (tests read them) and, in development only, logs them so a developer can
click the reset link. A real provider (e.g. Resend) is a later, approved change: it must
implement `send()` and be selected here; nothing else changes.

Never log a message body outside development: a reset link is a credential."""

import asyncio
import logging
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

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


_console = ConsoleEmailSender()


def get_email_sender() -> EmailSender | None:
    """FastAPI dependency: the configured sender, or None when email isn't set up."""
    return _console if get_settings().email_provider == "console" else None


def console_outbox() -> deque[EmailMessage]:
    return _console.outbox
