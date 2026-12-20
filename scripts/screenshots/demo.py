"""Demo data for the README screenshots: a library of finished videos with previews, a queue at work and
a favorites collection. Everything is made up (channels, captions, ids); the results are built with the
real matching code, so the timeline and the highlights are what unsaid would show.

    uv run python scripts/screenshots/demo.py DIR
    UNSAID_HOME=DIR UNSAID_OUTPUT=DIR/results uv run unsaid-web --port 8098
    node scripts/screenshots/shoot.mjs http://127.0.0.1:8098 docs/screenshots
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from unsaid import core, favorites, jobs
from unsaid.importers.tiktok_export import normalize
from unsaid.output import to_markdown

FONTS = Path("/usr/share/fonts")


def font(size: int, mono: bool = False, bold: bool = True) -> ImageFont.FreeTypeFont:
    names = (
        ["truetype/jetbrains-mono/JetBrainsMono-Bold.ttf", "truetype/dejavu/DejaVuSansMono-Bold.ttf"]
        if mono
        else [f"opentype/inter/Inter-{'ExtraBold' if bold else 'Medium'}.otf", "truetype/dejavu/DejaVuSans-Bold.ttf"]
    )
    for n in names:
        if (FONTS / n).exists():
            return ImageFont.truetype(str(FONTS / n), size)
    return ImageFont.load_default(size)


# ---------------------------------------------------------------- previews (the frame at about 1 s)

W, H = 640, 360  # the card shows 16:9


def gradient(a: tuple, b: tuple) -> Image.Image:
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    for x in range(W):
        t = x / W
        d.line([(x, 0), (x, H)], fill=tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3)))
    return img


def caption(d: ImageDraw.ImageDraw, xy, text: str, size: int = 40, fill="white") -> None:
    d.text(xy, text, font=font(size), fill=fill, stroke_width=3, stroke_fill=(0, 0, 0))


def thumb_code() -> Image.Image:
    img = Image.new("RGB", (W, H), (24, 26, 33))
    d = ImageDraw.Draw(img)
    lines = [
        (".title {", (198, 160, 246)),
        ("  font-size: clamp(", (230, 230, 230)),
        ("    1.25rem, 4vw, 2.5rem", (250, 204, 21)),
        ("  );", (230, 230, 230)),
        ("}", (198, 160, 246)),
    ]
    for i, (t, c) in enumerate(lines):
        d.text((48, 50 + i * 44), t, font=font(30, mono=True), fill=c)
    caption(d, (48, 300), "one line, no media queries", 26)
    return img


def thumb_list(title: str, items: list[str], a, b) -> Image.Image:
    img = gradient(a, b)
    d = ImageDraw.Draw(img)
    caption(d, (40, 34), title, 34)
    for i, t in enumerate(items):
        d.rounded_rectangle((40, 100 + i * 58, 400, 146 + i * 58), 12, fill=(255, 255, 255))
        d.text((58, 108 + i * 58), f"{i + 1}  {t}", font=font(26), fill=(20, 20, 20))
    return img


def thumb_terminal() -> Image.Image:
    img = Image.new("RGB", (W, H), (12, 16, 12))
    d = ImageDraw.Draw(img)
    for i, (p, c) in enumerate(
        [
            ("$ git switch -c fix/login", (134, 239, 172)),
            ("Switched to a new branch", (160, 160, 160)),
            ("$ git restore --staged .", (134, 239, 172)),
            ("$ git log --oneline -3", (134, 239, 172)),
        ]
    ):
        d.text((40, 60 + i * 46), p, font=font(28, mono=True), fill=c)
    caption(d, (40, 270), "stop using checkout for everything", 28)
    return img


def thumb_swatches() -> Image.Image:
    img = Image.new("RGB", (W, H), (250, 246, 238))
    d = ImageDraw.Draw(img)
    for i, c in enumerate([(38, 70, 83), (42, 157, 143), (233, 196, 106), (244, 162, 97), (231, 111, 81)]):
        d.rounded_rectangle((40 + i * 114, 70, 140 + i * 114, 230), 16, fill=c)
    d.text((40, 260), "palette in 10 seconds", font=font(38), fill=(30, 30, 30))
    return img


def thumb_slide(title: str, sub: str, bg, fg) -> Image.Image:
    img = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(img)
    d.text((44, 90), title, font=font(52), fill=fg)
    d.text((46, 170), sub, font=font(28, bold=False), fill=fg)
    d.rectangle((44, 230, 180, 238), fill=(250, 204, 21))
    return img


def thumb_person(a, b, text: str) -> Image.Image:
    """A blurred talking-head shot with a caption, the most common kind of frame."""
    img = gradient(a, b)
    d = ImageDraw.Draw(img)
    d.ellipse((230, 60, 410, 240), fill=(222, 184, 160))
    d.rounded_rectangle((170, 220, 470, 420), 80, fill=(52, 64, 84))
    img = img.filter(ImageFilter.GaussianBlur(6))
    caption(ImageDraw.Draw(img), (40, 280), text, 36)
    return img


# ---------------------------------------------------------------- the library

S = core._screen  # the real matching: is a screen line said within ±2 s?


def video(segs, screen, duration):
    """segs: (start, end, text); screen: (text, start, end, busy)."""
    sg = [{"start": a, "end": b, "text": t} for a, b, t in segs]
    st = [S(t, a, b, 0.97, 0.45, None, sg, busy) for t, a, b, busy in screen]
    return sg, st, duration


VIDEOS = [
    dict(
        channel="aitoolsweekly",
        n=1,
        minutes=4,
        desc="AI tools that save me 10 hours a week (save this) #ai #tools #productivity",
        thumb=lambda: thumb_list(
            "tools I pay for", ["perplexity.ai", "gamma.app", "elevenlabs.io"], (88, 28, 135), (190, 24, 93)
        ),
        data=video(
            [
                (0.4, 4.0, "These AI tools save me about ten hours every week."),
                (4.5, 9.0, "The first one replaced Google for research."),
                (9.5, 15.0, "This one turns notes into a finished deck."),
                (15.5, 21.0, "This one does my voiceovers, and this one edits by text."),
                (21.5, 27.0, "And the last one is my favorite. Links are on screen."),
                (27.5, 31.0, "Follow for part two."),
            ],
            [
                ("tools I pay for", 0.0, 3.0, False),
                ("perplexity.ai", 4.0, 9.0, False),
                ("gamma.app", 9.5, 15.0, False),
                ("elevenlabs.io", 15.5, 18.0, False),
                ("descript.com", 18.0, 21.0, False),
                ("tldraw.com", 21.5, 27.0, False),
                ("Follow for part two", 27.5, 31.0, False),
                ("@aitoolsweekly", 0.0, 31.0, False),
            ],
            31.5,
        ),
    ),
    dict(
        channel="codewithmika",
        n=2,
        minutes=2,
        desc="CSS trick nobody told you about #css #webdev #frontend",
        thumb=thumb_code,
        data=video(
            [
                (0.3, 3.5, "Here's a CSS trick nobody told you about."),
                (4.0, 10.0, "Instead of three media queries for your font size, use one line."),
                (11.0, 18.0, "And for components, stop asking how wide the screen is."),
                (19.0, 24.0, "Ask how wide the box is. That's it."),
            ],
            [
                ("CSS trick nobody told you about", 0.0, 3.5, False),
                ("clamp()", 6.0, 12.0, False),
                ("container queries", 21.0, 26.0, False),
                ("@container (width > 30rem)", 21.0, 26.0, False),
            ],
            26.0,
        ),
    ),
    dict(
        channel="devtips.daily",
        n=3,
        minutes=3,
        desc="Git commands I use every day #git #webdev",
        thumb=thumb_terminal,
        data=video(
            [
                (0.5, 5.0, "Stop using checkout for everything."),
                (5.5, 12.0, "There are two newer commands for that."),
                (12.5, 20.0, "One for branches, one for files. Here they are."),
            ],
            [("git switch -c", 6.0, 12.0, False), ("git restore --staged", 13.0, 20.0, False)],
            21.0,
        ),
    ),
    dict(
        channel="studio.lena",
        n=4,
        minutes=2,
        desc="5 free tools that replace paid design apps #design #tools",
        thumb=lambda: thumb_list("free > paid", ["Photopea", "Penpot", "Coolors"], (14, 116, 144), (34, 197, 94)),
        data=video(
            [
                (0.5, 5.0, "Five free tools that replace paid design apps."),
                (5.5, 12.0, "This one is basically Photoshop in the browser."),
                (12.5, 20.0, "This one is open source and works like Figma."),
            ],
            [("photopea.com", 5.5, 12.0, False), ("penpot.app", 12.5, 20.0, False), ("coolors.co", 20.0, 24.0, False)],
            24.0,
        ),
    ),
    dict(
        channel="pixel.paula",
        n=5,
        minutes=1,
        desc="Pick a color palette in 10 seconds #design #color",
        thumb=thumb_swatches,
        data=video(
            [(0.5, 4.0, "Here's how I pick a palette in ten seconds.")],
            [("60 / 30 / 10", 4.5, 9.0, False), ("#264653", 9.0, 12.0, False)],
            12.0,
        ),
    ),
    dict(
        channel="ux.notes",
        n=6,
        minutes=2,
        kind="slides",
        desc="Empty states that actually help (swipe) #ux #design",
        thumb=lambda: thumb_slide("Empty states", "say why it is empty, and what next", (226, 232, 240), (17, 24, 39)),
        data=video(
            [],
            [
                ("Say why it is empty", None, None, False),
                ("One primary action", None, None, False),
                ("No sad illustrations", None, None, False),
            ],
            None,
        ),
    ),
    dict(
        channel="morning.mo",
        n=7,
        minutes=3,
        desc="My morning routine for deep work #productivity",
        thumb=lambda: thumb_person((180, 83, 9), (251, 191, 36), "deep work, 3 rules"),
        data=video(
            [
                (0.5, 6.0, "My morning routine for deep work, three rules."),
                (6.5, 14.0, "Phone in another room until ten."),
                (14.5, 22.0, "Plan the top three tasks the evening before."),
            ],
            [
                ("Phone in another room until 10:00", 6.5, 14.0, False),
                ("Top 3 tasks, planned the night before", 14.5, 22.0, False),
                ("forest app", 22.0, 26.0, False),
            ],
            27.0,
        ),
    ),
    dict(
        channel="devtips.daily",
        n=8,
        minutes=2,
        desc="Stop writing for loops like this #javascript #webdev",
        thumb=lambda: thumb_person((30, 41, 59), (71, 85, 105), "for loops? in 2026?"),
        data=video(
            [
                (0.5, 5.0, "Stop writing for loops like this."),
                (5.5, 12.0, "Use the array methods instead, they read better."),
            ],
            [("for loops? in 2026?", 0.0, 4.0, False), (".map() .filter() .reduce()", 6.0, 12.0, False)],
            13.0,
        ),
    ),
]


def tiktok_id(n: int) -> str:
    return f"76{n:017d}"


def main(root: Path) -> None:
    out = root / "results"
    out.mkdir(parents=True, exist_ok=True)
    with jobs.Queue(root / "queue.db") as q:
        for v in reversed(VIDEOS):  # the library shows the newest first
            url = f"https://www.tiktok.com/@{v['channel']}/{'photo' if v.get('kind') else 'video'}/{tiktok_id(v['n'])}"
            q.add([url])
            j = q.jobs()[-1]
            segs, screen, duration = v["data"]
            kind = v.get("kind", "video")
            r = core._build(f"{tiktok_id(v['n'])}.mp4", "ab" * 32, kind, duration, "en" if segs else None, segs, screen)
            r.meta.update(description=v["desc"], channel=v["channel"], url=url, seconds=v["minutes"] * 60)
            name = f"{tiktok_id(v['n'])}-{v['n']:08x}"
            (out / f"{name}.json").write_text(json.dumps(r.to_dict(), ensure_ascii=False), "utf-8")
            (out / f"{name}.md").write_text(to_markdown(r), "utf-8")
            v["thumb"]().save(out / f"{name}.jpg", quality=85)
            q.update(j.id, state="done", result=str(out / f"{name}.md"), key=f"tiktok:{tiktok_id(v['n'])}")
        # a queue at work: one running, two waiting
        rest = [
            f"https://www.tiktok.com/@{c}/video/{tiktok_id(n)}"
            for c, n in [("ux.notes", 20), ("aitoolsweekly", 21), ("codewithmika", 22)]
        ]
        q.add(rest)
        ids = [j.id for j in q.jobs()][-3:]
        q.update(ids[0], state="running", attempts=1)

        # favorites: the newest saved posts, some processed or queued already
        store = favorites.Favorites(q.con)
        older = [
            (
                f"https://www.tiktokv.com/share/video/{tiktok_id(100 + i)}/",
                f"2026-11-{28 - i % 27:02d} 21:{i % 60:02d}:00",
            )
            for i in range(60)
        ]
        store.add([normalize(u, d) for u, d in older], "TikTok archive: TikTok_Data_1765000000.zip", skipped=3)
        newest = [
            (f"https://www.tiktokv.com/share/video/{tiktok_id(n)}/", f"2026-12-{19 - i:02d} 20:15:00")
            for i, n in enumerate([1, 20, 2, 30, 4, 21, 31, 7, 32, 33, 8, 34])
        ]
        store.add(
            [normalize(u, d) for u, d in newest + older[:10]], "TikTok archive: TikTok_Data_1766000000.zip", skipped=1
        )


if __name__ == "__main__":
    main(Path(sys.argv[1]))
