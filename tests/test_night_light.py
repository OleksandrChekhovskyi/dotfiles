"""Run night-light against a stub gammastep that prints its arguments."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "home.linux/.local/bin/night-light"
ZONES = Path("/usr/share/zoneinfo/zone1970.tab")


@unittest.skipUnless(ZONES.exists(), "needs the system time zone database")
class NightLightTest(unittest.TestCase):
    def setUp(self) -> None:
        stubs = tempfile.TemporaryDirectory()
        self.addCleanup(stubs.cleanup)
        gammastep = Path(stubs.name, "gammastep")
        gammastep.write_text('#!/bin/sh\necho "$@"\n')
        gammastep.chmod(0o755)
        self.environ = {**os.environ, "PATH": f"{stubs.name}:{os.environ['PATH']}"}
        self.environ.pop("NIGHT_LIGHT_LOCATION", None)

    def run_script(self, *args: str, **environ: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(SCRIPT), *args],
            env={**self.environ, **environ},
            capture_output=True,
            text=True,
            check=False,
        )

    def test_location_of_the_time_zone(self) -> None:
        zones = {
            "Europe/Kyiv": "50.43:30.52",
            "Europe/Kiev": "50.43:30.52",
            ":America/New_York": "40.71:-74.01",
            "/usr/share/zoneinfo/Australia/Sydney": "-33.87:151.22",
            "/usr/share/zoneinfo/posix/Europe/Kyiv": "50.43:30.52",
        }
        for zone, location in zones.items():
            with self.subTest(zone=zone):
                result = self.run_script("-m", "wayland", TZ=zone)
                self.assertEqual(result.stdout, f"-l {location} -m wayland\n")

    def test_explicit_location_overrides_the_time_zone(self) -> None:
        result = self.run_script(TZ="Europe/Kyiv", NIGHT_LIGHT_LOCATION="49.84:24.03")
        self.assertEqual(result.stdout, "-l 49.84:24.03\n")

    def test_zone_without_a_city_needs_an_explicit_location(self) -> None:
        result = self.run_script(TZ="UTC")
        self.assertEqual((result.returncode, result.stdout), (1, ""))
        self.assertIn("NIGHT_LIGHT_LOCATION", result.stderr)


if __name__ == "__main__":
    unittest.main()
