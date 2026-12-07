import asyncio
import uuid
from datetime import UTC, date, datetime

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.models import ActivityEvent, QuizAttempt, QuizQuestion
from tests.fixtures.factories import BANK_BY_ID, create_quiz

# The first ten questions of the frontend's JavaScript bank, in order:
# js1 Variables, js2 Variables, js3 Functions, js4 Functions, js5 Arrays, js6 Arrays,
# js7 DOM, js8 DOM, js9 Functions, js10 Variables
TEN = [f"js{i}" for i in range(1, 11)]


@pytest.fixture
def quiz_for(build, session):
    async def _make(user, bank_ids=TEN, **extra):
        ids = await build(user, {"M": ["Lesson"]}, **extra)
        quiz = await create_quiz(session, uuid.UUID(ids["course"]),
                                 uuid.UUID(user["user"]["id"]), bank_ids)
        return ids, quiz

    return _make


async def _questions(client, user, quiz_id):
    response = await client.get(f"/api/quizzes/{quiz_id}", headers=user["headers"])
    assert response.status_code == 200, response.text
    return response.json()["questions"]


def _answers(questions, correct: set[int], skip: set[int] = frozenset(), bank_ids=TEN):
    """Answer question i right if i is in `correct`, wrong otherwise; leave `skip` unanswered."""
    result = {}
    for i, (question, bank_id) in enumerate(zip(questions, bank_ids, strict=True)):
        if i in skip:
            continue
        right = BANK_BY_ID[bank_id]["answer"]
        result[question["id"]] = right if i in correct else (right + 1) % len(question["options"])
    return result


async def _submit(client, user, quiz_id, answers, **extra):
    body = {"submission_key": str(uuid.uuid4()), "answers": answers, **extra}
    return await client.post(f"/api/quizzes/{quiz_id}/attempts", json=body,
                             headers=user["headers"])


async def test_get_quiz_hides_answers_and_explanations(client, register, quiz_for):
    user = await register()
    _, quiz = await quiz_for(user)
    questions = await _questions(client, user, quiz.id)
    assert len(questions) == 10
    assert all("correct_answer" not in q and "explanation" not in q for q in questions)
    assert questions[1]["type"] == "true-false" and questions[0]["topic"] == "Variables"


async def test_prd_acceptance_ten_questions_six_correct_is_60(client, register, quiz_for,
                                                              session):
    """F4 acceptance: a 10-question quiz with 6 correct shows 60 %, per-question feedback,
    and updated topic labels."""
    user = await register()
    _, quiz = await quiz_for(user)
    questions = await _questions(client, user, quiz.id)
    response = await _submit(client, user, quiz.id, _answers(questions, correct=set(range(6))))
    assert response.status_code == 201, response.text
    result = response.json()
    assert (result["score"], result["correct"], result["total"]) == (60, 6, 10)

    first, seventh = result["review"][0], result["review"][6]
    assert first["is_correct"] is True and first["correct_answer"] == "1"
    assert first["explanation"].startswith("let is block-scoped")
    assert seventh["is_correct"] is False and seventh["selected"] != seventh["correct_answer"]

    by_topic = {t["topic"]: t for t in result["topic_results"]}
    assert {k: (v["correct"], v["total"]) for k, v in by_topic.items()} == {
        "Variables": (2, 3), "Functions": (2, 3), "Arrays": (2, 2), "DOM": (0, 2)}
    labels = {t["topic"]: t["label"] for t in result["topic_performance"]}
    assert labels == {"Variables": "Needs review", "Functions": "Needs review",
                      "Arrays": "Not enough data", "DOM": "Not enough data"}

    event = await session.scalar(select(ActivityEvent).where(
        ActivityEvent.type == "quiz_submitted"))
    assert event.title == "JavaScript · Mixed practice · 60%"


async def test_unanswered_flagged_then_counted_incorrect(client, register, quiz_for):
    user = await register()
    _, quiz = await quiz_for(user)
    questions = await _questions(client, user, quiz.id)
    answers = _answers(questions, correct=set(range(10)), skip={8, 9})
    flagged = await _submit(client, user, quiz.id, answers)
    assert flagged.status_code == 409
    assert flagged.json()["error"]["code"] == "unanswered_questions"
    assert flagged.json()["error"]["details"] == [questions[8]["id"], questions[9]["id"]]
    confirmed = await _submit(client, user, quiz.id, answers, allow_unanswered=True)
    assert confirmed.status_code == 201 and confirmed.json()["score"] == 80
    assert confirmed.json()["review"][9]["selected"] is None


