"""PRD §17 API latency check: representative CRUD/read endpoints should answer in < 150 ms.
(AI and transcript generation are excluded on purpose: the PRD says not to expect 150 ms from
external AI calls.)

    uv run uvicorn app.main:app --port 8000          # in one terminal (or docker compose up)
    uv run python -m scripts.benchmark                # in another
    uv run python -m scripts.benchmark --url http://localhost:8000 --runs 100 --strict

Creates its own throwaway user and course; never touches existing data.
"""

import argparse
import statistics
import sys
import time
import uuid

import httpx

TARGET_MS = 150


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--runs", type=int, default=50)
    parser.add_argument("--strict", action="store_true", help="exit 1 if any p95 ≥ 150 ms")
    args = parser.parse_args()

    with httpx.Client(base_url=args.url, timeout=30) as api:
        email = f"bench-{uuid.uuid4().hex[:10]}@example.com"
        token = api.post("/api/auth/register", json={
            "name": "Benchmark", "email": email, "password": "benchmark-password"}
        ).raise_for_status().json()["access_token"]
        api.headers["Authorization"] = f"Bearer {token}"
        course = api.post("/api/courses", json={"title": "JavaScript Foundations",
                                                "subject": "Web development"}).json()
        detail = api.post(f"/api/courses/{course['id']}/generate-path",
                          json={"use_ai": False}).raise_for_status().json()["course"]
        lesson = detail["modules"][0]["lessons"][0]["id"]

        endpoints = [
            ("GET", "/api/me/profile", None),
            ("GET", "/api/courses", None),
            ("GET", f"/api/courses/{course['id']}", None),
            ("GET", "/api/progress/summary", None),
            ("GET", "/api/progress/activity?days=7", None),
            ("PATCH", f"/api/lessons/{lesson}", {"status": "in-progress"}),
            ("POST", "/api/study-sessions", {"date": "2026-01-05", "minutes": 5,
                                             "source": "manual"}),
        ]
        print(f"{'endpoint':52} {'p50':>7} {'p95':>7} {'max':>7}  (ms, {args.runs} runs)")
        slow = 0
        for method, path, body in endpoints:
            api.request(method, path, json=body).raise_for_status()      # warm-up
            timings = []
            for _ in range(args.runs):
                started = time.perf_counter()
                api.request(method, path, json=body).raise_for_status()
                timings.append((time.perf_counter() - started) * 1000)
            p95 = statistics.quantiles(timings, n=20)[18]
            slow += p95 >= TARGET_MS
            label = f"{method} {path.split('?')[0]}"
            print(f"{label[:52]:52} {statistics.median(timings):7.1f} {p95:7.1f} "
                  f"{max(timings):7.1f}  {'OK' if p95 < TARGET_MS else 'SLOW'}")
    print(f"\n{len(endpoints) - slow}/{len(endpoints)} endpoints under {TARGET_MS} ms at p95")
    return 1 if args.strict and slow else 0


if __name__ == "__main__":
    sys.exit(main())
