"""Queue without network or models: downloading and reading are replaced."""

import sqlite3
from pathlib import Path

import pytest

from unsaid import jobs
from unsaid.core import Result
from unsaid.net import HostNotResolved, UnsafeURL


@pytest.fixture
def q(tmp_path, monkeypatch):
    monkeypatch.setenv("UNSAID_HOME", str(tmp_path / "home"))
    return jobs.Queue()


def _result(src: str) -> Result:
    return Result(
        schema="unsaid/1",
        source=src,
        sha256="ab" * 32,
        kind="video",
        duration=1.0,
        language="en",
        transcript="hello",
        segments=[],
        screen_texts=[],
        only_on_screen=[],
        timeline=[],
        meta={},
    )


def test_links_in_text():
    text = "Look:\n\nhttps://vm.tiktok.com/AAA/\n\n(https://vm.tiktok.com/BBB/), and more."
    assert jobs.links_in_text(text) == ["https://vm.tiktok.com/AAA/", "https://vm.tiktok.com/BBB/"]


def test_add_without_duplicates(q):
    assert q.add(["https://a.example/1", "https://a.example/2"]) == (2, 0)
    assert q.add(["https://a.example/1"]) == (0, 1)
    assert q.counts()["pending"] == 2


def test_run_with_error_duplicate_and_done(q, tmp_path, monkeypatch):
    loaded = {"https://x/ok": "tiktok:1", "https://x/same": "tiktok:1", "https://x/broken": None}

    def download(url, target, claim):
        if loaded[url] is None:
            raise RuntimeError("404")
        if not claim(loaded[url]):
            raise jobs.Duplicate(loaded[url])
        target.mkdir(parents=True, exist_ok=True)
        f = target / "v.mp4"
        f.write_bytes(b"x")
        return f, loaded[url]

    monkeypatch.setattr(jobs, "download", download)
    monkeypatch.setattr("unsaid.core.read", lambda p, **kw: _result(str(p)))
    q.add(["https://x/broken", "https://x/ok", "https://x/same"])

    out = tmp_path / "out"
    assert jobs.work(q, out) == 1
    z = q.counts()
    assert (z["done"], z["duplicate"], z["failed"], z["pending"]) == (1, 1, 1, 0)
    broken = q.jobs("failed")[0]
    assert broken.attempts == jobs.MAX_ATTEMPTS and "404" in broken.error
    done = q.jobs("done")[0]
    assert done.input == "https://x/ok" and Path(done.result).exists()
    assert '"url": "https://x/ok"' in (out / "index.jsonl").read_text()
    # the download is gone once the result exists, and the duplicate was never stored
    assert done.media is None and not (jobs.home() / "media" / str(done.id)).exists()
    dup = q.jobs("duplicate")[0]
    assert not (jobs.home() / "media" / str(dup.id)).exists()

    assert q.retry() == 1 and q.counts()["pending"] == 1


def test_refused_link_fails_at_once(q, tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "download", lambda url, target, claim=None: (_ for _ in ()).throw(UnsafeURL("private")))
    q.add(["https://x/1"])
    jobs.work(q, tmp_path / "out")
    j = q.jobs("failed")[0]
    assert j.attempts == 1 and j.error.startswith("Refused")


def test_interrupted_run_is_reopened(q):
    q.add(["https://x/1"])
    j = q.next()
    assert j.state == "running" and q.next() is None
    assert q.recover() == 1 and q.counts()["pending"] == 1


def test_a_job_that_kills_the_worker_is_given_up(q, tmp_path, monkeypatch):
    """Out of memory: the process is gone, Docker starts it again, and the same video is next."""

    class Killed(BaseException):
        pass

    def read(p, **kw):
        if "killer" in str(p):
            raise Killed
        return _result(str(p))

    def fake_download(url, target, claim=None):
        target.mkdir(parents=True, exist_ok=True)
        f = target / (url.rsplit("/", 1)[-1] + ".mp4")
        f.write_bytes(b"x")
        return f, url

    monkeypatch.setattr(jobs, "download", fake_download)
    monkeypatch.setattr("unsaid.core.read", read)
    q.add(["https://x/killer", "https://x/ok"])
    kills = 0
    for _ in range(10):
        try:
            jobs.work(q, tmp_path / "out")
            break
        except Killed:
            kills += 1
            j = q.get(1)
            assert j.state == "running"  # nothing was cleaned up
    assert kills == jobs.MAX_ATTEMPTS
    assert q.get(1).state == "failed" and "memory" in q.get(1).error and q.get(2).state == "done"
    assert not (jobs.home() / "media" / "1").exists()
    assert q.retry() == 1 and q.get(1).attempts == 0


