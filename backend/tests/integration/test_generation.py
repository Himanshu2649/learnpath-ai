"""F4 quiz generation + recommendations, and F1 AI path outlines."""

import uuid

import pytest

from app.ai.client import AIError
from tests.fixtures.factories import BANK

ANSWER_BY_PROMPT = {q["prompt"]: q["answer"] for q in BANK}

JS = {"title": "JavaScript Foundations", "subject": "Web development"}


def ai_question(i, topic="Variables", **extra):
    return {"type": "mcq", "prompt": f"Question {i}?", "options": ["a", "b", "c", "d"],
            "answer": 1, "explanation": "Because b.", "topic": topic, "difficulty": 1, **extra}


@pytest.fixture
def course_with_path(client):
    async def _make(user, **extra):
        course = (await client.post("/api/courses", headers=user["headers"],
                                    json={**JS, **extra})).json()
        detail = (await client.post(f"/api/courses/{course['id']}/generate-path",
                                    json={"use_ai": False},   # sample path: these tests are
                                    headers=user["headers"])).json()["course"]   # about quizzes
        return course["id"], detail

    return _make


def lessons_of(detail):
    return [x for m in detail["modules"] for x in m["lessons"]]


def wrong(question) -> int:
    """An answer that's certainly wrong for a bank question."""
    return (ANSWER_BY_PROMPT[question["prompt"]] + 1) % len(question["options"])


async def _attempt(client, user, quiz, right: int = 0):
    """Answer the first `right` questions correctly (bank answers) and the rest wrongly."""
    answers = {q["id"]: ANSWER_BY_PROMPT[q["prompt"]] if i < right else wrong(q)
               for i, q in enumerate(quiz["questions"])}
    body = {"submission_key": str(uuid.uuid4()), "answers": answers}
    response = await client.post(f"/api/quizzes/{quiz['id']}/attempts", json=body,
                                 headers=user["headers"])
    assert response.status_code == 201, response.text
    return response.json()


# ---------- lesson quizzes (FR-4.1) ----------

async def test_lesson_quiz_from_the_sample_bank_in_mock_mode(client, register, course_with_path):
    user = await register()
    _, detail = await course_with_path(user)
    lesson = lessons_of(detail)[0]                     # topic: Variables
    response = await client.post(f"/api/lessons/{lesson['id']}/generate-quiz", json={"count": 5},
                                 headers=user["headers"])
    assert response.status_code == 201, response.text
    quiz = response.json()
    assert (quiz["source"], quiz["scope"], quiz["fallback_reason"]) == ("sample", "lesson", None)
    assert quiz["title"] == "Meet JavaScript · Practice" and len(quiz["questions"]) == 5
    assert {q["topic"] for q in quiz["questions"]} == {"Variables"}
    assert all("correct_answer" not in q for q in quiz["questions"])


async def test_lesson_quiz_from_ai_uses_notes_and_can_be_taken(client, register,
                                                              course_with_path, fake_ai):
    user = await register()
    _, detail = await course_with_path(user)
    lesson = lessons_of(detail)[0]
    await client.post(f"/api/lessons/{lesson['id']}/generate-notes", json={},
                      headers=user["headers"])        # sample notes give the AI something
    fake_ai.responses["quiz"] = {"questions": [ai_question(i) for i in range(3)]}
    quiz = (await client.post(f"/api/lessons/{lesson['id']}/generate-quiz", json={"count": 3},
                              headers=user["headers"])).json()
    assert quiz["source"] == "ai" and [q["prompt"] for q in quiz["questions"]] == [
        "Question 0?", "Question 1?", "Question 2?"]
    sent = fake_ai.calls[-1]["user"]
    assert '"notes": {"summary": "Variables give a name' in sent and '"count": 3' in sent
    answers = {q["id"]: 0 for q in quiz["questions"]}    # AI's correct answer is index 1
    result = (await client.post(f"/api/quizzes/{quiz['id']}/attempts", headers=user["headers"],
                                json={"submission_key": str(uuid.uuid4()), "answers": answers})
              ).json()
    assert (result["score"], result["review"][0]["correct_answer"]) == (0, "1")


