"""Favorites: reading the TikTok archive, the store, statuses and exports. No network."""

import csv
import io
import json
import zipfile

import pytest

from unsaid import favorites as fav
from unsaid.importers import tiktok_export as tt
from unsaid.jobs import Queue

ARCHIVE = {
    "Activity": {
        "Like List": {
            "ItemFavoriteList": [{"date": "2024-01-01", "link": "https://www.tiktokv.com/share/video/1111111111/"}]
        }
    },
    "Your Activity": {
        "Favorite Videos": {
            "FavoriteVideoList": [
                {"Date": "2024-03-02 10:00:00", "Link": "https://www.tiktokv.com/share/video/7600433038144736534/"},
                {
                    "Date": "2024-03-01 09:00:00",
                    "Link": "https://www.tiktok.com/@studio.lena/video/7600433038144736534",
                },
                {
                    "Date": "2024-02-01 08:00:00",
                    "Link": "https://www.tiktok.com/@studio.lena/photo/7601142386068049174?lang=en",
                },
                {"Date": "2024-01-01 08:00:00", "Link": "https://vm.tiktok.com/ZMabc123/"},
                {"Date": "2024-01-01 08:00:00", "Link": "https://evil.example/video/7600433038144736534"},
                {"Date": "2024-01-01 08:00:00", "Link": "http://127.0.0.1/@x/video/7600433038144736534"},
            ]
        }
    },
}


def test_normalize():
    e = tt.normalize("https://www.tiktokv.com/share/video/7600433038144736534/", "2024-03-02")
    assert (
        e.url == "https://www.tiktok.com/@/video/7600433038144736534" and e.dedupe_key == "tiktok:7600433038144736534"
    )
    assert e.favorited_at == "2024-03-02" and e.external_id == "7600433038144736534"
    p = tt.normalize("https://www.tiktok.com/@studio.lena/photo/7601142386068049174?lang=en")
    assert p.url == "https://www.tiktok.com/@studio.lena/photo/7601142386068049174" and p.post_type == "photo"
    assert tt.normalize("https://vm.tiktok.com/ZMabc123").dedupe_key == "tiktok-short:https://vm.tiktok.com/ZMabc123/"
    for bad in (
        "https://evil.example/video/7600433038144736534",
        "https://tiktok.com.evil.example/@a/video/7600433038144736534",
        "javascript:alert(1)",
        "https://user:pw@www.tiktok.com/@a/video/7600433038144736534",
        "https://www.tiktok.com/@a",  # a profile, not a post
    ):
        assert tt.normalize(bad) is None, bad


def test_json_only_takes_favorites(tmp_path):
    f = tmp_path / "user_data_tiktok.json"
    f.write_text(json.dumps(ARCHIVE), "utf-8")
    parsed = tt.parse(f)
    # the like list is not read; two links to one video stay two entries here and are merged by the store
    assert [e.external_id for e in parsed.entries[:3]] == [
        "7600433038144736534",
        "7600433038144736534",
        "7601142386068049174",
    ]
    assert len(parsed.entries) == 4 and parsed.skipped == 2


def test_zip_and_txt(tmp_path):
    txt = "Date: 2024-03-02 10:00:00\nLink: https://www.tiktokv.com/share/video/7600433038144736534/\n\n"
    txt += "Date: 2024-03-01 10:00:00\nLink: https://www.tiktokv.com/share/video/7600542058285223190/\n"
    z = tmp_path / "TikTok_Data.zip"
    with zipfile.ZipFile(z, "w") as w:
        w.writestr("Activity/Favorite Videos.txt", txt)
        w.writestr("Activity/Like List.txt", "Date: x\nLink: https://www.tiktokv.com/share/video/1234567890/\n")
    parsed = tt.parse(z)
    assert [(e.external_id, e.favorited_at) for e in parsed.entries] == [
        ("7600433038144736534", "2024-03-02 10:00:00"),
        ("7600542058285223190", "2024-03-01 10:00:00"),
    ]
    j = tmp_path / "json.zip"
    with zipfile.ZipFile(j, "w") as w:
        w.writestr("user_data_tiktok.json", json.dumps(ARCHIVE))
    assert len(tt.parse(j).entries) == 4


def test_not_an_archive(tmp_path):
    f = tmp_path / "x.json"
    f.write_text('{"Profile": {}}', "utf-8")
    with pytest.raises(tt.NotAnArchive):
        tt.parse(f)
    f.write_text("{broken", "utf-8")
    with pytest.raises(tt.NotAnArchive):
        tt.parse(f)


