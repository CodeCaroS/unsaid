"""unsaid: pull text out of images and videos locally, above all the text that is shown but never said.

    from unsaid import read, read_all
    r = read("clip.mp4")
    r.only_on_screen   # text that appears on screen and is never spoken
"""

__version__ = "1.0.0"

from .core import Result, ScreenText, Settings, read, read_all  # noqa: E402

__all__ = ["read", "read_all", "Result", "ScreenText", "Settings", "__version__"]
