"""Logging setup with a redaction filter.

PRD §15: "Avoid logging access tokens, credentials, or sensitive user data."
Every log record passes through RedactSecretsFilter before it is written, so even a careless
`logger.info(f"headers={request.headers}")` cannot leak a bearer token or password.
"""

import logging
import re

_PATTERNS = [
    # Authorization: Bearer eyJ...
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9\-_\.=]+"), r"\1[REDACTED]"),
    # "password": "...", password=..., "access_token": "...", api_key=...
    (
        re.compile(r"(?i)([\"']?(?:password|access_token|token|api_key|secret)[\"']?\s*[:=]\s*)"
                   r"([\"']?)[^\"',\s}]+\2"),
        r"\1\2[REDACTED]\2",
    ),
    # Groq keys (gsk_...) and OpenAI-style keys (sk-...)
    (re.compile(r"gsk_[A-Za-z0-9]{16,}"), "[REDACTED]"),
    (re.compile(r"sk-[A-Za-z0-9_\-]{16,}"), "[REDACTED]"),
]


def redact(text: str) -> str:
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text


class RedactSecretsFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(record.getMessage())
        record.args = None
        return True


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    handler.addFilter(RedactSecretsFilter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level.upper())
