"""unsaid: pull text out of images and videos locally, above all the text that is shown but never said.

from unsaid import read, read_all
r = read("clip.mp4")
r.only_on_screen   # text that appears on screen and is never spoken
"""

__version__ = "1.1.0"

import os

# A small file can hold a huge picture that fills the memory once decoded. OpenCV reads this when it is
# imported, so it is set here, before any module can do that. Pillow has its own,
# lower limit. 200-megapixel phone photos still fit.
os.environ.setdefault("OPENCV_IO_MAX_IMAGE_PIXELS", str(210_000_000))

from .core import Result, ScreenText, Settings, read, read_all

__all__ = ["Result", "ScreenText", "Settings", "__version__", "read", "read_all"]
