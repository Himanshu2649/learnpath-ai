"""One error format for the whole API (documented in docs/api-contracts.md):

    {"error": {"code": "not_found", "message": "Course not found", "details": null}}

Routes raise `ApiError` (or a subclass); the handlers in main.py turn it into that JSON.
Validation errors from Pydantic are converted to the same shape with code "validation_error".
"""

from typing import Any


class ApiError(Exception):
    status_code = 400
    code = "bad_request"

    def __init__(self, message: str, *, details: Any = None, code: str | None = None):
        super().__init__(message)
        self.message = message
        self.details = details
        if code:
            self.code = code


class Unauthorized(ApiError):
    status_code = 401
    code = "unauthorized"


class Forbidden(ApiError):
    status_code = 403
    code = "forbidden"


class NotFound(ApiError):
    status_code = 404
    code = "not_found"


class Conflict(ApiError):
    status_code = 409
    code = "conflict"


class Unprocessable(ApiError):
    status_code = 422
    code = "validation_error"


class TooManyRequests(ApiError):
    status_code = 429
    code = "rate_limited"


class ServiceUnavailable(ApiError):
    """A feature that needs an external service which isn't configured (e.g. email)."""

    status_code = 503
    code = "service_unavailable"


class GenerationFailed(ApiError):
    """External AI/transcript failure (PRD §12 "Generation failed" state)."""

    status_code = 502
    code = "generation_failed"


def error_body(code: str, message: str, details: Any = None) -> dict:
    return {"error": {"code": code, "message": message, "details": details}}
