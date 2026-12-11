"""Run night-light against a stub gammastep that prints its arguments, and a stub xprop."""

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
        self.stubs = Path(stubs.name)
        # With GAMMASTEP_LINGER set, gammastep runs until stopped, as the real one does.
        self.stub(
            "gammastep",
            'echo "$@"\n'
            'if [ -n "$GAMMASTEP_LINGER" ]; then\n'
            "    trap 'exit 0' TERM\n"
            "    while :; do sleep 0.05; done\n"
            "fi\n",
        )
        # xprop -spy runs while its X server does: here, until the file X_SERVER_EXITED appears.
        self.stub("xprop", 'while [ ! -e "$X_SERVER_EXITED" ]; do sleep 0.05; done\n')
        self.environ = {
            **os.environ,
            "PATH": f"{stubs.name}:{os.environ['PATH']}",
            "WAYLAND_DISPLAY": "wayland-test",
        }
        for name in ("NIGHT_LIGHT_LOCATION", "DISPLAY"):
            self.environ.pop(name, None)

    def stub(self, name: str, script: str) -> None:
        command = self.stubs / name
        command.write_text("#!/bin/sh\n" + script)
        command.chmod(0o755)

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

    def test_stops_gammastep_once_the_x_server_exits(self) -> None:
        exited = self.stubs / "exited"
        # Ends the xprop stub even if the test fails first.
        self.addCleanup(exited.touch)
        environ = {
            **self.environ,
            "DISPLAY": ":9",
            "TZ": "Europe/Kyiv",
            "GAMMASTEP_LINGER": "1",
            "X_SERVER_EXITED": str(exited),
        }
        del environ["WAYLAND_DISPLAY"]
        process = subprocess.Popen(
            [str(SCRIPT), "-m", "randr"], env=environ, stdout=subprocess.PIPE, text=True
        )
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        assert process.stdout is not None
        self.addCleanup(process.stdout.close)
        self.assertEqual(process.stdout.readline(), "-l 50.43:30.52 -m randr\n")
        self.assertIsNone(process.poll())
        exited.touch()
        self.assertEqual(process.wait(timeout=5), 0)


if __name__ == "__main__":
    unittest.main()
