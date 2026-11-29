"""GET /api/tasks/{task_id} (PRD §15 "Check background task status")."""

import uuid
from datetime import timedelta

from fastapi import APIRouter

from app.core.config import get_settings
from app.core.deps import CurrentUser, SessionDep
from app.core.errors import NotFound
from app.core.time import as_utc, now_utc
from app.models import BackgroundTask
from app.models.enums import TaskState
from app.schemas.tasks import TaskOut

router = APIRouter(prefix="/api")


@router.get("/tasks/{task_id}", response_model=TaskOut)
async def get_task(task_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> TaskOut:
    """Your background task's state: queued → running → succeeded or failed. Tasks that stopped
    without finishing (for example, the server restarted) are reported as failed."""
    task = await session.get(BackgroundTask, task_id)
    if task is None or task.user_id != user.id:
        raise NotFound("Task not found")
    stale = timedelta(minutes=get_settings().task_stale_minutes)
    if task.state in (TaskState.QUEUED, TaskState.RUNNING) and \
            now_utc() - as_utc(task.created_at) > stale:
        task.state, task.error, task.finished_at = TaskState.FAILED, "Interrupted", now_utc()
        await session.commit()
    return TaskOut.model_validate(task, from_attributes=True)
