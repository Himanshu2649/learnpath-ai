"""Schemas for your account's data (GET /api/me/export, DELETE /api/me)."""

from pydantic import BaseModel, ConfigDict, Field


class DeleteAccountRequest(BaseModel):
    # Like LoginRequest: the password is checked against the stored hash, never stored.
    model_config = ConfigDict(extra="forbid")

    password: str = Field(min_length=1, max_length=128)
