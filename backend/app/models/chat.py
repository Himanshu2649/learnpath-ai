import uuid

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Timestamps, UUIDPrimaryKey, enum_column
from app.models.enums import ChatRole, ChatSource, values


class ChatConversation(UUIDPrimaryKey, Timestamps, Base):
    """A Shishpal conversation (Phase 1). Belongs to one user; nobody else can read it.

    Kept until the learner deletes it, deletes all conversations, or deletes the account
    (ON DELETE CASCADE). Each learner keeps at most CHAT_MAX_CONVERSATIONS: starting another
    removes the least recently used one (documented in docs/shishpal.md and the privacy notice).
    """

    __tablename__ = "chat_conversations"
    __table_args__ = (sa.Index("ix_chat_conversations_user_updated", "user_id", "updated_at"),)

    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(sa.String(120))


class ChatMessage(UUIDPrimaryKey, Timestamps, Base):
    """One message in a Shishpal conversation. `source`/`model` say how a reply was made."""

    __tablename__ = "chat_messages"
    __table_args__ = (
        sa.Index("ix_chat_messages_conversation_created", "conversation_id", "created_at"),
    )

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("chat_conversations.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(enum_column(*values(ChatRole), name="chat_role"))
    content: Mapped[str] = mapped_column(sa.Text)
    source: Mapped[str | None] = mapped_column(
        enum_column(*values(ChatSource), name="chat_source"), nullable=True)
    model: Mapped[str | None] = mapped_column(sa.String(120))
    # Why the AI wasn't used (timeout, rate_limited, ...): a short safe code, never provider text.
    fallback_reason: Mapped[str | None] = mapped_column(sa.String(40))