async def test_double_submission_is_rejected(client, register, quiz_for, session):
    user = await register()
    _, quiz = await quiz_for(user, ["js1", "js2"])
    questions = await _questions(client, user, quiz.id)
    body = {"submission_key": str(uuid.uuid4()), "answers": {q["id"]: 0 for q in questions}}
    url = f"/api/quizzes/{quiz.id}/attempts"
    first = await client.post(url, json=body, headers=user["headers"])
    second = await client.post(url, json=body, headers=user["headers"])
    assert first.status_code == 201 and second.status_code == 409
    assert second.json()["error"] == {**second.json()["error"], "code": "already_submitted",
                                      "details": {"attempt_id": first.json()["id"]}}
    assert await session.scalar(select(func.count(QuizAttempt.id))) == 1


@pytest.mark.parametrize("value", [4, -1, True, "1", 1.0])
async def test_invalid_choice_answers(client, register, quiz_for, value):
    user = await register()
    _, quiz = await quiz_for(user, ["js1"])
    [question] = await _questions(client, user, quiz.id)
    response = await _submit(client, user, quiz.id, {question["id"]: value})
    assert response.status_code == 422


async def test_answer_for_unknown_question(client, register, quiz_for):
    user = await register()
    _, quiz = await quiz_for(user, ["js1"])
    response = await _submit(client, user, quiz.id, {str(uuid.uuid4()): 0})
    assert response.json()["error"]["details"][0]["type"] == "unknown_question"


async def test_prd_acceptance_one_of_four_is_weak(client, register, quiz_for):
    """F4 acceptance: a topic answered correctly 1 of 4 times across recent attempts is
    labelled Weak."""
    user = await register()
    _, quiz = await quiz_for(user, ["js7", "js8"])          # both DOM
    questions = await _questions(client, user, quiz.id)
    dom = ["js7", "js8"]
    await _submit(client, user, quiz.id, _answers(questions, {0}, bank_ids=dom))     # 1 of 2
    result = (await _submit(client, user, quiz.id,
                            _answers(questions, set(), bank_ids=dom))).json()       # 0 of 2
    [topic] = result["topic_performance"]
    assert (topic["topic"], topic["score"], topic["status"], topic["label"]) == (
        "DOM", 25.0, "weak", "Weak")


async def test_only_last_three_attempts_count(client, register, quiz_for):
    user = await register()
    _, quiz = await quiz_for(user, ["js5", "js6"])          # both Arrays
    questions = await _questions(client, user, quiz.id)
    arrays = ["js5", "js6"]
    await _submit(client, user, quiz.id, _answers(questions, set(), bank_ids=arrays))  # 0 of 2
    for _ in range(3):                    # three newer attempts push the 0/2 out of the window
        await _submit(client, user, quiz.id, _answers(questions, {0, 1}, bank_ids=arrays))
    topics = (await client.get(f"/api/courses/{quiz.course_id}/topic-performance",
                               headers=user["headers"])).json()["topics"]
    assert (topics[0]["correct"], topics[0]["total"], topics[0]["label"]) == (6, 6, "Strong")


async def test_attempt_history_and_course_trend(client, register, quiz_for):
    user = await register()
    ids, quiz = await quiz_for(user, ["js1", "js3"])
    questions = await _questions(client, user, quiz.id)
    for correct in ({0}, {0, 1}, set()):
        await _submit(client, user, quiz.id,
                      _answers(questions, correct, bank_ids=["js1", "js3"]))
    history = (await client.get(f"/api/quizzes/{quiz.id}/attempts",
                                headers=user["headers"])).json()
    assert history["trend"] == [50, 100, 0]
    assert [a["score"] for a in history["attempts"]] == [0, 100, 50]    # newest first
    course = (await client.get(f"/api/courses/{ids['course']}/topic-performance",
                               headers=user["headers"])).json()
    assert [a["score"] for a in course["score_trend"]] == [50, 100, 0]
    assert course["score_trend"][0]["quiz_title"] == "JavaScript · Mixed practice"


