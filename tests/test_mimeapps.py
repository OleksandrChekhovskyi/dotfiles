"""Default applications shared by the standalone window manager sessions."""

from __future__ import annotations

from pathlib import Path
import unittest

CONFIG = Path(__file__).resolve().parents[1] / "home.linux/.config"


class MimeappsTest(unittest.TestCase):
    def test_sway_and_i3_defaults_match(self) -> None:
        sway = (CONFIG / "sway-mimeapps.list").read_text()
        i3 = (CONFIG / "i3-mimeapps.list").read_text()
        self.assertEqual(sway, i3)


if __name__ == "__main__":
    unittest.main()
