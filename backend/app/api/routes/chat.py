"""Shishpal chat (Phase 1). Every route acts only on the current user's own conversations.

    GET    /api/chat/conversations              your conversations, most recent first
    GET    /api/chat/conversations/{id}         one conversation with its messages
    DELETE /api/chat/conversations/{id}         delete one
    DELETE /api/chat/conversations              delete all of yours
    POST   /api/chat/messages                   send a message (new or existing conversation)
    POST   /api/chat/conversations/{id}/retry   ask the AI again after an offline-helper reply

Someone else's conversation answers 404, like every other private item. The AI never changes
data: it only writes text, which the frontend escapes and renders as safe Markdown.
"""

import asyncio
import logging
import math
import unicodedata
import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import delete, func, select

from app.ai.client import AIError, ChatProvider, get_chat_provider
from app.core.config import get_settings
from app.core.deps import CurrentUser, SessionDep
from app.core.errors import Conflict, NotFound, TooManyRequests, Unprocessable
from app.core.rate_limit import limiter
from app.core.time import as_utc, now_utc
from app.models import ChatConversation, ChatMessage, User
from app.models.enums import ChatRole, ChatSource
from app.schemas.chat import (
    ChatMessageOut,
    ChatReply,
    ChatRetry,
    ChatSend,
    ConversationDetail,
    ConversationOut,
)
from app.services import chat_service as chat
from app.services.chat_context import learning_context

router = APIRouter(prefix="/api/chat")
logger = logging.getLogger("learnpath.chat")
ProviderDep = Depends(get_chat_provider)

MAX_REPLY_CHARS = 12_000          # a reply longer than this is cut (output tokens bound it too)
QUEUE_WAIT_SECONDS = 10.0         # waiting for a free AI slot before answering "busy"


# ---------- helpers ----------

async def _own(session, user: User, conversation_id: uuid.UUID) -> ChatConversation:
    conversation = await session.scalar(select(ChatConversation).where(
        ChatConversation.id == conversation_id, ChatConversation.user_id == user.id))
    if conversation is None:
        raise NotFound("Conversation not found", code="conversation_not_found")
    return conversation


async def _messages(session, conversation_id: uuid.UUID) -> list[ChatMessage]:
    return list(await session.scalars(
        select(ChatMessage).where(ChatMessage.conversation_id == conversation_id)
        .order_by(ChatMessage.created_at, ChatMessage.id)))


def _clean(text: str) -> str:
    """Drop control characters (keep newlines and tabs) and cut overly long text."""
    text = "".join(ch for ch in text if ch in "\n\t" or unicodedata.category(ch)[0] != "C")
    return text.strip()[:MAX_REPLY_CHARS]


def _rate_limit(user: User) -> None:
    wait = limiter.hit(f"chat:{user.id}", get_settings().chat_rate_limit_per_minute)
    if wait:
        raise TooManyRequests("You're sending messages quickly. Try again in a moment.",
                              details={"retry_after_seconds": math.ceil(wait)})


async def _prune(session, user: User) -> None:
    """Keep at most CHAT_MAX_CONVERSATIONS: make room by deleting the least recently used."""
    limit = get_settings().chat_max_conversations
    count = await session.scalar(select(func.count()).select_from(ChatConversation)
                                 .where(ChatConversation.user_id == user.id))
    if count >= limit:
        oldest = select(ChatConversation.id).where(ChatConversation.user_id == user.id) \
            .order_by(ChatConversation.updated_at, ChatConversation.id).limit(count - limit + 1)
        await session.execute(delete(ChatConversation).where(
            ChatConversation.id.in_(oldest.scalar_subquery())))


async def _answer(session, user: User, provider: ChatProvider | None,
                  history: list[ChatMessage], text: str,
                  lesson_id: uuid.UUID | None) -> tuple[str, str, str | None, str | None]:
    """(reply text, source, model, fallback_reason). Never raises for AI problems."""
    settings = get_settings()
    context = await learning_context(session, user, lesson_id)
    reason = "ai_not_configured" if provider is None else chat.budget_problem(str(user.id))
    if not reason:
        turns = [(m.role, m.content) for m in history
                 if m.role == ChatRole.USER or m.source == ChatSource.AI]
        messages = chat.build_messages(context, turns, text, settings.chat_history_messages)
        gate = chat.semaphore()
        try:
            await asyncio.wait_for(gate.acquire(), timeout=QUEUE_WAIT_SECONDS)
        except TimeoutError:
            reason = "busy"
        else:
            try:
                result = await provider.complete_chat(messages=messages,
                                                      max_tokens=settings.chat_max_output_tokens)
                reply = _clean(result.text)
                if reply:
                    chat.usage.add("global")
                    chat.usage.add(str(user.id))
                    return reply, ChatSource.AI, result.model, None
                reason = "empty"
            except AIError as exc:
                reason = exc.reason
            finally:
                gate.release()
    logger.info("chat reply source=fallback reason=%s", reason)
    return chat.offline_reply(text, context, reason), ChatSource.FALLBACK, None, reason