async def test_quiz_access(client, register, quiz_for, session):
    owner, stranger = await register(), await register()
    _, quiz = await quiz_for(owner, ["js1"])
    for response in [
        await client.get(f"/api/quizzes/{quiz.id}", headers=stranger["headers"]),
        await client.get(f"/api/quizzes/{quiz.id}/attempts", headers=stranger["headers"]),
        await _submit(client, stranger, quiz.id, {}, allow_unanswered=True),
        await client.get(f"/api/courses/{quiz.course_id}/topic-performance",
                         headers=stranger["headers"]),
        await client.get(f"/api/quizzes/{uuid.uuid4()}", headers=owner["headers"]),
    ]:
        assert response.status_code == 404


async def test_shared_course_quizzes_and_private_practice(client, register, quiz_for, session,
                                                         join):
    tutor, learner_a, learner_b = (await register(role="tutor"), await register(),
                                   await register())
    ids, tutor_quiz = await quiz_for(tutor, ["js1"], is_shared=True)
    await join(tutor, ids["course"], learner_a, learner_b)
    # learners can take the tutor's quiz; their attempts stay their own
    await _submit(client, learner_a, tutor_quiz.id, {}, allow_unanswered=True)
    history_b = (await client.get(f"/api/quizzes/{tutor_quiz.id}/attempts",
                                  headers=learner_b["headers"])).json()
    assert history_b["attempts"] == []
    # a learner's own practice quiz in the shared course is private to them
    practice = await create_quiz(session, uuid.UUID(ids["course"]),
                                 uuid.UUID(learner_a["user"]["id"]), ["js2"])
    assert (await client.get(f"/api/quizzes/{practice.id}",
                             headers=learner_a["headers"])).status_code == 200
    assert (await client.get(f"/api/quizzes/{practice.id}",
                             headers=learner_b["headers"])).status_code == 404


async def test_short_answer_questions(client, register, build, session):
    user = await register()
    ids = await build(user, {"M": ["A"]})
    quiz = await create_quiz(session, uuid.UUID(ids["course"]), uuid.UUID(user["user"]["id"]),
                             ["js9"])
    quiz.questions.append(QuizQuestion(position=1, type="short-answer", options=[],
                                       prompt="Scope decided by where code is written?",
                                       correct_answer="lexical scope", explanation="",
                                       topic_id=quiz.questions[0].topic_id))
    await session.commit()
    questions = await _questions(client, user, quiz.id)
    short = questions[1]["id"]
    good = await _submit(client, user, quiz.id, {questions[0]["id"]: 0, short: "  Lexical SCOPE "})
    assert good.json()["score"] == 100
    for bad in (3, "x" * 501):
        response = await _submit(client, user, quiz.id, {questions[0]["id"]: 0, short: bad})
        assert response.status_code == 422, bad
    blank = await _submit(client, user, quiz.id, {questions[0]["id"]: 0, short: "   "})
    assert blank.json()["error"]["code"] == "unanswered_questions"      # blank = unanswered


async def test_database_rejects_a_duplicate_submission_key(register, quiz_for, session):
    user = await register()
    _, quiz = await quiz_for(user, ["js1"])
    key = uuid.uuid4()
    common = {"quiz_id": quiz.id, "user_id": uuid.UUID(user["user"]["id"]),
              "course_id": quiz.course_id, "submission_key": key, "score": 0, "correct": 0,
              "total": 1, "completed_at": datetime.now(UTC), "local_date": date.today()}
    session.add(QuizAttempt(**common))
    await session.commit()
    session.add(QuizAttempt(**common))
    with pytest.raises(IntegrityError):
        await session.commit()
    await session.rollback()


async def test_simultaneous_identical_submissions_create_one_attempt(client, register,
                                                                     quiz_for, session):
    user = await register()
    _, quiz = await quiz_for(user, ["js1"])
    [question] = await _questions(client, user, quiz.id)
    body = {"submission_key": str(uuid.uuid4()), "answers": {question["id"]: 1}}
    url = f"/api/quizzes/{quiz.id}/attempts"
    responses = await asyncio.gather(*[client.post(url, json=body, headers=user["headers"])
                                       for _ in range(3)])
    assert sorted(r.status_code for r in responses) == [201, 409, 409]
    assert await session.scalar(select(func.count(QuizAttempt.id))) == 1


# ---------- Phase 10F: read an attempt back (results after a refresh, timeout recovery) ----------

