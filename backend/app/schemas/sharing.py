import uuid

from pydantic import Field

from app.schemas.common import StrictModel


class JoinCourse(StrictModel):
    code: str = Field(min_length=4, max_length=40, examples=["ABCD-EFGH-JKMN"])


class JoinResult(StrictModel):
    course_id: uuid.UUID
    title: str
    already_member: bool


class SharingOut(StrictModel):
    is_shared: bool
    invite_code: str | None = Field(description="XXXX-XXXX-XXXX while shared; null otherwise")
    member_count: int = Field(description="Learners who joined (names are not shown)")
