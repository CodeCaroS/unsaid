"""unsaid: lokal Wissen aus Bildern und Videos ziehen, vor allem das, was nur zu sehen ist und nie gesagt wird.

    from unsaid import read, read_all
    r = read("clip.mp4")
    r.only_on_screen   # was nur eingeblendet und nie gesagt wird
"""

__version__ = "0.6.0"

from .kern import Einstellungen, Result, ScreenText, read, read_all  # noqa: E402

# Alte Namen aus der Zeit als "sichten", damit bestehende Aufrufe weiterlaufen
sichte, sichte_alle = read, read_all

__all__ = ["read", "read_all", "sichte", "sichte_alle", "Result", "ScreenText", "Einstellungen", "__version__"]