def test_failed_attempts_are_not_counted_as_crashes(q):
    q.add(["https://x/1"])
    q.update(1, attempts=2, error="site busy")
    q.next()
    assert q.give_up() == [] and q.recover() == 1 and q.get(1).attempts == 2


def test_only_links_wait_before_a_retry(q, tmp_path, monkeypatch):
    waits = []
    monkeypatch.setattr(jobs, "RETRY_WAITS", (30, 180))
    postpone = q.postpone
    monkeypatch.setattr(q, "postpone", lambda i, s: (waits.append(s), postpone(i, 0)))
    monkeypatch.setattr(jobs, "download", lambda url, target, claim=None: 1 / 0)
    q.add([str(tmp_path / "missing.png")])
    jobs.work(q, tmp_path / "out")
    assert waits == [0, 0]
    q.add(["https://x/1"])
    jobs.work(q, tmp_path / "out")
    assert waits[2:] == [30, 180]


def test_a_clean_stop_does_not_count_as_an_attempt(q, tmp_path, monkeypatch):
    def stopped(p, **kw):
        raise KeyboardInterrupt

    f = tmp_path / "image.png"
    f.write_bytes(b"x")
    monkeypatch.setattr("unsaid.core.read", stopped)
    q.add([str(f)])
    for _ in range(5):
        with pytest.raises(KeyboardInterrupt):
            jobs.work(q, tmp_path / "out")
    assert q.get(1).state == "pending" and q.get(1).attempts == 0


def test_a_failed_job_waits_before_the_next_attempt(q):
    q.add(["https://x/1", "https://x/2"])
    j = q.next()
    q.update(j.id, state="pending")
    q.postpone(j.id, 60)
    assert q.next().id == 2 and q.next() is None  # the first one is not due yet
    assert 55 < q.next_in() <= 60
    q.update(1, state="failed")
    q.retry()  # asked for by hand: at once
    assert q.next_in() == 0 and q.next().id == 1 and q.next_in() is None


def test_an_older_queue_file_is_upgraded(tmp_path):
    db = tmp_path / "old.db"
    con = sqlite3.connect(db)
    con.execute(
        "CREATE TABLE jobs (id INTEGER PRIMARY KEY, input TEXT NOT NULL UNIQUE, key TEXT UNIQUE, "
        "state TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0, media TEXT, result TEXT, "
        "error TEXT, position REAL NOT NULL, created REAL NOT NULL, updated REAL NOT NULL)"
    )
    insert = "INSERT INTO jobs (input, position, created, updated) VALUES (?, 1, 1, 1)"
    con.execute(insert, ("https://x/1",))
    con.commit()
    with jobs.Queue(db) as q, jobs.Queue(db):
        con.execute(insert, ("https://x/2",))  # a worker that still runs the older version
        con.commit()
        assert q.next().id == 1 and q.next().id == 2
    con.close()


def test_local_file(q, tmp_path, monkeypatch):
    f = tmp_path / "image.png"
    f.write_bytes(b"x")
    monkeypatch.setattr("unsaid.core.read", lambda p, **kw: _result(str(p)))
    q.add([str(f), str(tmp_path / "missing.png")])
    assert jobs.work(q, tmp_path / "out") == 1


def test_update_rejects_unknown_columns(q):
    q.add(["https://x/1"])
    with pytest.raises(ValueError):
        q.update(1, **{"state = 'done', input": "x"})


def test_status_markdown(q, tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "download", lambda url, target, claim=None: (_ for _ in ()).throw(RuntimeError("gone")))
    q.add(["https://x/1", "https://x/2"])
    jobs.work(q, tmp_path / "out", status_file=tmp_path / "s.md")
    jobs.write_status(q, tmp_path / "s.md")
    md = (tmp_path / "s.md").read_text()
    assert "0 of 2 done" in md and "### Failed (2)" in md and "RuntimeError: gone" in md


