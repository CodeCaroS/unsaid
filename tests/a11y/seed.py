"""Demo queue for the accessibility check: finished videos with finds, one with speech, one failed, one waiting.

python tests/a11y/seed.py DIR   (then: UNSAID_HOME=DIR UNSAID_OUTPUT=DIR/results unsaid-web)
"""

import json
import sys
from pathlib import Path

from unsaid import jobs

root = Path(sys.argv[1])
out = root / "results"
out.mkdir(parents=True, exist_ok=True)
ITEMS = [
    (
        "studio.lena",
        "5 free tools that replace paid design apps #design #tools",
        ["photopea.com", "penpot.app", "Coolors"],
    ),
    ("codewithmika", "CSS trick nobody told you about #css #webdev", ["clamp()", "container queries"]),
    ("devtips.daily", "Stop writing for loops like this #javascript", []),
    (
        "aitoolsweekly",
        "AI tools that save me hours #ai #tools",
        ["perplexity.ai", "gamma.app", "tldraw.com", "cursor.com", "descript.com"],
    ),
]
with jobs.Queue(root / "queue.db") as q:
    for n, (channel, desc, finds) in enumerate(ITEMS, 1):
        url = f"https://www.tiktok.com/@{channel}/video/77{n:016d}"
        q.add([url])
        screen = [
            {
                "text": f,
                "kind": "link" if "." in f else "text",
                "start": 2.0 + 5 * i,
                "end": 6.0 + 5 * i,
                "spoken": False,
            }
            for i, f in enumerate(finds)
        ]
        segs = [
            {"start": 0.5, "end": 4.0, "text": "Here is the trick."},
            {"start": 12.0, "end": 19.0, "text": "Try it."},
        ]
        res = {
            "kind": "video",
            "duration": 30.0,
            "segments": segs,
            "screen_texts": screen,
            "only_on_screen": finds,
            "meta": {"description": desc, "channel": channel, "seconds": 60, "url": url},
        }
        name = f"clip{n}-{n:08x}"
        (out / f"{name}.json").write_text(json.dumps(res), "utf-8")
        md = [f"# {name}.mp4", "", "video · 0:30", "", f"Source: {url}", "", "## Description", "", desc, ""]
        if finds:
            md += ["## Only on screen", "", *[f"- {f}" for f in finds], ""]
        md += ["## Spoken", "", "Here is the trick. Try it.", ""]
        (out / f"{name}.md").write_text("\n".join(md), "utf-8")
        q.update(n, state="done", result=str(out / f"{name}.md"))
    q.add(["https://www.tiktok.com/@someone/video/7700000000000000098", "https://youtu.be/waiting1"])
    q.update(5, state="failed", error="This video is private", attempts=3)
