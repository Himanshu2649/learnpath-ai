"""POST /api/auth/register and POST /api/auth/login (PRD §15)."""

from fastapi import APIRouter, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.deps import SessionDep
from app.core.errors import Conflict, Unauthorized
from app.core.rate_limit import LoginGuard
from app.core.security import DUMMY_HASH, create_access_token, hash_password, verify_password
from app.models import LearnerProfile, User
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse, UserOut

router = APIRouter(prefix="/api/auth")


def _token_response(user: User) -> TokenResponse:
    token, expires_in = create_access_token(user.id, user.role)
    return TokenResponse(
        access_token=token, expires_in=expires_in, user=UserOut.model_validate(user)
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(body: RegisterRequest, session: SessionDep) -> TokenResponse:
    """Create an account and its learner profile, and log the user straight in."""
    user = User(
        name=body.name,
        email=body.email,
        hashed_password=hash_password(body.password),
        role=body.role,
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