async def _store_reply(session, conversation: ChatConversation, after: ChatMessage, reply: tuple
                       ) -> ChatMessage:
    text, source, model, reason = reply
    # Strictly after the question, so ordering by created_at keeps question → answer.
    created = max(now_utc(), as_utc(after.created_at) + timedelta(microseconds=1))
    message = ChatMessage(conversation_id=conversation.id, role=ChatRole.ASSISTANT,
                          content=text, source=source, model=model, fallback_reason=reason,
                          created_at=created, updated_at=created)
    session.add(message)
    conversation.updated_at = created
    return message


# ---------- routes ----------

@router.get("/conversations", response_model=list[ConversationOut])
async def list_conversations(user: CurrentUser, session: SessionDep) -> list[ChatConversation]:
    return list(await session.scalars(
        select(ChatConversation).where(ChatConversation.user_id == user.id)
        .order_by(ChatConversation.updated_at.desc(), ChatConversation.id)))


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
async def get_conversation(conversation_id: uuid.UUID, user: CurrentUser,
                           session: SessionDep) -> ConversationDetail:
    conversation = await _own(session, user, conversation_id)
    return ConversationDetail(
        **ConversationOut.model_validate(conversation).model_dump(),
        messages=[ChatMessageOut.model_validate(m)
                  for m in await _messages(session, conversation.id)])


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(conversation_id: uuid.UUID, user: CurrentUser,
                              session: SessionDep) -> Response:
    conversation = await _own(session, user, conversation_id)
    await session.execute(delete(ChatConversation).where(ChatConversation.id == conversation.id))
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/conversations", status_code=status.HTTP_204_NO_CONTENT)
async def delete_all_conversations(user: CurrentUser, session: SessionDep) -> Response:
    await session.execute(delete(ChatConversation).where(ChatConversation.user_id == user.id))
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/messages", response_model=ChatReply, status_code=status.HTTP_201_CREATED)
async def send_message(body: ChatSend, user: CurrentUser, session: SessionDep,
                       provider: ChatProvider | None = ProviderDep) -> ChatReply:
    settings = get_settings()
    text = _clean(body.content)
    if not text or len(text) > settings.chat_max_input_chars:
        problem = (f"Keep your message under {settings.chat_max_input_chars} characters."
                   if text else "Write a message first.")
        raise Unprocessable(problem, details=[{"loc": ["body", "content"], "msg": problem,
                                               "type": "message_length"}])
    _rate_limit(user)
    key = str(user.id)
    if key in chat.in_flight:
        raise Conflict("Shishpal is still answering your last message.",
                       code="reply_in_progress")
    chat.in_flight.add(key)
    try:
        if body.conversation_id is not None:
            conversation = await _own(session, user, body.conversation_id)
            history = await _messages(session, conversation.id)
        else:
            await _prune(session, user)
            conversation = ChatConversation(user_id=user.id, title=chat.conversation_title(text))
            session.add(conversation)
            await session.flush()
            history = []
        now = now_utc()
        mine = ChatMessage(conversation_id=conversation.id, role=ChatRole.USER, content=text,
                           created_at=now, updated_at=now)
        session.add(mine)
        reply = await _store_reply(session, conversation, mine, await _answer(
            session, user, provider, history, text, body.lesson_id))
        await session.commit()
        return ChatReply(conversation=ConversationOut.model_validate(conversation),
                         message=ChatMessageOut.model_validate(mine),
                         reply=ChatMessageOut.model_validate(reply))
    finally:
        chat.in_flight.discard(key)


@router.post("/conversations/{conversation_id}/retry", response_model=ChatReply)
async def retry_reply(conversation_id: uuid.UUID, body: ChatRetry, user: CurrentUser,
                      session: SessionDep,
                      provider: ChatProvider | None = ProviderDep) -> ChatReply:
    """Replace the last reply when it came from the offline helper (the AI was unavailable)."""
    conversation = await _own(session, user, conversation_id)
    messages = await _messages(session, conversation.id)
    if (len(messages) < 2 or messages[-1].role != ChatRole.ASSISTANT
            or messages[-1].source != ChatSource.FALLBACK):
        raise Conflict("Only an offline-helper reply can be retried.", code="nothing_to_retry")
    _rate_limit(user)
    key = str(user.id)
    if key in chat.in_flight:
        raise Conflict("Shishpal is still answering your last message.",
                       code="reply_in_progress")
    chat.in_flight.add(key)
    try:
        old, question = messages[-1], messages[-2]
        await session.delete(old)
        reply = await _store_reply(session, conversation, question, await _answer(
            session, user, provider, messages[:-2], question.content, body.lesson_id))
        await session.commit()
        return ChatReply(conversation=ConversationOut.model_validate(conversation),
                         message=ChatMessageOut.model_validate(question),
                         reply=ChatMessageOut.model_validate(reply))
    finally:
        chat.in_flight.discard(key)
