"""FastAPI application: CORS, error handlers, and router registration.

Run locally:  uv run uvicorn app.main:app --reload
Swagger UI:   http://localhost:8000/docs     ReDoc: http://localhost:8000/redoc
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.openapi_meta import TAGS, apply_metadata
from app.api.routes import (
    account,
    auth,
    chat,
    courses,
    lessons,
    local_import,
    notes,
    paths,
    planner,
    playlists,
    profile,
    progress,
    quizzes,
    sharing,
    tasks,
)
from app.core.config import get_settings
from app.core.errors import ApiError, error_body
from app.core.logging import configure_logging, install_redaction
from app.core.memory import PeakWatcher
from app.core.memory import describe as describe_memory
from app.core.version import running_commit

settings = get_settings()
configure_logging(settings.log_level)
logger = logging.getLogger("learnpath")

@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # uvicorn may add its own log handlers after import; make sure they redact too.
    install_redaction()
    logger.info("%s %s", get_settings().ai_diagnostics(), describe_memory())   # presence + MB only
    yield


app = FastAPI(
    lifespan=lifespan,
    title="LearnPath AI API",
    version="0.1.0",
    description="Backend for LearnPath AI (PRD PST_PD_168 v0.3): learning paths (F1), notes (F2), "
    "progress and streaks (F3), quizzes (F4) and the study planner (F5).\n\n"
    "Authenticate with **Authorize**: paste the `access_token` from `POST /api/auth/login`.\n"
    "Every error has the shape `{\"error\": {\"code\", \"message\", \"details\"}}`.",
    openapi_tags=TAGS,
    # B10: API documentation only where allowed (Settings.docs_enabled).
    docs_url="/docs" if settings.docs_enabled else None,
    redoc_url="/redoc" if settings.docs_enabled else None,
    openapi_url="/openapi.json" if settings.docs_enabled else None,
)

# CORS: only the listed frontend origins may call the API from a browser.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,  # tokens travel in the Authorization header, not cookies
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)

# Memory (B3): a log line only when the process's peak memory has grown by 16 MB since the last
# report, checked at most every 10 s, so Render's logs show real usage without per-request noise.
memory_watch = PeakWatcher()


@app.middleware("http")
async def report_memory_growth(request, call_next):
    response = await call_next(request)
    line = memory_watch.check()
    if line:
        logger.info(line)
    return response


@app.exception_handler(ApiError)
async def api_error_handler(_: Request, exc: ApiError) -> JSONResponse:
    headers = None
    if exc.status_code == 429 and isinstance(exc.details, dict) \
            and "retry_after_seconds" in exc.details:
        headers = {"Retry-After": str(exc.details["retry_after_seconds"])}   # standard header
    return JSONResponse(status_code=exc.status_code, headers=headers,
                        content=error_body(exc.code, exc.message, exc.details))


@app.exception_handler(RequestValidationError)
async def validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    # Drop the "input" field Pydantic echoes back: it could contain a submitted password.
    details = [{k: v for k, v in e.items() if k in ("loc", "msg", "type")} for e in exc.errors()]
    return JSONResponse(status_code=422,
                        content=error_body("validation_error", "Invalid request", details))


@app.exception_handler(Exception)
async def unhandled_error_handler(_: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled error: %s", type(exc).__name__)
    return JSONResponse(status_code=500,
                        content=error_body("internal_error", "Something went wrong"))


meta = APIRouter()


@meta.get("/api/health")
async def health() -> dict[str, str]:
    # "ai": the provider that actually runs ("groq" or "mock"), so a deployment can be checked
    # without spending an AI call. Status only: nothing about the key.
    # "commit": the running commit's short hash ("unknown" locally), to confirm deploys/rollbacks.
    return {"status": "ok", "ai": get_settings().active_ai_provider, "commit": running_commit()}


# Swagger metadata (tag, summary, description, error responses) comes from one table.
for router in (meta, auth.router, profile.router, account.router, courses.router, lessons.router,
               paths.router, playlists.router, tasks.router, notes.router, progress.router,
               quizzes.router, planner.router, local_import.router, chat.router,
               sharing.router):
    apply_metadata(router)
    app.include_router(router)
