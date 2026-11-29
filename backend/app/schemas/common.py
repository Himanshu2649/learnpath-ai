"""Small reusable schema pieces and normalizers shared by several endpoint groups."""

from typing import Annotated
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


# Strict request base: unknown fields are an error and strings are trimmed.
class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
TopicName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Minutes = Annotated[int, Field(ge=0, le=1440)]  # one day is the most anyone can study


def dedupe_casefold(items: list[str]) -> list[str]:
    """Drop blanks and case-insensitive duplicates, keeping the first spelling and the order."""
    seen: set[str] = set()
    result = []
    for item in items:
        key = item.strip().casefold()
        if key and key not in seen:
            seen.add(key)
            result.append(item.strip())
    return result


def safe_http_url(value: str | None) -> str | None:
    """Only http(s) links with a host. Blocks javascript:, data:, file: and similar
    (the frontend renders these as links, so a javascript: URL would be an XSS hole)."""
    if value is None or value == "":
        return None
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Must be an http(s) URL")
    if len(value) > 500:
        raise ValueError("URL is too long (max 500 characters)")
    return value