def test_download_checks_url_first(tmp_path):
    with pytest.raises(UnsafeURL):
        jobs.download("http://127.0.0.1/video.mp4", tmp_path)


def test_failed_job_moves_behind_the_others(q, tmp_path, monkeypatch):
    seen = []

    def download(url, target, claim):
        seen.append(url)
        if url.endswith("flaky"):
            raise RuntimeError("timeout")
        target.mkdir(parents=True, exist_ok=True)
        f = target / "v.mp4"
        f.write_bytes(b"x")
        return f, url

    monkeypatch.setattr(jobs, "download", download)
    monkeypatch.setattr("unsaid.core.read", lambda p, **kw: _result(str(p)))
    q.add(["https://x/flaky", "https://x/a", "https://x/b"])
    jobs.work(q, tmp_path / "out")
    assert seen[:3] == ["https://x/flaky", "https://x/a", "https://x/b"]
    assert [j.input for j in q.jobs("done")] == ["https://x/a", "https://x/b"]


def test_queue_is_a_context_manager(tmp_path):
    with jobs.Queue(tmp_path / "q.db") as q:
        q.add(["https://x/1"])
    with jobs.Queue(tmp_path / "q.db") as q:
        assert q.counts()["pending"] == 1


def test_duplicate_is_recognised_before_downloading(tmp_path):
    with jobs.Queue(tmp_path / "q.db") as q:
        q.add(["https://www.tiktok.com/@a/video/123", "https://www.tiktok.com/@b/video/123?lang=en"])
        assert q.remember_key(1, "tiktok:123")
        # no network needed: the video id in the link is enough to stop before any request
        with pytest.raises(jobs.Duplicate):
            url = "https://www.tiktok.com/@b/video/123?lang=en"
            jobs._download(url, tmp_path / "m", lambda k: q.remember_key(2, k))


def test_keep_media(q, tmp_path, monkeypatch):
    monkeypatch.setenv("UNSAID_KEEP_MEDIA", "1")

    def download(url, target, claim):
        target.mkdir(parents=True, exist_ok=True)
        (target / "v.mp4").write_bytes(b"x")
        return target / "v.mp4", "x:1"

    monkeypatch.setattr(jobs, "download", download)
    monkeypatch.setattr("unsaid.core.read", lambda p, **kw: _result(str(p)))
    q.add(["https://x/1"])
    jobs.work(q, tmp_path / "out")
    assert (jobs.home() / "media" / "1" / "v.mp4").exists()


@pytest.mark.parametrize(
    ("url", "allowed"),
    [
        ("https://p16-common-sign.tiktokcdn-us.com/a.jpeg", True),
        ("https://p16-common-sign.tiktokcdn-eu.com/a.jpeg", True),  # what TikTok serves in Europe
        ("https://tiktokcdn-eu.com.example.org/a.jpeg", False),
        ("https://eviltiktokcdn-eu.com/a.jpeg", False),
    ],
)
def test_tiktok_image_hosts(url, allowed):
    assert jobs._is_tiktok(url) is allowed


def test_channel_from_download_info():
    from unsaid.jobs import _channel

    assert _channel({"uploader": "aniakubow", "uploader_id": "6812345678"}) == "aniakubow"  # TikTok
    assert _channel({"uploader": "Fireship", "uploader_id": "@Fireship"}) == "Fireship"  # YouTube handle
    assert _channel({"uploader_id": "123"}) is None and _channel({}) is None


class _FakeYDL:
    """yt-dlp stand-in: extract_info returns `info` or raises `error`; downloading writes a video file."""

    info: dict | None = None
    error: Exception | None = None

    def __init__(self, opts):
        self.target = Path(opts["outtmpl"]).parent

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def extract_info(self, url, download=False):
        if self.error:
            raise self.error
        return dict(self.info, webpage_url=url)

    def process_ie_result(self, info, download=True):
        f = self.target / f"{info['id']}.mp4"
        f.write_bytes(b"video")
        return {**info, "requested_downloads": [{"filepath": str(f)}]}


