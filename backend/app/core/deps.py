"""Reusable FastAPI dependencies: database session, current user, and role checks.

A *dependency* is a function FastAPI calls before your endpoint and passes in as an argument.
Writing `user: User = Depends(get_current_user)` on an endpoint means: "this endpoint needs a
logged-in user; reject the request with 401 before my code runs if there isn't one."
That is how authentication is enforced on every protected endpoint without repeating code.
"""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Forbidden, Unauthorized
from app.core.security import InvalidToken, decode_access_claims, password_version
from app.core.time import as_utc
from app.db.session import get_session
from app.models import User
from app.models.enums import Role

# auto_error=False: we raise our own 401 in the standard error format instead of FastAPI's.
# HTTPBearer also adds the "Authorize" button to Swagger UI, where you paste a token.
_bearer = HTTPBearer(auto_error=False, description="Paste the access_token from /api/auth/login")

SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def get_current_user(
    session: SessionDep,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> User:
    if credentials is None:
        raise Unauthorized("Missing bearer token")
    try:
        user_id, pwv = decode_access_claims(credentials.credentials)
    except InvalidToken:
        raise Unauthorized("Invalid or expired token") from None
    # Re-load the user from the database on every request: a deleted or deactivated account,
    # or a changed role, takes effect immediately instead of when the token expires.
    user = await session.get(User, user_id)
    if user is None or not user.is_active:
        raise Unauthorized("Invalid or expired token")
    # A password reset signs out every earlier session: tokens carry the password version.
    if pwv != password_version(user.password_changed_at and as_utc(user.password_changed_at)):
        raise Unauthorized("Invalid or expired token")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_role(*roles: Role) -> Callable:
    """RBAC dependency factory. Usage: `user: User = Depends(require_role(Role.TUTOR))`."""

    async def checker(user: CurrentUser) -> User:
        if user.role not in roles:
            raise Forbidden(f"This action requires role: {', '.join(roles)}")
        return user

    return checker
