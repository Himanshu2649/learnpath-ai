"""Schemas for Shishpal chat (Phase 1, docs/shishpal.md)."""

import datetime as dt
import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ChatSend(BaseModel):
    # No whitespace stripping inside the message (code indentation matters); the route trims ends.
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=8000,
                         description="Your message (the server limit is CHAT_MAX_INPUT_CHARS)")
    conversation_id: uuid.UUID | None = Field(
        default=None, description="Continue this conversation; omit to start a new one")
    lesson_id: uuid.UUID | None = Field(
        default=None, description="The lesson you have open, so Shishpal can use it as context")


class ChatRetry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lesson_id: uuid.UUID | None = None


class ChatMessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    role: Literal["user", "assistant"]
    content: str
    source: Literal["ai", "fallback"] | None = Field(
        description="Assistant replies only: ai, or fallback (the offline helper, not AI)")
    model: str | None
    fallback_reason: str | None = Field(
        description="Why the AI wasn't used: ai_not_configured, daily_limit, busy, timeout, "
                    "rate_limited, auth_failed, unreachable, empty, truncated, …")
    created_at: dt.datetime


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    created_at: dt.datetime
    updated_at: dt.datetime


class ConversationDetail(ConversationOut):
    messages: list[ChatMessageOut]


class ChatReply(BaseModel):
    conversation: ConversationOut
    message: ChatMessageOut = Field(description="Your stored message")
    reply: ChatMessageOut = Field(description="Shishpal's answer")
