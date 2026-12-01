"""Playlist URL validation, entry sorting, module split, templates and AI grouping rules."""

import pytest

from app.services import playlist_service
from app.services.path_generator import generate_path
from app.services.path_structure import prerequisite_violations
from app.services.playlist_service import (
    InvalidPlaylistUrl,
    PlaylistVideo,
    canonical_url,
    module_sizes,
    parse_ai_grouping,
    parse_ai_titles,
    playlist_id,
    sort_entries,
    template_from_videos,
)

# The autouse `playlists` fixture swaps the fetcher out; keep the real one for its own test.
REAL_FETCH = playlist_service.fetch_playlist_entries
REAL_VIDEO_INFO = playlist_service.fetch_video_info
LIST = "PL-osiE80TeTt2d9bfVyTiXJA-UTHn6WwU"


@pytest.mark.parametrize("url", [
    f"https://www.youtube.com/playlist?list={LIST}",
    f"https://youtube.com/playlist?list={LIST}&si=abc",
    f"https://m.youtube.com/playlist?list={LIST}",
    f"https://www.youtube.com/watch?v=YYXdXT2l-Gg&list={LIST}&index=2",
    f"https://youtu.be/YYXdXT2l-Gg?list={LIST}",
    f"  https://music.youtube.com/playlist?list={LIST}  ",
])
def test_supported_playlist_urls(url):
    assert playlist_id(url) == LIST
    assert canonical_url(LIST) == f"https://www.youtube.com/playlist?list={LIST}"


@pytest.mark.parametrize("url, message", [
    (f"http://www.youtube.com/playlist?list={LIST}", "https"),
    (f"https://vimeo.com/showcase/1?list={LIST}", "https YouTube"),
    (f"https://evil.example/playlist?list={LIST}", "https YouTube"),
    ("https://www.youtube.com/watch?v=YYXdXT2l-Gg", "no valid"),
    ("https://www.youtube.com/playlist?list=bad id!", "no valid"),
    ("https://www.youtube.com/playlist?list=RDYYXdXT2l-Gg", "Mix"),
    ("javascript:alert(1)", "https"),
])
def test_unsupported_playlist_urls(url, message):
    with pytest.raises(InvalidPlaylistUrl, match=message):
        playlist_id(url)


def entry(video_id, title="A video", duration=600, **extra):
    return {"id": video_id, "title": title, "duration": duration, **extra}


def test_sort_entries_keeps_available_and_explains_skips():
    contents = sort_entries("  My   course ", [
        entry("aaaaaaaaaaa", "Intro", 615),
        entry("bbbbbbbbbbb", "[Private video]", None),
        entry("ccccccccccc", "[Deleted video]", None),
        entry("ddddddddddd", "Premiere", None, live_status="is_upcoming"),
        entry("eeeeeeeeeee", "Members", 300, availability="subscriber_only"),
        entry("aaaaaaaaaaa", "Intro again", 615),          # duplicate
        entry("not-an-id", "Broken"),
        None,
        entry("fffffffffff", "No duration", None),
        entry("ggggggggggg", "", 60),
    ])
    assert contents.title == "My course"
    assert [(v.video_id, v.minutes) for v in contents.videos] == [
        ("aaaaaaaaaaa", 10.25), ("fffffffffff", None), ("ggggggggggg", 1.0)]
    assert contents.videos[2].title == "Video 10"              # untitled → numbered
    assert contents.videos[0].url == "https://www.youtube.com/watch?v=aaaaaaaaaaa"
    assert [(s.position, s.reason) for s in contents.skipped] == [
        (2, "private"), (3, "deleted"), (4, "upcoming"), (5, "members_only"), (6, "duplicate"),
        (7, "unavailable"), (8, "unavailable")]


def test_empty_playlist_title():
    assert sort_entries("", []).title == "Imported playlist"


@pytest.mark.parametrize("count, sizes", [
    (0, []), (1, [1]), (2, [2]), (8, [8]), (9, [5, 4]), (10, [5, 5]), (17, [6, 6, 5]),
    (100, [8] * 9 + [7] * 4),
])
def test_module_sizes_even_and_within_2_to_8(count, sizes):
    assert module_sizes(count) == sizes and sum(sizes) == count
    if count >= 2:
        assert all(2 <= size <= 8 for size in sizes)          # FR-1.2


