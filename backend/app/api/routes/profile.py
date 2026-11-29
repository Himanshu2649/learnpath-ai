"""GET/PUT /api/me/profile: the logged-in learner's own profile (PRD §15, FR-1.1, FR-3.4).

There is no profile ID in the URL: the profile is always the current user's, taken from the
token. That makes it impossible to read or edit someone else's profile by changing an ID.
"""

from fastapi import APIRouter
from sqlalchemy import select

from app.core.deps import CurrentUser, SessionDep
from app.core.errors import Unprocessable
from app.core.time import local_today
from app.models import LearnerProfile, User
from app.schemas.profile import ProfileOut, ProfileUpdate

router = APIRouter(prefix="/api/me")


async def _get_or_create_profile(session, user: User) -> LearnerProfile:
    profile = await session.scalar(select(LearnerProfile).where(LearnerProfile.user_id == user.id))
    if profile is None:  # every user gets one at register; this covers older/seeded accounts
        profile = LearnerProfile(user_id=user.id)
        session.add(profile)
        await session.flush()
    return profile


def _out(profile: LearnerProfile, user: User) -> ProfileOut:
    return ProfileOut.model_validate({**_columns(profile), "timezone": user.timezone,
                                      "name": user.name})


def _columns(profile: LearnerProfile) -> dict:
    return {c.key: getattr(profile, c.key) for c in LearnerProfile.__table__.columns}


@router.get("/profile", response_model=ProfileOut)
async def get_profile(user: CurrentUser, session: SessionDep) -> ProfileOut:
    profile = await _get_or_create_profile(session, user)
    await session.commit()
    return _out(profile, user)


@router.put("/profile", response_model=ProfileOut)
async def put_profile(body: ProfileUpdate, user: CurrentUser, session: SessionDep) -> ProfileOut:
    profile = await _get_or_create_profile(session, user)
    timezone = body.timezone or user.timezone

    # FR-1.1 "validated Learning goal form": a *new* target date can't be in the past.
    # An unchanged old date is accepted, so re-saving a profile never fails just because time
    # passed.
    if (body.target_date and body.target_date != profile.target_date
            and body.target_date < local_today(timezone)):
        raise Unprocessable("Target date can't be in the past",
                            details=[{"loc": ["body", "target_date"],
                                      "msg": "Target date can't be in the past",
                                      "type": "date_in_past"}])

    for field, value in body.model_dump(exclude={"timezone", "name"}).items():
        setattr(profile, field, value)
    user.timezone = timezone
    if body.name is not None:          # display name lives on the user account
        user.name = body.name
    await session.commit()
    return _out(profile, user)
