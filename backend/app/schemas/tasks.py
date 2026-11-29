"""Schemas for playlist import and background-task status."""

import datetime as dt
import uuid

from pydantic import BaseModel, Field

from app.models.enums import TaskState
from app.schemas.common import StrictModel


class ImportPlaylistRequest(StrictModel):
    url: str = Field(max_length=500, examples=[
        "https://www.youtube.com/playlist?list=PL-osiE80TeTt2d9bfVyTiXJA-UTHn6WwU"])
    confirm: bool = Field(default=False, description="Required when the course already has "
                          "lessons: the playlist rebuilds the path (locked items and completion "
                          "matched by video URL are kept)")


class VideoInput(StrictModel):
    url: str = Field(max_length=500, examples=["https://www.youtube.com/watch?v=W6NZfCO5SIk"])
    title: str | None = Field(default=None, min_length=1, max_length=200,
                              description="Required for Vimeo (its details aren't fetched); "
                              "optional for YouTube (read from the video)")
    minutes: float | None = Field(default=None, gt=0, le=600,
                                  description="Video length; omit to read it (YouTube) or use "
                                  "the unknown-length estimate")


class ImportVideosRequest(StrictModel):
    videos: list[VideoInput] = Field(min_length=1, max_length=50,
                                     description="In lesson order")
    confirm: bool = Field(default=False, description="Required when the course already has "
                          "lessons: the videos rebuild the path (locked items and completion "
                          "matched by video URL are kept)")


class ImportStarted(BaseModel):
    task_id: uuid.UUID
    playlist_id: uuid.UUID
    status_url: str = Field(description="Poll this until state is succeeded or failed")


class TaskOut(BaseModel):
    id: uuid.UUID
    kind: str = Field(examples=["import_playlist", "import_videos"])
    state: TaskState
    result: dict | None = Field(description="import_playlist / import_videos: playlist_id, "
                                "course_id, title, "
                                "imported, skipped[{position, video_id, title, reason}], "
                                "modules, source, fallback_reason, summary")
    error: str | None
    created_at: dt.datetime
    finished_at: dt.datetime | None