def videos(n, minutes=10.0):
    return [PlaylistVideo(f"v{i:010d}", f"Video {i}", f"https://www.youtube.com/watch?v={i}",
                          minutes) for i in range(n)]


def test_template_from_videos_builds_a_path_with_every_rule():
    template = template_from_videos(videos(10, 12.0), "Python Tutorials")
    assert [m["title"] for m in template["modules"]] == ["Part 1", "Part 2"]
    assert template["modules"][0]["topics"] == ["Python Tutorials"]
    modules = generate_path("general", "beginner", template=template)
    lessons = [x for m in modules for x in m.lessons]
    assert [x.title for x in lessons] == [f"Video {i}" for i in range(10)]
    assert {x.minutes for x in lessons} == {23.0}               # 12 × 1.5 + 5
    order = [x.id for x in lessons]
    assert prerequisite_violations(order, {x.id: x.prerequisites for x in lessons}) == []


def test_single_module_uses_the_playlist_title_and_unknown_lengths_are_flagged():
    template = template_from_videos(videos(3, None), "Short course")
    assert [m["title"] for m in template["modules"]] == ["Short course"]
    lessons = generate_path("general", "advanced", template=template)[0].lessons
    assert all(x.duration_unknown and x.minutes == 16.0 for x in lessons)  # 10 × 1.1 + 5


def test_regenerating_from_the_template_matches_lessons_by_video():
    from app.services.path_generator import OldLesson, OldModule

    template = template_from_videos(videos(4), "P")
    first = generate_path("general", "beginner", template=template)
    old = [OldModule(m.id, m.title, False, tuple(OldLesson(x.id, x.title, x.video_url, False)
                                                  for x in m.lessons)) for m in first]
    again = generate_path("general", "beginner", old_modules=old, template=template)
    assert [x.id for m in again for x in m.lessons] == [x.id for m in first for x in m.lessons]
    assert all(x.keep_status for m in again for x in m.lessons)


def grouping(*sizes):
    """B7 compact format: the AI gives only each module's size; order follows from the sizes."""
    return {"modules": [{"title": f"Module {i}", "topics": ["Loops", "loops"], "size": size}
                        for i, size in enumerate(sizes)],
            "prerequisites": ["Basic typing"]}


def test_ai_grouping_accepted():
    groups, prerequisites = parse_ai_grouping(grouping(3, 4), videos(7))
    assert [(g["title"], g["count"], g["topics"]) for g in groups] == [
        ("Module 0", 3, ["Loops"]), ("Module 1", 4, ["Loops"])]
    assert prerequisites == ["Basic typing"]
    template = template_from_videos(videos(7), "P", groups, prerequisites)
    assert [len(m["lessons"]) for m in template["modules"]] == [3, 4]


@pytest.mark.parametrize("data, problem", [
    (grouping(3, 3), "covers 6 of 7"),            # a video would be lost
    (grouping(4, 4), "covers 8 of 7"),            # a video would be used twice / invented
    (grouping(1, 6), "needs 2-8 videos"),
    (grouping(9), "needs 2-8 videos; covers 9 of 7"),
])
def test_ai_grouping_rule_violations(data, problem):
    with pytest.raises(ValueError, match=problem):
        parse_ai_grouping(data, videos(7))


def test_ai_grouping_keeps_every_video_once_in_order():
    """Whatever valid sizes the AI picks, the lessons are the playlist, unchanged."""
    for sizes in [(2, 5), (3, 4), (5, 2), (7,)]:
        groups, _ = parse_ai_grouping(grouping(*sizes), videos(7))
        template = template_from_videos(videos(7), "P", groups)
        lessons = [lesson["title"] for m in template["modules"] for lesson in m["lessons"]]
        assert lessons == [v.title for v in videos(7)]


def test_ai_titles_name_exactly_the_given_modules():
    data = {"modules": [{"title": "Basics", "topics": ["JS", "js"]},
                        {"title": " ", "topics": [" "]}]}
    assert parse_ai_titles(data, [8, 7]) == [
        {"title": "Basics", "topics": ["JS"], "count": 8},
        {"title": "Part 2", "topics": ["Practice"], "count": 7}]
    with pytest.raises(ValueError, match="names 2 of 3 modules"):
        parse_ai_titles(data, [8, 7, 7])