@pytest.fixture
def fake_ytdlp(monkeypatch):
    import yt_dlp

    _FakeYDL.info, _FakeYDL.error = None, None
    monkeypatch.setattr(yt_dlp, "YoutubeDL", _FakeYDL)
    photos = []

    def fake_photos(url, tid, target):
        photos.append(url)
        folder = target / tid
        folder.mkdir(parents=True)
        return folder

    monkeypatch.setattr(jobs, "_download_photos", fake_photos)
    return photos


def test_slide_post_linked_as_video_is_read_as_slides(fake_ytdlp, tmp_path):
    """#21: yt-dlp finds only the sound of a slide post behind a /video/ link."""
    _FakeYDL.info = {"id": "765", "extractor_key": "TikTok", "formats": [{"vcodec": "none", "ext": "mp3"}]}
    path, key = jobs._download("https://www.tiktok.com/@jek.notes/video/765?lang=en", tmp_path / "m", lambda k: True)
    assert path.is_dir() and key == "tiktok:765"
    assert fake_ytdlp == ["https://www.tiktok.com/@jek.notes/photo/765"]


def test_slide_post_without_sound_is_read_as_slides(fake_ytdlp, tmp_path):
    import yt_dlp

    _FakeYDL.error = yt_dlp.utils.DownloadError("ERROR: [TikTok] 765: No video formats found!")
    path, key = jobs._download("https://www.tiktok.com/@/video/765", tmp_path / "m", lambda k: True)
    assert path.is_dir() and key == "tiktok:765"
    assert fake_ytdlp == ["https://www.tiktok.com/@_/photo/765"]  # favorites' links carry no user name


def test_real_video_keeps_the_video_path(fake_ytdlp, tmp_path):
    _FakeYDL.info = {
        "id": "766",
        "extractor_key": "TikTok",
        "formats": [{"vcodec": "none", "ext": "m4a"}, {"vcodec": "h264", "width": 576, "ext": "mp4"}],
    }
    path, key = jobs._download("https://www.tiktok.com/@a/video/766", tmp_path / "m", lambda k: True)
    assert path.name == "766.mp4" and key == "tiktok:766" and fake_ytdlp == []


def test_audio_only_needs_formats():
    assert not jobs._audio_only({}) and not jobs._audio_only({"formats": []})
    assert jobs._audio_only({"formats": [{"vcodec": "none"}, {"acodec": "mp4a"}]})
    assert not jobs._audio_only({"formats": [{"vcodec": None, "width": 720}]})


def test_final_failure_frees_the_content_key(q, tmp_path, monkeypatch):
    def download(url, target, claim):
        claim("tiktok:42")
        raise RuntimeError("network down")

    monkeypatch.setattr(jobs, "download", download)
    q.add(["https://www.tiktok.com/@a/video/42"])
    for _ in range(jobs.MAX_ATTEMPTS):
        jobs.work(q, tmp_path / "out")
    assert q.get(1).state == "failed"
    q.add(["https://www.tiktok.com/@b/video/42"])
    assert q.remember_key(2, "tiktok:42")  # the other link to the same video is not a duplicate
    assert q.reopen(1) and q.get(1).state == "pending" and not q.reopen(1)


@pytest.mark.parametrize("live", [{"is_live": True}, {"live_status": "is_live"}, {"live_status": "is_upcoming"}])
def test_a_livestream_is_refused_and_the_next_job_starts(q, fake_ytdlp, tmp_path, monkeypatch, live):
    """#53: a stream has no length, so it was recorded without end."""
    monkeypatch.setattr(jobs, "check_url", lambda url: url)
    monkeypatch.setattr("unsaid.core.read", lambda p, **kw: _result(str(p)))
    _FakeYDL.info = {"id": "1", "extractor_key": "Twitch", **live}
    ok = tmp_path / "ok.png"
    ok.write_bytes(b"x")
    q.add(["https://www.twitch.tv/x", str(ok)])
    assert jobs.work(q, tmp_path / "out") == 1
    j = q.get(1)
    assert (j.state, j.attempts) == ("failed", 1) and j.error.startswith("Refused: livestreams are not supported")
    assert q.get(2).state == "done"