async def test_ai_quiz_failure_falls_back_to_the_bank(client, register, course_with_path,
                                                      fake_ai):
    user = await register()
    _, detail = await course_with_path(user)
    lesson = lessons_of(detail)[0]
    await client.post(f"/api/lessons/{lesson['id']}/generate-notes", json={},
                      headers=user["headers"])
    for bad, reason in [({"questions": [ai_question(0, options=["a", "b", "c"])]},
                         "rule_violation"),
                        ({"questions": "nope"}, "schema_mismatch"),
                        (AIError("rate_limited"), "rate_limited")]:
        fake_ai.responses["quiz"] = bad
        quiz = (await client.post(f"/api/lessons/{lesson['id']}/generate-quiz",
                                  json={"count": 3}, headers=user["headers"])).json()
        assert (quiz["source"], quiz["fallback_reason"]) == ("sample", reason)


async def test_no_notes_or_transcript_means_no_ai_call(client, register, course_with_path,
                                                       fake_ai):
    user = await register()
    _, detail = await course_with_path(user)
    quiz = (await client.post(f"/api/lessons/{lessons_of(detail)[0]['id']}/generate-quiz",
                              json={}, headers=user["headers"])).json()
    assert quiz["source"] == "sample" and fake_ai.calls == []   # nothing to base questions on


async def test_lesson_without_matching_bank_questions(client, register, course_with_path):
    user = await register()
    course_id, detail = await course_with_path(user)
    lesson = (await client.post(f"/api/courses/{course_id}/lessons", headers=user["headers"],
                                json={"module_id": detail["modules"][0]["id"],
                                      "title": "Odd", "topics": ["Knitting"]})).json()
    response = await client.post(f"/api/lessons/{lesson['id']}/generate-quiz", json={},
                                 headers=user["headers"])
    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["type"] == "no_questions"


# ---------- adaptive / topic / module quizzes (FR-4.5, FR-4.6) ----------

async def test_adaptive_quiz_mixes_and_tracks_difficulty(client, register, course_with_path):
    user = await register()
    course_id, _ = await course_with_path(user)
    url = f"/api/courses/{course_id}/adaptive-quiz"
    first = (await client.post(url, json={}, headers=user["headers"])).json()
    assert (first["scope"], first["difficulty"], len(first["questions"])) == ("adaptive", 1, 10)
    assert first["title"] == "JavaScript Foundations · Mixed practice"
    await _attempt(client, user, first, right=9)          # 90 % → one level harder
    harder = (await client.post(url, json={"count": 4}, headers=user["headers"])).json()
    assert harder["difficulty"] == 2 and len(harder["questions"]) == 4
    await _attempt(client, user, harder, right=1)         # 25 % → one level easier
    easier = (await client.post(url, json={}, headers=user["headers"])).json()
    assert easier["difficulty"] == 1


async def test_topic_and_module_quizzes(client, register, course_with_path):
    user = await register()
    course_id, detail = await course_with_path(user)
    mixed = (await client.post(f"/api/courses/{course_id}/adaptive-quiz", json={},
                               headers=user["headers"])).json()
    topic_id = next(q["topic_id"] for q in mixed["questions"] if q["topic"] == "Arrays")
    focused = (await client.post(f"/api/courses/{course_id}/adaptive-quiz",
                                 json={"topic_id": topic_id}, headers=user["headers"])).json()
    assert focused["scope"] == "topic" and focused["title"] == "Arrays · Focused practice"
    assert {q["topic"] for q in focused["questions"]} == {"Arrays"}
    module = detail["modules"][3]                                      # DOM
    by_module = (await client.post(f"/api/courses/{course_id}/adaptive-quiz",
                                   json={"module_id": module["id"]},
                                   headers=user["headers"])).json()
    assert by_module["scope"] == "module" and {q["topic"] for q in by_module["questions"]} == {
        "DOM"}


@pytest.mark.parametrize("body, kind", [
    ({"topic_id": str(uuid.uuid4())}, "unknown_topic"),
    ({"module_id": str(uuid.uuid4())}, "module_not_found"),
])
async def test_adaptive_quiz_validation(client, register, course_with_path, body, kind):
    user = await register()
    course_id, _ = await course_with_path(user)
    response = await client.post(f"/api/courses/{course_id}/adaptive-quiz", json=body,
                                 headers=user["headers"])
    assert response.json()["error"]["details"][0]["type"] == kind


async def test_adaptive_quiz_one_scope_only(client, register, course_with_path):
    user = await register()
    course_id, _ = await course_with_path(user)
    response = await client.post(f"/api/courses/{course_id}/adaptive-quiz", headers=user[
        "headers"], json={"topic_id": str(uuid.uuid4()), "module_id": str(uuid.uuid4())})
    assert response.status_code == 422


