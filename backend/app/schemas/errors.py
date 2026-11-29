"""The error format every endpoint uses (see app/core/errors.py), as an OpenAPI schema."""

from typing import Any

from pydantic import BaseModel, Field


class ErrorBody(BaseModel):
    code: str = Field(examples=["not_found"])
    message: str = Field(examples=["Course not found"])
    details: Any = Field(default=None, description="Extra context: validation problems, IDs…")


class ErrorResponse(BaseModel):
    error: ErrorBody
