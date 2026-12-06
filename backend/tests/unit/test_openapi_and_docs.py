"""Swagger metadata is complete, and docs/api-contracts.md lists exactly the real endpoints."""

import re
from pathlib import Path

import pytest

from app.api.openapi_meta import TAGS
from app.main import app

SPEC = app.openapi()
OPERATIONS = [(method.upper(), path, op) for path, ops in SPEC["paths"].items()
              for method, op in ops.items()]
PUBLIC = {("GET", "/api/health"), ("POST", "/api/auth/register"), ("POST", "/api/auth/login"),
          ("POST", "/api/auth/forgot-password"), ("POST", "/api/auth/reset-password")}
DOCS = Path(__file__).parents[3] / "docs" / "api-contracts.md"


def documented_endpoints() -> set[tuple[str, str]]:
    """Every '### `METHOD /path?query`' heading in docs/api-contracts.md."""
    found = set()
    for match in re.finditer(r"^### `(GET|POST|PUT|PATCH|DELETE) (/[^`?\s]+)", DOCS.read_text(),
                             re.MULTILINE):
        found.add((match.group(1), match.group(2)))
    return found


def test_every_documented_endpoint_exists_and_every_endpoint_is_documented():
    implemented = {(method, path) for method, path, _ in OPERATIONS}
    documented = documented_endpoints()
    assert documented - implemented == set(), "documented but not implemented"
    assert implemented - documented == set(), "implemented but not documented"


@pytest.mark.parametrize("method, path, op", OPERATIONS,
                         ids=[f"{m} {p}" for m, p, _ in OPERATIONS])
def test_every_endpoint_has_swagger_metadata(method, path, op):
    assert op["summary"] and op["description"]
    assert op["tags"] and op["tags"][0] in {tag["name"] for tag in TAGS}
    responses = op["responses"]
    success = [code for code in responses if code.startswith("2")]
    assert len(success) == 1
    if (method, path) not in PUBLIC:
        assert "401" in responses                     # protected: missing/bad token
    if "{" in path:
        assert "404" in responses                     # takes an ID: not found / not yours
    for code, response in responses.items():
        if not code.startswith("2"):
            assert response["content"]["application/json"]["schema"]["$ref"].endswith(
                "/ErrorResponse"), code               # our error format, not FastAPI's default


def test_feature_tags_are_ordered_for_swagger():
    assert [tag["name"] for tag in SPEC["tags"]] == [
        "Auth", "Courses", "F1-Paths", "F2-Notes", "F3-Progress", "F4-Quizzes", "F5-Planner",
        "Shishpal", "Meta"]


def test_missing_metadata_stops_startup():
    from fastapi import APIRouter

    from app.api.openapi_meta import apply_metadata

    router = APIRouter()

    @router.get("/api/not-in-the-table")
    async def undocumented() -> dict:
        return {}

    with pytest.raises(RuntimeError, match="No OpenAPI metadata"):
        apply_metadata(router)