# ---------- recommendations (FR-4.5) ----------

async def test_weak_topic_gets_revision_lessons_quiz_and_plan_actions(client, register,
                                                                      course_with_path):
    """F4 acceptance: a topic answered correctly 1 of 4 times is Weak and shows at least one
    revision lesson and a practice quiz."""
    user = await register()
    course_id, detail = await course_with_path(user)
    assert (await client.get(f"/api/courses/{course_id}/recommendations",
                             headers=user["headers"])).json()["recommendations"] == []
    dom_lesson = lessons_of(detail)[9]
    quiz = (await client.post(f"/api/lessons/{dom_lesson['id']}/generate-quiz",
                              json={"count": 4}, headers=user["headers"])).json()
    assert {q["topic"] for q in quiz["questions"]} == {"DOM"}
    result = await _attempt(client, user, quiz, right=1)          # DOM: 1 of 4 correct
    assert [(t["topic"], t["label"]) for t in result["topic_performance"]] == [("DOM", "Weak")]
    plan = (await client.post(f"/api/courses/{course_id}/study-plan", headers=user["headers"],
                              json={"start_date": "2030-01-07", "deadline": "2030-03-01"})).json()
    data = (await client.get(f"/api/courses/{course_id}/recommendations",
                             headers=user["headers"])).json()["recommendations"]
    assert [r["topic"] for r in data] == ["DOM"]
    dom = data[0]
    assert [x["title"] for x in dom["revision_lessons"]] == [
        "The document object model", "Events & interaction", "Build a habit tracker"]
    assert dom["practice_quiz"] == {"method": "POST",
                                    "path": f"/api/courses/{course_id}/adaptive-quiz",
                                    "body": {"topic_id": dom["topic_id"]}}
    assert dom["add_to_plan"]["path"] == f"/api/study-plans/{plan['id']}/revision-tasks"
    added = await client.post(dom["add_to_plan"]["path"], json=dom["add_to_plan"]["body"],
                              headers=user["headers"])
    assert added.status_code == 201


# ---------- F1 AI path outline ----------

OUTLINE = {"modules": [{"title": "Kitchen basics", "topics": ["Knives"],
                        "lessons": ["Hold a knife", "Chop an onion", "Keep blades sharp"]},
                       {"title": "Heat", "topics": ["Heat", "knives"],
                        "lessons": ["Searing", "Simmering"]}],
           "prerequisites": ["A safe kitchen"]}


async def test_ai_outline_builds_the_path_with_every_rule(client, register, fake_ai):
    user = await register()
    course = (await client.post("/api/courses", headers=user["headers"], json={
        "title": "Home cooking", "subject": "Cooking", "level": "intermediate"})).json()
    fake_ai.responses["path"] = OUTLINE
    data = (await client.post(f"/api/courses/{course['id']}/generate-path", headers=user[
        "headers"], json={"use_ai": True, "known_topics": ["heat"]})).json()
    assert (data["source"], data["template"], data["fallback_reason"]) == ("ai", "ai", None)
    assert data["recommended_prerequisites"] == ["A safe kitchen"]
    lessons = lessons_of(data["course"])
    assert [x["title"] for x in lessons] == ["Hold a knife", "Chop an onion", "Keep blades sharp",
                                             "Searing", "Simmering"]
    assert [x["duration_minutes"] for x in lessons][:3] == [17.5, 20.0, 23.75]
    assert lessons[3]["suggested_skip"] is False                     # Heat known, Knives not
    assert all(not x["sample"] for x in lessons)
    module = (await client.post(f"/api/modules/{data['course']['modules'][1]['id']}/regenerate",
                                headers=user["headers"])).json()
    assert module["module"]["title"] == "Heat"                        # reuses the AI outline


async def test_ai_outline_falls_back_to_the_template(client, register, fake_ai):
    user = await register()
    course = (await client.post("/api/courses", headers=user["headers"], json=JS)).json()
    fake_ai.responses["path"] = {"modules": [], "prerequisites": []}
    data = (await client.post(f"/api/courses/{course['id']}/generate-path",
                              headers=user["headers"], json={"use_ai": True})).json()
    assert (data["source"], data["template"], data["fallback_reason"]) == (
        "rule", "javascript", "schema_mismatch")