def test_a_download_ends_at_the_size_limit(tmp_path, monkeypatch):
    monkeypatch.setenv("UNSAID_MAX_DOWNLOAD_MB", "1")
    (hook,) = jobs._ytdlp_options(tmp_path)["progress_hooks"]
    hook({"filename": "v.mp4", "downloaded_bytes": 700_000})
    hook({"filename": "v.mp4", "downloaded_bytes": 800_000})  # the same file grows
    with pytest.raises(UnsafeURL, match="larger than 1 MB"):  # picture and sound are two files
        hook({"filename": "a.m4a", "downloaded_bytes": 300_000})


@pytest.fixture
def no_model(monkeypatch):
    """The speech model cannot be loaded; `state["broken"] = False` repairs it."""
    state = {"broken": True, "calls": 0}

    def transcribe(*a, **kw):
        state["calls"] += 1
        if state["broken"]:
            raise OSError("We couldn't connect to 'https://huggingface.co'")
        return [], "en"

    monkeypatch.setattr("unsaid.speech.transcribe", transcribe)
    monkeypatch.setattr("unsaid.video.read_video", lambda *a, **kw: ([_overlay("today I show five tools")], 1))
    monkeypatch.setattr("unsaid.video.duration", lambda *a: 5.0)
    return state


def _overlay(text):
    from types import SimpleNamespace

    return SimpleNamespace(text=text, start=0.0, end=4.0, confidence=0.9, y=0.5, busy=False)