def test_real_fetcher_calls_yt_dlp_in_flat_mode(monkeypatch):
    """The real fetch_playlist_entries with a fake yt_dlp.YoutubeDL (no network)."""
    import yt_dlp

    seen = {}

    class FakeYDL:
        def __init__(self, options):
            seen["options"] = options

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def extract_info(self, url, download):
            seen["url"], seen["download"] = url, download
            return {"title": "T", "entries": [{"id": "a"}, {"id": "b"}, {"id": "c"}]}

    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    title, found = REAL_FETCH(LIST, 2, 10.0)
    assert (title, found) == ("T", [{"id": "a"}, {"id": "b"}])          # capped at max_videos
    assert seen["url"] == canonical_url(LIST) and seen["download"] is False
    assert seen["options"]["extract_flat"] == "in_playlist"
    assert seen["options"]["playlistend"] == 2 and seen["options"]["skip_download"] is True


# ---------- Phase 9: single video links ----------

@pytest.mark.parametrize("url, expected", [
    ("https://www.youtube.com/watch?v=W6NZfCO5SIk", ("youtube", "W6NZfCO5SIk")),
    ("https://youtu.be/W6NZfCO5SIk?t=30", ("youtube", "W6NZfCO5SIk")),
    ("https://m.youtube.com/shorts/W6NZfCO5SIk", ("youtube", "W6NZfCO5SIk")),
    ("https://www.youtube.com/watch?v=W6NZfCO5SIk&list=PLx", ("youtube", "W6NZfCO5SIk")),
    ("https://vimeo.com/76979871", ("vimeo", "76979871")),
    ("https://player.vimeo.com/video/76979871?h=abc", ("vimeo", "76979871")),
])
def test_video_link_canonical_forms(url, expected):
    from app.services.playlist_service import video_link

    link = video_link(url)
    assert (link.provider, link.video_id) == expected
    assert link.url in (f"https://www.youtube.com/watch?v={expected[1]}",
                        f"https://vimeo.com/{expected[1]}")


@pytest.mark.parametrize("url", ["http://vimeo.com/76979871", "https://vimeo.com/abc",
                                 "https://evil.com/watch?v=W6NZfCO5SIk",
                                 "https://www.youtube.com/playlist?list=PLabcdefghij",
                                 "https://player.vimeo.com/video/", "not a url"])
def test_video_link_rejects(url):
    from app.services.playlist_service import InvalidVideoUrl, video_link

    with pytest.raises(InvalidVideoUrl):
        video_link(url)


def test_merge_videos_prefers_learner_values_and_skips_untitled_failures():
    from app.services.playlist_service import merge_videos

    yt = {"provider": "youtube", "title": None, "minutes": None}
    requested = [{**yt, "video_id": "a", "url": "u/a"},
                 {**yt, "video_id": "b", "url": "u/b", "title": "Mine", "minutes": 3},
                 {**yt, "video_id": "c", "url": "u/c"},
                 {"provider": "vimeo", "video_id": "1", "url": "v/1", "title": "V",
                  "minutes": None}]
    fetched = {"a": {"title": " A  title ", "duration": 90}, "b": {"title": "B", "duration": 60},
               "c": "private"}
    merged = merge_videos(requested, fetched)
    assert [(v.title, v.minutes) for v in merged.videos] == [("A title", 1.5), ("Mine", 3),
                                                             ("V", None)]
    assert [(s.position, s.reason) for s in merged.skipped] == [(3, "private")]


def test_real_video_fetcher_reads_each_video_and_reports_failures(monkeypatch):
    """The real fetch_video_info with a fake yt_dlp.YoutubeDL (no network)."""
    import yt_dlp

    seen = {"urls": []}

    class FakeYDL:
        def __init__(self, options):
            seen["options"] = options

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def extract_info(self, url, download, process):
            seen["urls"].append(url)
            if url.endswith("private0001"):
                raise yt_dlp.utils.DownloadError("ERROR: Private video. Sign in")
            if url.endswith("gone0000001"):
                raise yt_dlp.utils.DownloadError("ERROR: Video unavailable")
            return {"title": "Real title", "duration": 125, "formats": ["ignored"]}

    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    found = REAL_VIDEO_INFO(["okvideo0001", "private0001", "gone0000001"], 10.0)
    assert found == {"okvideo0001": {"title": "Real title", "duration": 125},
                     "private0001": "private", "gone0000001": "unavailable"}
    assert seen["urls"][0] == "https://www.youtube.com/watch?v=okvideo0001"
    assert seen["options"]["noplaylist"] is True and seen["options"]["skip_download"] is True
