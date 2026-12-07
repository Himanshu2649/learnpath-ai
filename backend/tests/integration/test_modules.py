import uuid


async def _course(client, user, **extra):
    body = {"title": "Course", "level": "beginner", **extra}
    return (await client.post("/api/courses", json=body, headers=user["headers"])).json()


async def _module(client, user, course_id, title, position=None):
    body = {"title": title} if position is None else {"title": title, "position": position}
    response = await client.post(f"/api/courses/{course_id}/modules", json=body,
                                 headers=user["headers"])
    assert response.status_code == 201, response.text
    return response.json()


async def _titles(client, user, course_id):
    detail = (await client.get(f"/api/courses/{course_id}", headers=user["headers"])).json()
    return [(m["title"], m["position"]) for m in detail["modules"]]


async def test_create_modules_append_and_insert(client, register):
    user = await register()
    course = await _course(client, user)
    first = await _module(client, user, course["id"], "Basics")
    await _module(client, user, course["id"], "Advanced")
    await _module(client, user, course["id"], "Intro", position=0)
    assert first["locked"] is True and first["lessons"] == []       # manual → locked
    assert await _titles(client, user, course["id"]) == [("Intro", 0), ("Basics", 1),
                                                         ("Advanced", 2)]


async def test_rename_locks_and_explicit_unlock_wins(client, register):
    user = await register()
    course = await _course(client, user)
    module = await _module(client, user, course["id"], "Basics")
    url = f"/api/modules/{module['id']}"
    unlocked = await client.patch(url, json={"locked": False}, headers=user["headers"])
    assert unlocked.json()["locked"] is False
    renamed = await client.patch(url, json={"title": "Foundations"}, headers=user["headers"])
    assert renamed.json() == {**renamed.json(), "title": "Foundations", "locked": True}
    both = await client.patch(url, json={"title": "Start", "locked": False},
                              headers=user["headers"])
    assert both.json()["locked"] is False


async def test_reorder_module_renumbers_without_gaps(client, register):
    user = await register()
    course = await _course(client, user)
    a = await _module(client, user, course["id"], "A")
    await _module(client, user, course["id"], "B")
    await _module(client, user, course["id"], "C")
    response = await client.patch(f"/api/modules/{a['id']}", json={"position": 99},
                                  headers=user["headers"])
    assert response.status_code == 200 and response.json()["position"] == 2
    assert await _titles(client, user, course["id"]) == [("B", 0), ("C", 1), ("A", 2)]


async def test_delete_module_renumbers(client, register):
    user = await register()
    course = await _course(client, user)
    await _module(client, user, course["id"], "A")
    b = await _module(client, user, course["id"], "B")
    await _module(client, user, course["id"], "C")
    assert (await client.delete(f"/api/modules/{b['id']}",
                                headers=user["headers"])).status_code == 204
    assert await _titles(client, user, course["id"]) == [("A", 0), ("C", 1)]


async def test_module_ownership(client, register, join):
    owner, stranger, tutor = await register(), await register(), await register(role="tutor")
    course = await _course(client, owner)
    module = await _module(client, owner, course["id"], "A")
    url = f"/api/modules/{module['id']}"
    assert (await client.patch(url, json={"title": "x"},
                               headers=stranger["headers"])).status_code == 404
    assert (await client.delete(url, headers=stranger["headers"])).status_code == 404
    assert (await client.post(f"/api/courses/{course['id']}/modules", json={"title": "x"},
                              headers=stranger["headers"])).status_code == 404

    shared = await _course(client, tutor, is_shared=True)
    shared_module = await _module(client, tutor, shared["id"], "Tutor module")
    await join(tutor, shared["id"], stranger)
    for response in [
        await client.patch(f"/api/modules/{shared_module['id']}", json={"title": "x"},
                           headers=stranger["headers"]),
        await client.post(f"/api/courses/{shared['id']}/modules", json={"title": "x"},
                          headers=stranger["headers"]),
    ]:
        assert response.status_code == 403          # visible but read-only
    assert (await client.patch(f"/api/modules/{uuid.uuid4()}", json={"title": "x"},
                               headers=owner["headers"])).status_code == 404


async def test_module_validation(client, register):
    user = await register()
    course = await _course(client, user)
    module = await _module(client, user, course["id"], "A")
    for body in [{"title": ""}, {"title": None}, {"position": -1}, {"course_id": course["id"]}]:
        response = await client.patch(f"/api/modules/{module['id']}", json=body,
                                      headers=user["headers"])
        assert response.status_code == 422, body
