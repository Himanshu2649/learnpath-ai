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
    # Argon2 password hashes, wherever they appear (e.g. a SQL parameter list)
    (re.compile(r"\$argon2[a-z]*\$[^\s'\",)]+"), "[REDACTED]"),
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
        if record.exc_info and not getattr(record, "_redacted_traceback", False):
            # Tracebacks are formatted later from exc_info; pre-format and redact them, so an
            # exception message like "password=..." can't slip through.
            record.exc_text = redact(logging.Formatter().formatException(record.exc_info))
            record._redacted_traceback = True
        return True


_FILTER = RedactSecretsFilter()


def install_redaction() -> None:
    """Attach the filter to every handler that exists, including uvicorn's own and any test
    capture handler. A filter on a *handler* sees every record that handler writes, including
    ones propagated from other loggers."""
    loggers = [logging.getLogger()] + [logging.getLogger(name) for name in
                                       list(logging.root.manager.loggerDict)]
    for logger in loggers:
        for handler in getattr(logger, "handlers", []):
            if _FILTER not in handler.filters:
                handler.addFilter(_FILTER)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level.upper())
    # SQLAlchemy logs every SQL statement *with its parameters* (password hashes, emails, notes)
    # at INFO. Keep it to warnings, whatever LOG_LEVEL says.
    for name in ("sqlalchemy", "sqlalchemy.engine", "sqlalchemy.pool", "aiosqlite"):
        logging.getLogger(name).setLevel(logging.WARNING)
    install_redaction()