async def test_use_ai_in_mock_mode_says_so(client, register):
    user = await register()
    course = (await client.post("/api/courses", headers=user["headers"], json=JS)).json()
    data = (await client.post(f"/api/courses/{course['id']}/generate-path",
                              headers=user["headers"], json={"use_ai": True})).json()
    assert (data["source"], data["fallback_reason"]) == ("rule", "ai_not_configured")


async def test_lesson_quiz_from_transcript_when_there_are_no_notes(client, register,
                                                                   course_with_path, fake_ai,
                                                                   transcripts):
    user = await register()
    _, detail = await course_with_path(user)
    transcripts["W6NZfCO5SIk"] = "We talk about let and const."
    fake_ai.responses["quiz"] = {"questions": [ai_question(i) for i in range(3)]}
    quiz = (await client.post(f"/api/lessons/{lessons_of(detail)[0]['id']}/generate-quiz",
                              json={"count": 3}, headers=user["headers"])).json()
    assert quiz["source"] == "ai"
    assert '"transcript_excerpt": "We talk about let and const."' in fake_ai.calls[0]["user"]


async def test_topic_quiz_with_no_bank_questions(client, register, course_with_path):
    user = await register()
    course_id, detail = await course_with_path(user)
    lesson = (await client.post(f"/api/courses/{course_id}/lessons", headers=user["headers"],
                                json={"module_id": detail["modules"][0]["id"], "title": "Yarn",
                                      "topics": ["Knitting"]})).json()
    topic = await client.post(f"/api/lessons/{lesson['id']}/generate-quiz", json={},
                              headers=user["headers"])       # 422, but the topic exists
    assert topic.status_code == 422
    mixed = (await client.post(f"/api/courses/{course_id}/adaptive-quiz", json={},
                               headers=user["headers"])).json()
    assert "Knitting" not in {q["topic"] for q in mixed["questions"]}


async def test_generate_path_uses_ai_automatically_when_configured(client, register, fake_ai):
    """use_ai omitted = auto: Groq configured → AI outline (rule template on failure)."""
    user = await register()
    course = (await client.post("/api/courses", headers=user["headers"], json={
        "title": "Home cooking", "subject": "Cooking"})).json()
    fake_ai.responses["path"] = OUTLINE
    auto = (await client.post(f"/api/courses/{course['id']}/generate-path", json={},
                              headers=user["headers"])).json()
    assert (auto["source"], auto["template"]) == ("ai", "ai")
    fake_ai.responses["path"] = AIError("timeout")
    fallback = (await client.post(f"/api/courses/{course['id']}/generate-path",
                                  json={"confirm": True}, headers=user["headers"])).json()
    assert (fallback["source"], fallback["template"], fallback["fallback_reason"]) == (
        "rule", "general", "timeout")
    rules = (await client.post(f"/api/courses/{course['id']}/generate-path",
                               json={"confirm": True, "use_ai": False},
                               headers=user["headers"])).json()
    assert (rules["source"], rules["fallback_reason"]) == ("rule", None)
    assert len(fake_ai.calls) == 2                       # use_ai=false never calls the AI


async def test_practice_quiz_works_for_weak_topics_of_an_ai_course(client, register, fake_ai):
    """FR-4.5 / US-22: every weak topic links to a practice quiz that actually works, even when
    the sample bank has no questions for the topic (AI-generated or playlist courses)."""
    user = await register()
    course = (await client.post("/api/courses", headers=user["headers"], json={
        "title": "Home cooking", "subject": "Cooking"})).json()
    fake_ai.responses["path"] = OUTLINE
    detail = (await client.post(f"/api/courses/{course['id']}/generate-path", json={},
                                headers=user["headers"])).json()["course"]
    lesson = lessons_of(detail)[0]                                   # topic: Knives
    await client.patch(f"/api/lessons/{lesson['id']}/notes", headers=user["headers"],
                       json={"summary": "Hold the knife firmly."})
    fake_ai.responses["quiz"] = {"questions": [ai_question(i, topic="Knives") for i in range(4)]}
    quiz = (await client.post(f"/api/lessons/{lesson['id']}/generate-quiz", json={"count": 4},
                              headers=user["headers"])).json()
    await client.post(f"/api/quizzes/{quiz['id']}/attempts", headers=user["headers"], json={
        "submission_key": str(uuid.uuid4()), "answers": {q["id"]: 0 for q in quiz["questions"]}})
    [weak] = (await client.get(f"/api/courses/{course['id']}/recommendations",
                               headers=user["headers"])).json()["recommendations"]
    assert weak["topic"] == "Knives"
    action = weak["practice_quiz"]
    practice = await client.post(action["path"], json=action["body"], headers=user["headers"])
    assert practice.status_code == 201, practice.text
    assert {q["topic"] for q in practice.json()["questions"]} == {"Knives"}


