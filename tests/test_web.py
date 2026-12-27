"""Web UI without models: queue, uploads, result pages and the request guards."""

import json
import os
import re
import shutil
from importlib import resources
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from unsaid import jobs, web
from unsaid.web import _safe_name, app

H = {"X-Unsaid": "1"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("UNSAID_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("UNSAID_OUTPUT", str(tmp_path / "out"))
    return TestClient(app(), base_url="http://localhost")


def test_page_and_links(client):
    r = client.get("/")
    assert "Add links" in r.text and "script-src 'self'" in r.headers["content-security-policy"]
    text = "see https://vm.tiktok.com/abc/ and https://vm.tiktok.com/abc/"
    r = client.post("/api/links", json={"text": text}, headers=H)
    assert r.json() == {"new": 1, "already_queued": 1}
    assert client.post("/api/links", json={"text": "no link"}, headers=H).status_code == 400
    d = client.get("/api/status").json()
    assert d["counts"]["pending"] == 1 and d["jobs"][0]["input"] == "https://vm.tiktok.com/abc/"


def test_changes_need_the_page_header(client):
    assert client.post("/api/links", json={"text": "https://a.example/1"}).status_code == 403
    evil = {**H, "Origin": "https://evil.example"}
    assert client.post("/api/links", json={"text": "https://a.example/1"}, headers=evil).status_code == 403
    same = {**H, "Origin": "http://localhost"}
    assert client.post("/api/links", json={"text": "https://a.example/1"}, headers=same).status_code == 200


def test_unknown_host_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("UNSAID_HOME", str(tmp_path / "home"))
    c = TestClient(app(), base_url="http://attacker.example")
    assert c.get("/api/status").status_code == 421


def test_password(tmp_path, monkeypatch):
    monkeypatch.setenv("UNSAID_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("UNSAID_PASSWORD", "s3cret")
    c = TestClient(app(), base_url="http://localhost")
    assert c.get("/").status_code == 401
    assert c.get("/", auth=("x", "wrong")).status_code == 401
    assert c.get("/", auth=("x", "s3cret")).status_code == 200


def test_wrong_passwords_are_limited(tmp_path, monkeypatch):
    monkeypatch.setenv("UNSAID_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("UNSAID_PASSWORD", "s3cret")
    web = app()
    mine = TestClient(web, base_url="http://localhost")
    cookie = mine.get("/", auth=("x", "s3cret")).headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert mine.get("/").status_code == 401  # the cookie does not replace the password

    other = TestClient(web, base_url="http://localhost")
    for _ in range(30):  # without a password: any website can cause this, so it does not count
        assert other.get("/").status_code == 401
    assert [other.get("/", auth=("x", "wrong")).status_code for _ in range(11)] == [401] * 10 + [429]
    right = other.get("/", auth=("x", "s3cret"))
    assert right.status_code == 429 and right.headers["retry-after"] == "60" and "set-cookie" not in right.headers
    assert mine.get("/", auth=("x", "s3cret")).status_code == 200  # a browser that was signed in stays so
    for guess in ("wrong", "s3cret"):  # /health is open, so it must not tell which one is right
        r = other.get("/health", auth=("x", guess))
        assert r.status_code == 200 and "set-cookie" not in r.headers


def test_refused_requests_have_the_security_headers(tmp_path, monkeypatch):
    monkeypatch.setenv("UNSAID_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("UNSAID_PASSWORD", "s3cret")
    web = app()
    local = TestClient(web, base_url="http://localhost")
    for r in (
        local.get("/"),
        TestClient(web, base_url="http://attacker.example").get("/"),
        local.post("/api/links", json={"text": "x"}, auth=("x", "s3cret")),
        local.post("/api/inbox", json={}),
    ):
        assert r.status_code in (401, 403, 404, 421)
        assert r.headers["x-frame-options"] == "DENY" and r.headers["cache-control"] == "no-store"
        assert "require-trusted-types-for 'script'" in r.headers["content-security-policy"]


@pytest.mark.parametrize(
    ("password", "hosts", "words"),
    [
        (None, "localhost,127.0.0.1", []),
        (None, "localhost,my-pc.local", ["no UNSAID_PASSWORD"]),
        (None, "*", ["no UNSAID_PASSWORD"]),
        ("pass123", "localhost", ["shorter than 15"]),
        ("correct horse battery", "my-pc.local", []),
    ],
)
def test_risky_settings_are_named_at_the_start(tmp_path, monkeypatch, capsys, password, hosts, words):
    monkeypatch.setenv("UNSAID_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("UNSAID_WEB_HOSTS", hosts)
    if password:
        monkeypatch.setenv("UNSAID_PASSWORD", password)
    app()
    err = capsys.readouterr().err
    assert all(w in err for w in words) and bool(err) == bool(words)
    assert not password or password not in err


def test_too_large_requests_are_refused_before_reading(client, monkeypatch):
    big = {**H, "Content-Type": "application/json", "Content-Length": str(3 * 1024 * 1024)}
    assert client.post("/api/links", content=b"{}", headers=big).status_code == 413
    huge = {**H, "Content-Length": str(400 * 1024 * 1024)}
    assert client.post("/api/favorites/import", content=b"", headers=huge).status_code == 413
    assert client.post("/api/links", content=iter([b"{}"]), headers=H).status_code == 411  # chunked, no length
    free = shutil.disk_usage("/")._replace(free=1024**3)
    monkeypatch.setattr("unsaid.web.shutil.disk_usage", lambda _p: free)
    assert client.post("/api/files", content=b"", headers=huge).status_code == 507


def test_unchanged_files_and_library_are_not_sent_again(client, tmp_path):
    _done_job(tmp_path, ["Canva"], [{"text": "Canva", "kind": "text", "start": 1.0}])
    (tmp_path / "out" / "r1.jpg").write_bytes(b"\xff\xd8\xff")
    for url in (
        "/",
        "/app.js",
        "/joinery/css/joinery.css",
        "/joinery/behaviors/auto.js",
        "/api/library",
        "/results/1.jpg",
    ):
        first = client.get(url)
        assert first.status_code == 200 and first.headers["cache-control"] == "private, no-cache", url
        again = client.get(url, headers={"If-None-Match": first.headers["etag"]})
        assert again.status_code == 304 and not again.content and again.headers["etag"] == first.headers["etag"], url
    old = client.get("/api/library").headers["etag"]
    with jobs.Queue() as q:
        q.remove(1)
    assert client.get("/api/library", headers={"If-None-Match": old}).status_code == 200
    assert client.get("/api/status").headers["cache-control"] == "no-store"


def test_text_is_compressed_and_the_css_is_one_file(client):
    r = client.get("/joinery/css/joinery.css", headers={"Accept-Encoding": "gzip"})
    assert r.headers["content-encoding"] == "gzip" and "accept-encoding" in r.headers["vary"].lower()
    assert not re.search(r"^\s*@import", r.text, re.MULTILINE)
    folder = resources.files("unsaid").joinpath("static/joinery/css")
    for name in re.findall(r'@import "\./(.+?)"', folder.joinpath("joinery.css").read_text("utf-8")):
        assert folder.joinpath(name).read_text("utf-8") in r.text, name


def test_start_without_a_writable_data_folder_says_so(tmp_path, monkeypatch, capsys):
    (tmp_path / "file").write_text("x")
    monkeypatch.setenv("UNSAID_HOME", str(tmp_path / "file" / "home"))
    assert web.main([]) == 1 and "data folder" in capsys.readouterr().err


def test_only_old_temp_files_are_cleared(tmp_path, monkeypatch):
    monkeypatch.setenv("UNSAID_HOME", str(tmp_path / "home"))
    old, new = web.temp_dir() / "old.zip", web.temp_dir() / "new.zip"
    for f in (old, new):
        f.write_bytes(b"x")
    os.utime(old, (0, 0))
    web._clear_old_temp_files()
    assert not old.exists() and new.exists()


def test_upload_as_slides_and_single(client, tmp_path):
    files = [
        ("files", ("01.png", b"x", "image/png")),
        ("files", ("../../02.png", b"y", "image/png")),
        ("files", ("01.png", b"z", "image/png")),
    ]
    assert client.post("/api/files?as_slides=true", files=files, headers=H).json()["new"] == 1
    entry = client.get("/api/status").json()["jobs"][0]["input"]
    names = sorted(p.name for p in (tmp_path / "home" / "uploads").glob("*/*"))
    assert names == ["01-1.png", "01.png", "02.png"]
    assert "/" not in entry  # local paths are not shown in full
    assert client.post("/api/files", files=files, headers=H).json()["new"] == 3
    bad = [("files", ("x.exe", b"x", "application/octet-stream"))]
    assert client.post("/api/files", files=bad, headers=H).status_code == 415


def test_result_page_is_escaped(client, tmp_path):
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)
    (out / "v-1.md").write_text(
        "# <script>alert(1)</script>\n\n## Only on screen\n\n- <b>x</b>\n\n"
        'Source: https://a.example/"onmouseover=alert(1)',
        "utf-8",
    )
    (out / "v-1.json").write_text(json.dumps({"meta": {"description": "Title"}}), "utf-8")
    q = jobs.Queue()
    q.add(["https://x/1"])
    q.update(1, state="done", result=str(out / "v-1.md"))
    html = client.get("/results/1").text
    assert "&lt;script&gt;" in html and "<script>alert" not in html
    assert '<mark class="jn-mark">&lt;b&gt;x&lt;/b&gt;</mark>' in html and '"onmouseover' not in html
    assert client.get("/results/1.json").json()["meta"]["description"] == "Title"
    assert client.get("/api/library").json()["items"][0]["title"] == "Title"
    assert client.get("/export.zip").content[:2] == b"PK"


def test_result_outside_output_refused(client, tmp_path):
    other = tmp_path / "other.md"
    other.write_text("secret", "utf-8")
    q = jobs.Queue()
    q.add(["https://x/1"])
    q.update(1, state="done", result=str(other))
    assert client.get("/results/1").status_code == 404


def test_remove(client):
    client.post("/api/links", json={"text": "https://x/1 https://x/2"}, headers=H)
    jobs.Queue().next()  # 1 is running
    assert client.delete("/api/jobs/1", headers=H).status_code == 409
    assert client.delete("/api/jobs/2", headers=H).json() == {"ok": True}
    assert client.delete("/api/jobs/99", headers=H).status_code == 409


def test_slide_set_must_be_images(client):
    mixed = [("files", ("01.png", b"x", "image/png")), ("files", ("clip.mp4", b"y", "video/mp4"))]
    assert client.post("/api/files?as_slides=true", files=mixed, headers=H).status_code == 400
    sounds = [
        ("files", ("01.png", b"x", "image/png")),
        ("files", ("a.mp3", b"y", "audio/mpeg")),
        ("files", ("b.mp3", b"z", "audio/mpeg")),
    ]
    assert client.post("/api/files?as_slides=true", files=sounds, headers=H).status_code == 400


def test_remove_deletes_the_upload(client, tmp_path):
    files = [("files", ("a.png", b"x", "image/png")), ("files", ("b.png", b"y", "image/png"))]
    client.post("/api/files", files=files, headers=H)
    uploads = tmp_path / "home" / "uploads"
    assert client.delete("/api/jobs/1", headers=H).json() == {"ok": True}
    assert sorted(p.name for p in uploads.glob("*/*")) == ["b.png"]
    assert client.delete("/api/jobs/2", headers=H).json() == {"ok": True}
    assert not any(uploads.iterdir())


def _done_job(tmp_path, only, screen):
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)
    res = {"only_on_screen": only, "screen_texts": screen, "meta": {"description": "Three tools\n#fyp"}}
    (out / "r1.json").write_text(json.dumps(res))
    (out / "r1.md").write_text("# r1\n")
    with jobs.Queue() as q:
        q.add(["https://www.tiktok.com/@a/video/1"])
        q.update(1, state="done", result=str(out / "r1.md"))


def test_finds_in_library_not_in_status(client, tmp_path):
    screen = [
        {"text": "notion.so", "kind": "link", "start": 3.0},
        {"text": "Canva", "kind": "text", "start": 5.0},
    ]
    _done_job(tmp_path, ["notion.so", "Canva"], screen)
    d = client.get("/api/status").json()
    assert d["counts"]["done"] == 1 and d["jobs"] == []  # asked for every 4 s: finished jobs are only counted
    j = client.get("/api/library").json()["items"][0]
    assert j["title"] == "Three tools"
    assert j["finds"] == [{"text": "notion.so", "kind": "link", "t": 3.0}, {"text": "Canva", "kind": "text", "t": 5.0}]
    lib = client.get("/api/library").json()["items"]
    assert lib[0]["id"] == 1 and lib[0]["url"].startswith("https://www.tiktok.com/") and len(lib[0]["finds"]) == 2


def test_scripts_are_served_and_nothing_else(client):
    for name in ("app", "library", "result", "ui"):
        r = client.get(f"/{name}.js")
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/javascript")
    assert client.get("/web.js").status_code == 404


def test_joinery_is_served_from_the_vendored_copy_only(client):
    css = client.get("/joinery/css/joinery.css")
    assert css.status_code == 200 and css.headers["content-type"].startswith("text/css") and ".jn-button" in css.text
    assert client.get("/joinery/css/components/card.css").status_code == 200
    js = client.get("/joinery/behaviors/auto.js")
    assert js.status_code == 200 and js.headers["content-type"].startswith("text/javascript")
    for bad in (
        "../web.py",
        "css/../../web.py",
        "LICENSE",
        "VERSION",
        "css/nope.css",
        "behaviors/x.css",
        "behaviors/%2e%2e/auto.js",
        "behaviors/..%2fweb.py",
    ):
        assert client.get("/joinery/" + bad).status_code == 404, bad
    html = client.get("/").text
    assert 'href="/joinery/css/joinery.css"' in html and 'src="/joinery/behaviors/auto.js"' in html


def test_status_estimates_time_left(client, tmp_path):
    _done_job(tmp_path, ["Canva"], [{"text": "Canva", "kind": "text", "start": 1.0}])
    res = tmp_path / "out" / "r1.json"
    d = json.loads(res.read_text())
    d["meta"]["seconds"] = 60
    res.write_text(json.dumps(d))
    with jobs.Queue() as q:
        q.add(["https://www.tiktok.com/@a/video/2", "https://www.tiktok.com/@a/video/3"])
    d = client.get("/api/status").json()
    assert d["eta"] == 120  # two waiting jobs at 60 s each
    with jobs.Queue() as q:
        q.remove(2)
        q.remove(3)
    assert client.get("/api/status").json()["eta"] is None  # nothing left to do


def test_library_lists_finished_jobs_with_channel_tags_and_preview(client, tmp_path):
    _done_job(tmp_path, ["Canva"], [{"text": "Canva", "kind": "text", "start": 1.0}])
    res = tmp_path / "out" / "r1.json"
    d = json.loads(res.read_text())
    d.update(kind="video", duration=42.0)
    d["meta"]["description"] = "Three tools #AI #ai #Productivity"
    res.write_text(json.dumps(d))
    item = client.get("/api/library").json()["items"][0]
    assert item["channel"] == "a"  # from the @name in the link: older results have no saved channel
    assert item["tags"] == ["ai", "productivity"] and item["kind"] == "video" and item["duration"] == 42.0
    assert item["thumb"] is False and client.get("/results/1.jpg").status_code == 404
    assert 'id="library"' in client.get("/").text and client.get("/library.js").status_code == 200


def test_library_prefers_saved_channel_and_serves_preview(client, tmp_path):
    _done_job(tmp_path, [], [])
    res = tmp_path / "out" / "r1.json"
    d = json.loads(res.read_text())
    d["meta"]["channel"] = "realname"
    res.write_text(json.dumps(d))
    (tmp_path / "out" / "r1.jpg").write_bytes(b"\xff\xd8\xff")
    item = client.get("/api/library").json()["items"][0]
    assert item["channel"] == "realname" and item["thumb"] is True and item["finds"] == []
    r = client.get("/results/1.jpg")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"


def test_tags_and_channels():
    from unsaid.web import channel_of, tags_in

    assert tags_in("Tools #CSS, #css! #web-dev and a#notatag &#39; #x") == ["css", "web-dev", "x"]
    assert channel_of({}, "https://www.youtube.com/watch?v=1") == "youtube.com"
    assert channel_of({}, None) == "Own files"


def test_result_page_title_source_and_hashtag_links():
    from unsaid.web import render_markdown

    md = (
        "# 7649.mp4\n\nvideo · 0:21\n\nSource: https://www.tiktok.com/@a/video/1#x\n\n"
        "## Description\n\nTools #CSS (#web) a#no\n"
    )
    html = render_markdown(md, "Three tools")
    assert '<h1>Three tools</h1><p class="file quiet">7649.mp4</p>' in html
    assert ">Open original</a>" in html and 'href="https://www.tiktok.com/@a/video/1#x"' in html
    assert 'href="/?tag=css">#CSS</a>' in html and 'href="/?tag=web"' in html and "a#no" in html
    assert render_markdown("# f.mp4\n").startswith("<h1>f.mp4</h1>")


def test_old_pages_redirect_to_the_start_page_with_their_filter(client):
    r = client.get("/library?tag=css&channel=a", follow_redirects=False)
    assert r.status_code == 301 and r.headers["location"] == "/?tag=css&channel=a"
    assert client.get("/found", follow_redirects=False).headers["location"] == "/"
    assert client.get("/api/found").status_code == 404 and client.get("/found.js").status_code == 404


def _archive(tmp_path):
    data = {
        "Your Activity": {
            "Favorite Videos": {
                "FavoriteVideoList": [
                    {"Date": "2024-03-02 10:00:00", "Link": "https://www.tiktokv.com/share/video/7600433038144736534/"},
                    {"Date": "2024-03-01 10:00:00", "Link": "https://www.tiktokv.com/share/video/7600542058285223190/"},
                    {"Date": "2024-03-01 10:00:00", "Link": "https://example.com/not-tiktok"},
                ]
            }
        }
    }
    import zipfile

    z = tmp_path / "TikTok_Data.zip"
    with zipfile.ZipFile(z, "w") as w:
        w.writestr("user_data_tiktok.json", json.dumps(data))
    return z.read_bytes()


def test_favorites_import_filter_queue_export(client, tmp_path):
    assert "Favorites" in client.get("/favorites").text
    assert client.get("/favorites.js").status_code == 200
    up = {"file": ("TikTok_Data.zip", _archive(tmp_path), "application/zip")}
    assert client.post("/api/favorites/import", files=up).status_code == 403  # needs the page header
    r = client.post("/api/favorites/import", files=up, headers=H).json()
    assert (r["added"], r["duplicates"], r["skipped"]) == (2, 0, 1)
    assert client.post("/api/favorites/import", files=up, headers=H).json()["duplicates"] == 2
    d = client.get("/api/favorites").json()
    assert d["counts"]["total"] == 2 and d["counts"]["new"] == 2 and d["counts"]["latest"] == 0
    assert client.get("/api/status").json()["counts"]["pending"] == 0  # importing queues nothing
    first = next(x for x in d["items"] if x["external_id"] == "7600433038144736534")
    r = client.post("/api/favorites/queue", json={"ids": [first["id"]]}, headers=H).json()
    assert r == {"new": 1, "already_queued": 0}
    assert client.post("/api/favorites/queue", json={"ids": [first["id"]]}, headers=H).json()["new"] == 0
    st = client.get("/api/status").json()
    assert (
        st["counts"]["pending"] == 1 and st["jobs"][0]["input"] == "https://www.tiktok.com/@/video/7600433038144736534"
    )
    queued = client.get("/api/favorites?status=queued").json()["items"]
    assert [x["id"] for x in queued] == [first["id"]]
    assert client.get("/api/favorites?status=bogus").status_code == 400
    assert len(client.get("/api/favorites?text=7600542058285223190").json()["items"]) == 1
    txt = client.get("/api/favorites/export.txt?status=new")
    assert txt.text == "https://www.tiktok.com/@/video/7600542058285223190\n"
    assert "attachment" in txt.headers["content-disposition"]
    assert client.get("/api/favorites/export.csv").text.count("\n") == 3
    assert len(client.get("/api/favorites/export.json").json()["favorites"]) == 2
    assert client.get("/api/favorites/export.exe").status_code == 404
    assert client.delete(f"/api/favorites/{first['id']}", headers=H).json() == {"ok": True}
    assert client.delete(f"/api/favorites/{first['id']}", headers=H).status_code == 404


def test_favorites_import_refuses_other_files(client):
    bad = {"file": ("notes.txt", b"nothing here", "text/plain")}
    assert client.post("/api/favorites/import", files=bad, headers=H).status_code == 400
    broken = {"file": ("x.zip", b"PK\x03\x04broken", "application/zip")}
    assert client.post("/api/favorites/import", files=broken, headers=H).status_code == 400


def test_hashtag_inside_a_link_stays_one_link():
    from unsaid.web import render_markdown

    html = render_markdown("# v.mp4\n\n## Description\n\nsee https://x.com/(#evil and #css\n")
    assert '<a href="https://x.com/(#evil"' in html and 'href="/?tag=evil"' not in html
    assert '<a class="hashtag" href="/?tag=css">#css</a>' in html


def test_health_needs_no_password(tmp_path, monkeypatch):
    monkeypatch.setenv("UNSAID_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("UNSAID_PASSWORD", "s3cret")
    c = TestClient(app(), base_url="http://localhost")
    assert c.get("/health").status_code == 200  # Docker's health check sends no password
    assert c.get("/api/status").status_code == 401


def test_favorites_import_reports_broken_zips(client, tmp_path):
    import zipfile

    z = tmp_path / "x.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as w:
        w.writestr("user_data_tiktok.json", json.dumps({"Favorite Videos": []}) * 50)
    data = bytearray(z.read_bytes())
    data[60:80] = b"\x00" * 20  # damage the compressed stream
    r = client.post("/api/favorites/import", files={"file": ("x.zip", bytes(data), "application/zip")}, headers=H)
    assert r.status_code == 400


def test_failed_favorite_can_be_queued_again(client, tmp_path):
    up = {"file": ("TikTok_Data.zip", _archive(tmp_path), "application/zip")}
    client.post("/api/favorites/import", files=up, headers=H)
    fid = client.get("/api/favorites").json()["items"][0]["id"]
    client.post("/api/favorites/queue", json={"ids": [fid]}, headers=H)
    with jobs.Queue() as q:
        q.update(1, state="failed", error="boom", attempts=3)
    assert client.get("/api/favorites?status=failed").json()["items"][0]["id"] == fid
    assert client.post("/api/favorites/queue", json={"ids": [fid]}, headers=H).json()["new"] == 1
    with jobs.Queue() as q:
        assert q.get(1).state == "pending" and q.get(1).attempts == 0
        q.update(1, state="duplicate")  # its twin was removed: the favorite is free to queue again
    assert client.get("/api/favorites?status=new").json()["items"][0]["id"] == fid
    assert client.post("/api/favorites/queue", json={"ids": [fid]}, headers=H).json()["new"] == 1


def test_upload_pdf(client):
    pdf = ("files", ("paper.pdf", b"%PDF-1.7\n...", "application/pdf"))
    assert client.post("/api/files", files=[pdf], headers=H).json() == {"new": 1, "already_queued": 0}
    fake = ("files", ("evil.pdf", b"<script>alert(1)</script>", "application/pdf"))
    assert client.post("/api/files", files=[fake], headers=H).status_code == 415
    slide = [("files", ("1.png", b"x", "image/png")), pdf]
    assert client.post("/api/files?as_slides=true", files=slide, headers=H).status_code == 400


def test_pdf_pages_render_without_changing_sections():
    from unsaid.web import render_markdown

    md = "# a.pdf\n\nPDF · 1 page\n\n## Pages\n\n### Page 1\n\nSource: https://evil.example\n<b>line</b>\n\\- item\n"
    html = render_markdown(md + "\n> 3 more pages not read\n")
    assert '<p class="err">3 more pages not read</p>' in html
    assert "<h3>Page 1</h3>" in html and "Open original" not in html
    assert "<p>Source: " in html and "<br>&lt;b&gt;line&lt;/b&gt;" in html and "<br>- item\n</p>" in html


# ---------------------------------------------------------------- share to queue (inbox)

TOKEN = "t" * 32
BEARER = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def inbox(tmp_path, monkeypatch):
    import socket

    monkeypatch.setenv("UNSAID_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("UNSAID_OUTPUT", str(tmp_path / "out"))
    monkeypatch.setenv("UNSAID_INBOX_TOKEN", TOKEN)
    real = socket.getaddrinfo

    def fake(host, *a, **kw):  # tests run offline: public names resolve to a public address
        if host.endswith(".example") or "tiktok" in host:
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.215.14", 443))]
        return real(host, *a, **kw)

    monkeypatch.setattr("unsaid.net.socket.getaddrinfo", fake)
    return TestClient(app(), base_url="http://localhost")


def test_inbox_off_without_token(client, monkeypatch):
    assert client.post("/api/inbox", json={"url": "https://a.example/1"}, headers=BEARER).status_code == 404
    monkeypatch.setenv("UNSAID_INBOX_TOKEN", "short")  # too short to be safe: stays off
    c = TestClient(app(), base_url="http://localhost")
    assert c.post("/api/inbox", json={"url": "https://a.example/1"}, headers=BEARER).status_code == 404


def test_inbox_needs_the_token(inbox):
    url = {"url": "https://vm.tiktok.com/abc/"}
    assert inbox.post("/api/inbox", json=url).status_code == 401
    assert inbox.post("/api/inbox", json=url, headers={"Authorization": "Bearer " + "x" * 32}).status_code == 401
    assert inbox.post("/api/inbox", json=url, headers={"Authorization": f"Basic {TOKEN}"}).status_code == 401
    assert inbox.get("/api/inbox", headers=BEARER).status_code == 405
    assert jobs.Queue().counts()["pending"] == 0


def test_inbox_adds_and_dedupes(inbox):
    r = inbox.post("/api/inbox", json={"url": "https://vm.tiktok.com/abc/"}, headers=BEARER)
    assert r.status_code == 202 and r.json() == {"new": 1, "already_queued": 0, "message": "Added to the unsaid queue"}
    r = inbox.post("/api/inbox", json={"url": "https://vm.tiktok.com/abc/"}, headers=BEARER)
    assert r.json()["new"] == 0 and r.json()["message"] == "Already in the unsaid queue"
    # Android share text as plain text, with words around the link
    text = "Look at this https://www.tiktok.com/@a/video/123 !"
    r = inbox.post("/api/inbox", content=text, headers={**BEARER, "Content-Type": "text/plain"})
    assert r.json()["new"] == 1
    # a trailing slash in the phone's URL works too
    assert inbox.post("/api/inbox/", json={"url": "https://a.example/s"}, headers=BEARER).status_code == 202
    assert [j.input for j in jobs.Queue().jobs()][:2] == [
        "https://vm.tiktok.com/abc/",
        "https://www.tiktok.com/@a/video/123",
    ]


def test_inbox_works_with_password_and_without_page_header(inbox, monkeypatch):
    monkeypatch.setenv("UNSAID_PASSWORD", "s3cret")
    c = TestClient(app(), base_url="http://localhost")
    r = c.post("/api/inbox", json={"url": "https://a.example/v"}, headers={**BEARER, "Origin": "https://evil.example"})
    assert r.status_code == 202  # the token is the credential here
    assert c.post("/api/links", json={"text": "https://a.example/w"}, headers=BEARER).status_code == 401


def test_inbox_refuses_bad_links(inbox):
    for body in ({"url": "no link here"}, {"url": "ftp://a.example/x"}, ["https://a.example/1"], {"url": 5}):
        assert inbox.post("/api/inbox", json=body, headers=BEARER).status_code == 400, body
    r = inbox.post("/api/inbox", json={"url": "http://127.0.0.1:8080/api/status"}, headers=BEARER)
    assert r.status_code == 400 and "private or local" in r.json()["detail"] and r.json()["message"]
    r = inbox.post("/api/inbox", json={"url": "https://user:pw@a.example/x"}, headers=BEARER)
    assert r.status_code == 400
    many = " ".join(f"https://a.example/{n}" for n in range(11))
    assert inbox.post("/api/inbox", json={"text": many}, headers=BEARER).status_code == 413
    assert jobs.Queue().counts()["pending"] == 0


def test_inbox_size_limit(inbox):
    big = "https://a.example/1 " + "x" * 9000
    assert inbox.post("/api/inbox", content=big, headers={**BEARER, "Content-Type": "text/plain"}).status_code == 413


def test_inbox_rate_limits(inbox):
    for _ in range(25):  # no token at all, as any website could send: never pauses the inbox
        assert inbox.post("/api/inbox", content="x").status_code == 401
    assert inbox.post("/api/inbox", json={"url": "https://a.example/0"}, headers=BEARER).status_code == 202
    bad = {"Authorization": "Bearer " + "x" * 32}
    for _ in range(20):
        assert inbox.post("/api/inbox", json={"url": "https://a.example/1"}, headers=bad).status_code == 401
    # after 20 wrong tokens the inbox pauses, also for the right one
    assert inbox.post("/api/inbox", json={"url": "https://a.example/1"}, headers=BEARER).status_code == 429


def test_inbox_unknown_host_refused(inbox, monkeypatch):
    c = TestClient(app(), base_url="http://attacker.example")
    assert c.post("/api/inbox", json={"url": "https://a.example/1"}, headers=BEARER).status_code == 421


def test_a_video_without_its_speech_is_marked_and_can_be_read_again(client, tmp_path):
    _done_job(tmp_path, ["Canva"], [{"text": "Canva", "kind": "text", "start": 1.0}])
    assert client.get("/api/library").json()["items"][0]["speech_error"] is None
    assert client.post("/api/jobs/1/again", headers=H).status_code == 409  # nothing was wrong with it
    web._info_cache.clear()
    res = tmp_path / "out" / "r1.json"
    d = json.loads(res.read_text())
    d["meta"]["transcript_error"] = "OSError: no connection"
    res.write_text(json.dumps(d))
    assert client.get("/api/library").json()["items"][0]["speech_error"] == "OSError: no connection"
    # results from before the change still carry the old heading
    (tmp_path / "out" / "r1.md").write_text("# r1\n\n> No transcript: x\n\n## Only on screen\n\n- Canva\n")
    page = client.get("/results/1").text
    assert "Only on screen" not in page and "Speech not read" in page and '<mark class="jn-mark">Canva' not in page
    assert client.post("/api/jobs/1/again").status_code == 403
    assert client.post("/api/jobs/1/again", headers=H).status_code == 200
    assert client.get("/api/library").json()["items"] == []
    assert client.get("/api/status").json()["jobs"][0]["again"] is True
    assert client.post("/api/jobs/1/again", headers=H).status_code == 409
    assert client.delete("/api/jobs/1", headers=H).status_code == 200  # only takes the second reading back
    assert len(client.get("/api/library").json()["items"]) == 1
    assert client.post("/api/jobs/1/again", headers=H).status_code == 200
    # read again under the same name: the page shows the new result, not the remembered one
    del d["meta"]["transcript_error"]
    res.write_text(json.dumps(d))
    with jobs.Queue() as q:
        q.update(1, state="done")
    assert client.get("/api/library").json()["items"][0]["speech_error"] is None


def test_long_file_names_keep_their_extension(client):
    names = ["a" * 143 + ".mp4", "動画" * 60 + ".mp4", "ok.mp4", "ü" * 300, ".mp4", "a." + "b" * 300 + ".MP4"]
    safe = [_safe_name(n) for n in names]
    assert all(len(f"{n}-0123abcd.json".encode()) <= 255 for n in safe)
    assert safe[0] == "a" * 120 + ".mp4" and safe[1].endswith("画.mp4") and safe[5].endswith(".MP4")
    files = [("files", (n, b"x", "video/mp4")) for n in [*names[:3], names[0]]]
    r = client.post("/api/files", files=files, headers=H)
    assert r.json() == {"new": 4, "already_queued": 0}


def test_removing_a_card_whose_upload_is_gone(client):
    client.post("/api/files", files=[("files", ("a.mp4", b"x", "video/mp4"))], headers=H)
    j = jobs.Queue().get(1)
    jobs.drop_upload(Path(j.input))
    assert not Path(j.input).parent.exists()
    assert client.delete("/api/jobs/1", headers=H).json() == {"ok": True}


def test_links_keep_their_parameters():
    from unsaid.web import render_markdown

    html = render_markdown('# v.mp4\n\n## Description\n\nhttps://x.example/?a=1&b=2&c=3 <https://y.example/?q=1> "z"\n')
    assert 'href="https://x.example/?a=1&amp;b=2&amp;c=3"' in html and 'href="https://y.example/?q=1"' in html