def test_failed_speech_recognition_is_tried_again(q, tmp_path, monkeypatch, no_model):
    """#54: the model download broke, and every subtitle was shown as never said."""
    monkeypatch.setenv("UNSAID_CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr(jobs, "RETRY_WAITS", (0, 0))
    f = tmp_path / "clip.mp4"
    f.write_bytes(b"x")
    q.add([str(f)])
    seen = []
    postpone = q.postpone
    monkeypatch.setattr(q, "postpone", lambda i, s: (seen.append((q.get(i).state, q.get(i).error)), postpone(i, s)))
    jobs.work(q, tmp_path / "out")
    assert len(seen) == 2 and all(s == "pending" and e.startswith("Speech not read: OSError") for s, e in seen)
    j = q.get(1)
    assert j.state == "done" and no_model["calls"] == jobs.MAX_ATTEMPTS  # the texts on screen are kept
    md = Path(j.result).read_text("utf-8")
    assert "> Speech not read" in md and "## On screen" in md and "Only on screen" not in md

    no_model["broken"] = False
    assert q.read_again(1) and not q.read_again(1)
    jobs.work(q, tmp_path / "out")
    md = Path(q.get(1).result).read_text("utf-8")
    assert "Speech not read" not in md and "## Only on screen" in md


def test_a_failed_second_reading_keeps_the_first_result(q, tmp_path, monkeypatch):
    out = tmp_path / "out"
    monkeypatch.setattr("unsaid.core.read", lambda p, **kw: _result(str(p)))
    f = tmp_path / "a.png"
    f.write_bytes(b"x")
    q.add([str(f)])
    jobs.work(q, out)
    before = q.get(1).result
    f.unlink()
    assert q.read_again(1)
    jobs.work(q, out)
    j = q.get(1)
    assert (j.state, j.result) == ("done", before) and "FileNotFoundError" in j.error


@pytest.mark.parametrize("text", ["This live event will begin in 3 hours.", "Premieres in 20 minutes"])
def test_an_announced_stream_is_refused_too(fake_ytdlp, tmp_path, text):
    import yt_dlp

    _FakeYDL.error = yt_dlp.utils.DownloadError(f"ERROR: [youtube] abc: {text}")
    with pytest.raises(UnsafeURL, match="livestreams"):
        jobs._download("https://youtu.be/abc", tmp_path / "m", lambda k: True)


def test_reading_again_can_be_taken_back(q, tmp_path):
    q.add(["https://x/1", "https://x/2"])
    q.update(1, state="done", result=str(tmp_path / "r.md"))
    assert not q.cancel_again(1) and not q.cancel_again(2)
    q.read_again(1)
    assert q.cancel_again(1) and q.get(1).state == "done" and q.get(2).state == "pending"


# ---------------------------------------------------------------- no network, duplicates, uploads


def _fetch(url, target, claim=None, key=None):
    if claim and not claim(key or url):
        raise jobs.Duplicate(key or url)
    target.mkdir(parents=True, exist_ok=True)
    f = target / "v.mp4"
    f.write_bytes(b"x")
    return f, key or url


def test_links_wait_while_there_is_no_network(q, tmp_path, monkeypatch):
    network = {"up": False}

    def download(url, target, claim=None):
        if not network["up"]:
            raise HostNotResolved("cannot resolve x")
        return _fetch(url, target, claim)

    pauses = []

    def sleep(s):
        pauses.append(s)
        waiting = q.jobs("pending")
        assert len(waiting) == 200 and all(j.attempts == 0 for j in waiting)
        assert waiting[0].error.startswith("No network") and q.counts()["done"] == 1  # the file did not wait
        network["up"] = len(pauses) == 3
        q.con.execute("UPDATE jobs SET not_before = 0")

    monkeypatch.setattr(jobs, "download", download)
    monkeypatch.setattr(jobs, "online", lambda: network["up"])
    monkeypatch.setattr(jobs.time, "sleep", sleep)
    monkeypatch.setattr("unsaid.core.read", lambda p, **kw: _result(str(p)))
    f = tmp_path / "own.mp4"
    f.write_bytes(b"x")
    q.add([f"https://x/{n}" for n in range(200)] + [str(f)])
    assert jobs.work(q, tmp_path / "out") == 201
    assert len(pauses) == 3 and all(p > 0 for p in pauses)
    assert q.get(1).error is None


def test_a_site_that_does_not_exist_fails_after_three_attempts(q, tmp_path, monkeypatch):
    def download(url, target, claim=None):
        raise HostNotResolved("cannot resolve typo.example")

    monkeypatch.setattr(jobs, "download", download)
    q.add(["https://typo.example/1"])
    jobs.work(q, tmp_path / "out")
    j = q.get(1)
    assert (j.state, j.attempts) == ("failed", 3) and "cannot resolve" in j.error and "Refused" not in j.error


def test_duplicates_get_their_turn_when_the_other_link_fails(q, tmp_path, monkeypatch):
    def download(url, target, claim=None):
        r = _fetch(url, target, claim, key="tiktok:1")
        if url.endswith("/a"):
            raise RuntimeError("gone")
        return r

    monkeypatch.setattr(jobs, "download", download)
    monkeypatch.setattr("unsaid.core.read", lambda p, **kw: _result(str(p)))
    q.add(["https://x/a", "https://x/b", "https://x/c"])
    jobs.work(q, tmp_path / "out")
    assert [q.get(i).state for i in (1, 2, 3)] == ["failed", "done", "duplicate"]
    # the same when it is removed from the library
    assert q.remove(2) and q.get(3).state == "pending"
    jobs.work(q, tmp_path / "out")
    assert q.get(3).state == "done"


def test_adding_a_link_again_revives_it_only_when_nothing_else_covers_it(q):
    q.add(["https://x/a", "https://x/b"])
    q.remember_key(1, "tiktok:1")
    q.mark_duplicate(2, "tiktok:1")
    assert q.add(["https://x/b"]) == (0, 1) and q.get(2).state == "duplicate"
    q.con.execute("UPDATE jobs SET twin = NULL WHERE id = 2")  # from before the key was remembered
    assert q.add(["https://x/b", "https://x/b"]) == (1, 1) and q.get(2).state == "pending"
    q.fail(1, "gone")
    assert q.add(["https://x/a"]) == (1, 0) and (q.get(1).state, q.get(1).error) == ("pending", None)


def test_a_duplicate_of_a_job_that_was_just_removed_is_tried_again(q):
    q.add(["https://x/b"])
    q.next()
    q.mark_duplicate(1, "tiktok:1")
    assert q.get(1).state == "pending"


def test_uploads_go_once_they_are_read(q, tmp_path, monkeypatch):
    folder = jobs.upload_dir() / "20261227-1"
    slides = jobs.upload_dir() / "20261227-2"
    folder.mkdir(parents=True)
    slides.mkdir()
    own = tmp_path / "own.mp4"
    files = [folder / "a.mp4", folder / "silent.mp4", slides / "1.png", slides / "2.png", own]
    for f in files:
        f.write_bytes(b"x")

    def read(p, **kw):
        r = _result(str(p))
        r.sha256 = Path(p).stem.ljust(64, "0")
        if Path(p).name == "silent.mp4":
            r.meta["transcript_error"] = "no model"
        return r

    monkeypatch.setattr("unsaid.core.read", read)
    q.add([str(f) for f in (files[0], files[1], slides, own)])
    jobs.work(q, tmp_path / "out")
    assert q.counts()["done"] == 4 and own.exists()
    assert [p.name for p in jobs.upload_dir().rglob("*")] == ["20261227-1", "silent.mp4"]  # needed for "Read again"
    assert jobs.title(q.get(3)) == "Slide set · 2 images (1.png …)"

    monkeypatch.setenv("UNSAID_KEEP_MEDIA", "1")
    folder.mkdir(exist_ok=True)
    files[0].write_bytes(b"x")
    q.update(1, state="pending")
    jobs.work(q, tmp_path / "out")
    assert files[0].exists()


def test_drop_upload_touches_nothing_else(tmp_path):
    f = tmp_path / "mine" / "clip.mp4"
    f.parent.mkdir()
    f.write_bytes(b"x")
    jobs.upload_dir().mkdir(parents=True)
    for p in (f, jobs.upload_dir(), jobs.upload_dir() / ".." / ".." / "mine" / "clip.mp4", jobs.upload_dir() / "gone"):
        jobs.drop_upload(p)
    assert f.exists() and jobs.upload_dir().exists()


def test_a_dead_link_does_not_wait_for_the_network(q, tmp_path, monkeypatch):
    """A server on the local network answers while names on the internet do not resolve."""

    def download(url, target, claim=None):
        if url.endswith("/dead"):
            raise RuntimeError("HTTP Error 404: Not Found")
        return _fetch(url, target, claim)

    monkeypatch.setattr(jobs, "download", download)
    monkeypatch.setattr(jobs, "online", lambda: False)
    monkeypatch.setattr("unsaid.core.read", lambda p, **kw: _result(str(p)))
    q.add(["http://nas/dead", "http://nas/good"])
    assert jobs.work(q, tmp_path / "out") == 1
    assert (q.get(1).state, q.get(1).attempts, q.get(2).state) == ("failed", 3, "done")


def test_offline_puts_the_link_behind_the_others(q):
    q.add(["https://x/1", "https://x/2"])
    q.next()
    q.offline(1, "No network")
    q.con.execute("UPDATE jobs SET not_before = 0")
    assert q.next().id == 2


def test_a_kept_download_is_not_read_twice(q, tmp_path, monkeypatch):
    broken = {"on": True}

    def read(p, **kw):
        if broken["on"] and Path(p).parent.name == "1":
            raise RuntimeError("broken")
        return _result(str(p))

    monkeypatch.setattr(jobs, "download", lambda url, target, claim=None: _fetch(url, target, claim, key="yt:same"))
    monkeypatch.setattr("unsaid.core.read", read)
    q.add(["https://x/a", "https://x/b"])
    jobs.work(q, tmp_path / "out")
    assert (q.get(1).state, q.get(2).state) == ("failed", "done") and q.get(1).media
    broken["on"] = False
    q.add(["https://x/a"])
    jobs.work(q, tmp_path / "out")
    assert (q.get(1).state, q.get(2).state) == ("duplicate", "done")


def test_a_stop_after_the_result_is_written_changes_nothing(q, tmp_path, monkeypatch):
    def stopped(_source):
        raise KeyboardInterrupt

    f = tmp_path / "image.png"
    f.write_bytes(b"x")
    monkeypatch.setattr("unsaid.core.read", lambda p, **kw: _result(str(p)))
    monkeypatch.setattr(jobs, "drop_upload", stopped)
    q.add([str(f)])
    with pytest.raises(KeyboardInterrupt):
        jobs.work(q, tmp_path / "out")
    assert q.get(1).state == "done"