# ---------- Phase 9: AI-written module and topic quizzes (FR-4.1) ----------

async def test_module_quiz_is_ai_written_from_your_notes(client, register, course_with_path,
                                                         fake_ai):
    user = await register()
    course_id, detail = await course_with_path(user)
    module = detail["modules"][0]
    for lesson in module["lessons"]:
        await client.post(f"/api/lessons/{lesson['id']}/generate-notes", json={},
                          headers=user["headers"])
    topics = sorted({t for x in module["lessons"] for t in x["topics"]})
    fake_ai.responses["quiz"] = {"questions": [ai_question(i, topic=topics[0])
                                               for i in range(3)]}
    quiz = (await client.post(f"/api/courses/{course_id}/adaptive-quiz",
                              json={"module_id": module["id"], "count": 3},
                              headers=user["headers"])).json()
    assert (quiz["source"], quiz["scope"], quiz["fallback_reason"]) == ("ai", "module", None)
    assert [q["prompt"] for q in quiz["questions"]] == ["Question 0?", "Question 1?",
                                                       "Question 2?"]
    sent = fake_ai.calls[-1]["user"]
    assert '"quiz_scope": "module"' in sent and module["lessons"][0]["title"] in sent
    assert '"notes": {"summary":' in sent
    result = await _attempt_ai(client, user, quiz)
    assert result["score"] == 100


async def _attempt_ai(client, user, quiz):
    answers = {q["id"]: 1 for q in quiz["questions"]}          # ai_question's answer
    response = await client.post(f"/api/quizzes/{quiz['id']}/attempts", headers=user["headers"],
                                 json={"submission_key": str(uuid.uuid4()), "answers": answers})
    assert response.status_code == 201, response.text
    return response.json()


async def test_topic_quiz_is_ai_written_and_invalid_output_falls_back(
        client, register, course_with_path, fake_ai):
    user = await register()
    course_id, detail = await course_with_path(user)
    lesson = lessons_of(detail)[0]                              # topic: Variables
    await client.post(f"/api/lessons/{lesson['id']}/generate-notes", json={},
                      headers=user["headers"])
    mixed = (await client.post(f"/api/courses/{course_id}/adaptive-quiz", json={},
                               headers=user["headers"])).json()
    topic_id = next(q["topic_id"] for q in mixed["questions"] if q["topic"] == "Variables")
    fake_ai.responses["quiz"] = {"questions": [ai_question(i) for i in range(3)]}
    quiz = (await client.post(f"/api/courses/{course_id}/adaptive-quiz",
                              json={"topic_id": topic_id, "count": 3},
                              headers=user["headers"])).json()
    assert (quiz["source"], quiz["scope"]) == ("ai", "topic")
    assert '"quiz_scope": "topic"' in fake_ai.calls[-1]["user"]
    fake_ai.responses["quiz"] = {"questions": [ai_question(i, topic="Arrays")
                                               for i in range(3)]}
    remapped = (await client.post(f"/api/courses/{course_id}/adaptive-quiz",
                                  json={"topic_id": topic_id, "count": 3},
                                  headers=user["headers"])).json()
    assert {q["topic"] for q in remapped["questions"]} == {"Variables"}   # tagged to scope
    fake_ai.responses["quiz"] = {"questions": [ai_question(i) for i in range(2)]}  # 2 ≠ 3
    fallback = (await client.post(f"/api/courses/{course_id}/adaptive-quiz",
                                  json={"topic_id": topic_id, "count": 3},
                                  headers=user["headers"])).json()
    assert (fallback["source"], fallback["fallback_reason"]) == ("sample", "rule_violation")
    assert {q["topic"] for q in fallback["questions"]} == {"Variables"}