async def test_an_attempt_reads_back_exactly_as_it_was_submitted(client, register, quiz_for):
    user = await register()
    ids, quiz = await quiz_for(user)
    questions = await _questions(client, user, quiz.id)
    answers = _answers(questions, {0, 1, 2, 3, 4, 5}, skip={9})
    submitted = await _submit(client, user, quiz.id, answers, allow_unanswered=True)
    assert submitted.status_code == 201
    first = submitted.json()
    again = (await client.get(f"/api/quiz-attempts/{first['id']}", headers=user["headers"])).json()
    assert again == first                                   # identical review, labels, score
    assert again["course_id"] == ids["course"]
    assert (again["score"], again["correct"], again["total"]) == (60, 6, 10)
    assert again["review"][9]["selected"] is None           # unanswered stays unanswered


async def test_a_timed_out_submission_is_recovered_through_already_submitted(client, register,
                                                                             quiz_for):
    """The client resends the same key after a timeout: 409 already_submitted points at the
    attempt, which it then reads — no second attempt is ever created."""
    user = await register()
    _, quiz = await quiz_for(user, ["js1", "js2", "js3"])
    questions = await _questions(client, user, quiz.id)
    body = {"submission_key": str(uuid.uuid4()),
            "answers": _answers(questions, {0, 1, 2}, bank_ids=["js1", "js2", "js3"])}
    url = f"/api/quizzes/{quiz.id}/attempts"
    original = (await client.post(url, json=body, headers=user["headers"])).json()
    retry = await client.post(url, json=body, headers=user["headers"])
    assert retry.status_code == 409
    attempt_id = retry.json()["error"]["details"]["attempt_id"]
    assert attempt_id == original["id"]
    recovered = (await client.get(f"/api/quiz-attempts/{attempt_id}",
                                  headers=user["headers"])).json()
    assert recovered["score"] == 100
    history = (await client.get(url, headers=user["headers"])).json()
    assert len(history["attempts"]) == 1


async def test_retaking_keeps_every_attempt(client, register, quiz_for):
    user = await register()
    _, quiz = await quiz_for(user, ["js1", "js2", "js3"])
    questions = await _questions(client, user, quiz.id)
    three = ["js1", "js2", "js3"]
    for right in ({0}, {0, 1}, {0, 1, 2}):
        response = await _submit(client, user, quiz.id, _answers(questions, right, bank_ids=three))
        assert response.status_code == 201
    history = (await client.get(f"/api/quizzes/{quiz.id}/attempts",
                                headers=user["headers"])).json()
    assert history["trend"] == [33, 67, 100]
    for summary in history["attempts"]:                     # each one still readable
        detail = await client.get(f"/api/quiz-attempts/{summary['id']}", headers=user["headers"])
        assert detail.json()["score"] == summary["score"]


async def test_attempts_are_private(client, register, quiz_for):
    owner, stranger = await register(), await register()
    _, quiz = await quiz_for(owner, ["js1"])
    [question] = await _questions(client, owner, quiz.id)
    attempt = (await _submit(client, owner, quiz.id, {question["id"]: 1})).json()
    assert (await client.get(f"/api/quiz-attempts/{attempt['id']}", headers=stranger["headers"])
            ).status_code == 404
    assert (await client.get(f"/api/quiz-attempts/{uuid.uuid4()}", headers=owner["headers"])
            ).status_code == 404
    assert (await client.get(f"/api/quiz-attempts/{attempt['id']}")).status_code == 401


async def test_topic_order_follows_the_questions_on_every_database(client, register, quiz_for):
    """Regression (Phase 10F): topic_results is stored as JSON, and PostgreSQL's JSONB doesn't
    keep key order (it sorts keys by length) while SQLite does. Topic lists must follow the
    questions' order on both: here js1 Variables, js3 Functions, js5 Arrays, js7 DOM."""
    user = await register()
    ids, quiz = await quiz_for(user)
    questions = await _questions(client, user, quiz.id)
    result = (await _submit(client, user, quiz.id, _answers(questions, {0, 2, 4, 6}))).json()
    expected = ["Variables", "Functions", "Arrays", "DOM"]
    assert [t["topic"] for t in result["topic_results"]] == expected
    assert [t["topic"] for t in result["topic_performance"]] == expected
    again = (await client.get(f"/api/quiz-attempts/{result['id']}", headers=user["headers"])).json()
    assert [t["topic"] for t in again["topic_results"]] == expected
    course = (await client.get(f"/api/courses/{ids['course']}/topic-performance",
                               headers=user["headers"])).json()
    assert [t["topic"] for t in course["topics"]] == expected
