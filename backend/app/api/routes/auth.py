"""POST /api/auth/register, /login (PRD §15), /forgot-password and /reset-password (Phase 4)."""

import hashlib
import secrets
from datetime import timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, Request, status
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.core.deps import SessionDep
from app.core.errors import ApiError, Conflict, ServiceUnavailable, Unauthorized
from app.core.rate_limit import (
    LoginGuard,
    allow_reset_email,
    check_password_reset,
    check_registration,
)
from app.core.security import (
    DUMMY_HASH,
    create_access_token,
    hash_password,
    password_version,
    verify_password,
)
from app.core.time import as_utc, now_utc
from app.models import LearnerProfile, PasswordResetToken, User
from app.models.enums import Role
from app.schemas.auth import (
    ForgotPasswordRequest,
    LoginRequest,
    MessageOut,
    RegisterRequest,
    ResetPasswordRequest,
    TokenResponse,
    UserOut,
)
from app.services.email import EmailMessage, EmailSender, get_email_sender

router = APIRouter(prefix="/api/auth")


def _token_response(user: User) -> TokenResponse:
    changed = user.password_changed_at
    token, expires_in = create_access_token(
        user.id, user.role, password_version(changed and as_utc(changed)))
    return TokenResponse(
        access_token=token, expires_in=expires_in, user=UserOut.model_validate(user)
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(body: RegisterRequest, request: Request,
                   session: SessionDep) -> TokenResponse:
    """Create a learner account and its profile, and log the user straight in.

    Every sign-up is a learner (audit S1): the tutor role is granted only by an operator
    (`python -m scripts.set_role`), never chosen by the caller."""
    check_registration(request)       # 429 before any password hashing (audit S2)
    user = User(
        name=body.name,
        email=body.email,
        hashed_password=hash_password(body.password),
        role=Role.LEARNER,
        timezone=body.timezone,
    )
    user.profile = LearnerProfile()  # every user gets one profile with PRD defaults
    session.add(user)
    try:
        await session.commit()
    except IntegrityError:
        # The UNIQUE constraint on users.email is the real guard: it also catches two
        # registrations racing each other, which a "SELECT first" check would miss.
        await session.rollback()
        raise Conflict("An account with this email already exists", code="email_taken") from None
    return _token_response(user)


@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest, request: Request, session: SessionDep) -> TokenResponse:
    guard = LoginGuard(request, body.email)
    guard.check()                     # 429 before any password work once a limit is reached
    user = await session.scalar(select(User).where(User.email == body.email))
    # Always run one hash check, so "no such email" and "wrong password" take the same time
    # and return the same message (and count the same towards the limits).
    valid = verify_password(body.password, user.hashed_password if user else DUMMY_HASH)
    if user is None or not valid or not user.is_active:
        guard.failed()
        raise Unauthorized("Incorrect email or password")
    guard.succeeded()
    return _token_response(user)


# ---------- password reset (Phase 4, docs/password-reset.md) ----------

FORGOT_ANSWER = ("If an account exists for that email, we've sent a link to reset the password. "
                 "It works once and expires soon. Check your spam folder too.")


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _reset_email(to: str, link: str, minutes: int) -> EmailMessage:
    return EmailMessage(to=to, subject="Reset your LearnPath AI password", text=(
        "Someone (hopefully you) asked to reset the password for this LearnPath AI account.\n\n"
        f"Choose a new password here (the link works once, for {minutes} minutes):\n{link}\n\n"
        "If you didn't ask for this, ignore this email: your password stays the same."))


def _changed_email(to: str) -> EmailMessage:
    return EmailMessage(to=to, subject="Your LearnPath AI password was changed", text=(
        "The password for your LearnPath AI account was just changed, and every device was "
        "signed out.\n\nIf this wasn't you, reset your password again right away."))


@router.post("/forgot-password", response_model=MessageOut,
             status_code=status.HTTP_202_ACCEPTED)
async def forgot_password(body: ForgotPasswordRequest, request: Request, session: SessionDep,
                          background: BackgroundTasks,
                          sender: EmailSender | None = Depends(get_email_sender)) -> MessageOut:
    """Email a single-use reset link. The answer is the same whether or not the account
    exists, so it can't be used to find out who has an account."""
    if sender is None:
        raise ServiceUnavailable("Password reset isn't available yet. Please contact support.",
                                 code="password_reset_unavailable")
    check_password_reset(request, "forgot")
    user = await session.scalar(select(User).where(User.email == body.email))
    if user is not None and user.is_active and allow_reset_email(body.email):
        settings = get_settings()
        token = secrets.token_urlsafe(32)            # 256 random bits; only its hash is stored
        now = now_utc()
        await session.execute(update(PasswordResetToken).where(
            PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None)
        ).values(used_at=now))                       # one live link at a time
        session.add(PasswordResetToken(
            user_id=user.id, token_hash=_hash_token(token),
            expires_at=now + timedelta(minutes=settings.password_reset_token_minutes)))
        await session.commit()
        # The token goes in the URL fragment: browsers never send it to a server or a Referer.
        link = f"{settings.frontend_url.rstrip('/')}/#/reset-password?token={token}"
        background.add_task(sender.send, _reset_email(
            user.email, link, settings.password_reset_token_minutes))
    return MessageOut(message=FORGOT_ANSWER)


@router.post("/reset-password", response_model=TokenResponse)
async def reset_password(body: ResetPasswordRequest, request: Request, session: SessionDep,
                         background: BackgroundTasks,
                         sender: EmailSender | None = Depends(get_email_sender)) -> TokenResponse:
    """Set a new password with a reset link's token. Signs out every other session (earlier
    access tokens stop working) and signs this browser in."""
    check_password_reset(request, "reset")
    now = now_utc()
    row = await session.scalar(select(PasswordResetToken).where(
        PasswordResetToken.token_hash == _hash_token(body.token)))
    user = await session.get(User, row.user_id) if row is not None else None
    if row is None or row.used_at is not None or as_utc(row.expires_at) <= now \
            or user is None or not user.is_active:
        raise ApiError("This reset link is invalid or has expired. Ask for a new one.",
                       code="invalid_reset_token")
    user.hashed_password = hash_password(body.password)
    user.password_changed_at = now
    await session.execute(update(PasswordResetToken).where(
        PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None)
    ).values(used_at=now))
    await session.commit()
    if sender is not None:
        background.add_task(sender.send, _changed_email(user.email))
    return _token_response(user)