def test_zip_member_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(tt, "MAX_MEMBER", 100)
    z = tmp_path / "big.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as w:
        w.writestr("user_data_tiktok.json", " " * 10_000)
    with pytest.raises(tt.NotAnArchive, match="larger"):
        tt.parse(z)


def test_store_dedupes_and_logs_imports(tmp_path):
    f = tmp_path / "user_data_tiktok.json"
    f.write_text(json.dumps(ARCHIVE), "utf-8")
    parsed = tt.parse(f)
    with Queue(tmp_path / "q.db") as q:
        s = fav.Favorites(q.con)
        r = s.add(parsed.entries, "first", parsed.skipped)
        assert (r.total, r.added, r.duplicates, r.skipped) == (6, 3, 1, 2)
        r2 = s.add(parsed.entries, "second", parsed.skipped)
        assert (r2.added, r2.duplicates) == (0, 4)
        assert [i.source for i in s.imports()] == ["second", "first"]
        items = s.all()
        assert len(items) == 3 and items[0].favorited_at == "2024-03-02 10:00:00"
        assert all(x.import_id == r.id for x in items)
        # the queue is untouched by importing
        assert q.jobs() == []


def test_status_follows_the_queue(tmp_path):
    with Queue(tmp_path / "q.db") as q:
        s = fav.Favorites(q.con)
        s.add([tt.normalize("https://www.tiktokv.com/share/video/7600433038144736534/")], "a")
        s.add([tt.normalize("https://www.tiktokv.com/share/video/7600542058285223190/")], "b")
        a, b = sorted(s.all(), key=lambda x: x.id)
        assert fav.status_of(a, s.jobs_by_key()) == ("new", None)
        q.add([a.url])
        assert fav.status_of(a, s.jobs_by_key())[0] == "queued"
        # processed under another link: matched by the content key the worker stored
        q.add(["https://www.tiktok.com/@lena/video/9999999999"])
        other = q.jobs()[-1]
        q.update(other.id, key="tiktok:7600542058285223190", state="done")
        assert fav.status_of(b, s.jobs_by_key()) == ("processed", other.id)
        assert s.remove(a.id) and not s.remove(a.id)


def test_exports():
    items = [
        {"url": "https://www.tiktok.com/@/video/1", "creator": "lena", "caption": "=HYPERLINK(1)", "status": "new"},
        {"url": "https://www.tiktok.com/@/video/2", "caption": 'Ümlaut, "quoted"', "status": "processed"},
    ]
    assert fav.to_txt(items) == "https://www.tiktok.com/@/video/1\nhttps://www.tiktok.com/@/video/2\n"
    rows = list(csv.DictReader(io.StringIO(fav.to_csv(items).lstrip("\ufeff"))))
    assert rows[0]["caption"] == "'=HYPERLINK(1)" and rows[1]["caption"] == 'Ümlaut, "quoted"'
    d = json.loads(fav.to_json(items))
    assert d["schema"] == "unsaid-favorites/1" and d["favorites"][1]["status"] == "processed"


def test_only_the_favorites_section_is_read(tmp_path):
    big = {
        "Your Activity": {
            "Watch History": {"VideoList": [{"Link": "https://www.tiktokv.com/share/video/1234567890/"}] * 50}
        }
    }
    big["Your Activity"]["Favorite Videos"] = ARCHIVE["Your Activity"]["Favorite Videos"]
    big["Your Activity"]["Favorite Sounds"] = {
        "FavoriteSoundList": [{"Link": "https://www.tiktok.com/music/x-1234567890"}]
    }
    f = tmp_path / "user_data_tiktok.json"
    f.write_text(json.dumps(big), "utf-8")
    parsed = tt.parse(f)
    assert len(parsed.entries) == 4 and parsed.skipped == 2  # watch history and sounds are not read


def test_user_name_is_kept():
    e = tt.normalize("https://www.tiktok.com/@studio.lena/video/7600433038144736534?is_from_webapp=1")
    assert e.url == "https://www.tiktok.com/@studio.lena/video/7600433038144736534" and e.creator == "studio.lena"


def test_encrypted_or_broken_zip(tmp_path):
    z = tmp_path / "bad.zip"
    with zipfile.ZipFile(z, "w") as w:
        w.writestr("user_data_tiktok.json", "{}")
    data = bytearray(z.read_bytes())
    data[6] |= 0x1  # mark the member as encrypted
    z.write_bytes(bytes(data))
    with pytest.raises(tt.NotAnArchive):
        tt.parse(z)
