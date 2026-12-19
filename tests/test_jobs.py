"""Queue without network or models: downloading and reading are replaced."""

from pathlib import Path

import pytest

from unsaid import jobs
from unsaid.core import Result
from unsaid.net import UnsafeURL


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