async def test_scope_quiz_without_material_or_with_ai_off_uses_the_bank(
        client, register, course_with_path, fake_ai):
    user = await register()
    course_id, detail = await course_with_path(user)
    module = detail["modules"][3]                               # no notes, no transcripts
    quiz = (await client.post(f"/api/courses/{course_id}/adaptive-quiz",
                              json={"module_id": module["id"]},
                              headers=user["headers"])).json()
    assert (quiz["source"], quiz["fallback_reason"]) == ("sample", None)
    first = detail["modules"][0]
    await client.post(f"/api/lessons/{first['lessons'][0]['id']}/generate-notes", json={},
                      headers=user["headers"])
    off = (await client.post(f"/api/courses/{course_id}/adaptive-quiz",
                             json={"module_id": first["id"], "use_ai": False},
                             headers=user["headers"])).json()
    assert off["source"] == "sample"
    mixed = (await client.post(f"/api/courses/{course_id}/adaptive-quiz", json={},
                               headers=user["headers"])).json()
    assert mixed["scope"] == "adaptive" and mixed["source"] == "sample"   # FR-4.6 selection
    assert fake_ai.calls == []


async def test_scope_quiz_asking_for_ai_in_mock_mode_says_so(client, register,
                                                             course_with_path):
    user = await register()
    course_id, detail = await course_with_path(user)
    quiz = (await client.post(f"/api/courses/{course_id}/adaptive-quiz",
                              json={"module_id": detail["modules"][0]["id"], "use_ai": True},
                              headers=user["headers"])).json()
    assert (quiz["source"], quiz["fallback_reason"]) == ("sample", "ai_not_configured")


# ---------- Phase 10C: the path's source is recorded (and never guessed) ----------

async def _source(client, user, course_id):
    detail = (await client.get(f"/api/courses/{course_id}", headers=user["headers"])).json()
    listed = next(c for c in (await client.get("/api/courses", headers=user["headers"])).json()
                  if c["id"] == course_id)
    assert (listed["path_source"], listed["path_fallback_reason"]) == (
        detail["path_source"], detail["path_fallback_reason"])      # list and detail agree
    return detail["path_source"], detail["path_fallback_reason"]


async def test_path_source_ai_template_and_fallback_survive_a_refresh(client, register, fake_ai):
    user = await register()
    course = (await client.post("/api/courses", headers=user["headers"], json={
        "title": "Home cooking", "subject": "Cooking"})).json()
    assert await _source(client, user, course["id"]) == (None, None)  # no path yet
    fake_ai.responses["path"] = OUTLINE
    await client.post(f"/api/courses/{course['id']}/generate-path", headers=user["headers"],
                      json={"use_ai": True})
    assert await _source(client, user, course["id"]) == ("ai", None)
    module_id = (await client.get(f"/api/courses/{course['id']}", headers=user["headers"])
                 ).json()["modules"][0]["id"]
    await client.post(f"/api/modules/{module_id}/regenerate", headers=user["headers"])
    assert await _source(client, user, course["id"]) == ("ai", None)  # a module refresh keeps it
    fake_ai.responses["path"] = {"modules": "not a list"}             # invalid AI output
    await client.post(f"/api/courses/{course['id']}/generate-path", headers=user["headers"],
                      json={"use_ai": True, "confirm": True})
    assert await _source(client, user, course["id"]) == ("template", "schema_mismatch")
    await client.post(f"/api/courses/{course['id']}/generate-path", headers=user["headers"],
                      json={"use_ai": False, "confirm": True})
    assert await _source(client, user, course["id"]) == ("template", None)   # rules by choice


async def test_ai_requested_without_groq_is_recorded_as_template_not_ai(client, register):
    user = await register()
    course = (await client.post("/api/courses", headers=user["headers"], json=JS)).json()
    await client.post(f"/api/courses/{course['id']}/generate-path", headers=user["headers"],
                      json={"use_ai": True})
    assert await _source(client, user, course["id"]) == ("template", "ai_not_configured")


async def test_paths_built_before_the_source_was_recorded_stay_unknown(client, register,
                                                                      course_with_path, session):
    """Don't invent metadata: an existing course with path_source NULL is reported as null."""
    from sqlalchemy import update

    from app.models import Course

    user = await register()
    course_id, _ = await course_with_path(user)
    await session.execute(update(Course).where(Course.id == uuid.UUID(course_id))
                          .values(path_source=None, path_fallback_reason=None))  # pre-0007 row
    await session.commit()
    assert await _source(client, user, course_id) == (None, None)
