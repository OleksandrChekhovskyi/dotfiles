"""Exercise the shared status line without live desktop services or batteries."""

from __future__ import annotations

from contextlib import ExitStack
from datetime import datetime
from pathlib import Path
import runpy
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

SCRIPT = Path(__file__).resolve().parents[1] / "home.linux/.local/bin/desktop-status"
STATUS_LINE = runpy.run_path(str(SCRIPT))["status_line"]


class DesktopStatusTest(unittest.TestCase):
    def setUp(self) -> None:
        self.contexts = ExitStack()
        self.addCleanup(self.contexts.close)
        self.supply = Path(self.contexts.enter_context(tempfile.TemporaryDirectory()))
        self.now = datetime(2026, 1, 2, 9, 5)
        self.contexts.enter_context(
            patch.dict(
                STATUS_LINE.__globals__,
                {
                    "POWER_SUPPLY": self.supply,
                    "datetime": SimpleNamespace(now=lambda: self.now),
                },
            )
        )
        self.outputs: dict[str, str | Exception] = {}
        self.mock_run = self.contexts.enter_context(patch("subprocess.run", side_effect=self.probe))

    def probe(self, args: tuple[str, ...], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        result = self.outputs.get(args[0], FileNotFoundError(args[0]))
        if isinstance(result, Exception):
            raise result
        return subprocess.CompletedProcess(args, 0, stdout=result)

    def battery(self, name: str, **attrs: str) -> None:
        device = self.supply / name
        device.mkdir()
        for key, value in {"type": "Battery", **attrs}.items():
            (device / key).write_text(value + "\n")

    def test_clock_only_when_optional_data_is_unavailable(self) -> None:
        self.outputs["wpctl"] = subprocess.TimeoutExpired("wpctl", 1)
        self.assertEqual(STATUS_LINE(), "2026-01-02 9:05")

    def test_laptop_segments(self) -> None:
        self.battery("BAT0", capacity="12", status="Discharging")
        self.battery("BAT1", capacity="0", present="0")
        self.battery("mouse", capacity="52", scope="Device")
        self.outputs.update(
            {
                "wpctl": "Volume: 0.35\n",
                "nmcli": "wifi:connected\nloopback:connected (externally)\n",
                "bluetoothctl": "Device 00:00:00:00:00:01 Keyboard\n",
            }
        )
        self.assertEqual(
            STATUS_LINE(),
            "🔋 12%!  │  🔊 35%  │  Wi-Fi  │  BT 1  │  2026-01-02 9:05",
        )

    def test_charging_muted_and_ethernet(self) -> None:
        self.battery("BAT0", capacity="53", status="Charging")
        self.now = self.now.replace(hour=18)
        self.outputs.update(
            {
                "wpctl": "Volume: 0.35 [MUTED]\n",
                "nmcli": "wifi:disconnected\nethernet:connected (externally)\n",
                "bluetoothctl": "",
            }
        )
        self.assertEqual(STATUS_LINE(), "⚡ 53%  │  🔇  │  Ethernet  │  2026-01-02 18:05")

    def test_disconnected_wifi_does_not_count_loopback(self) -> None:
        self.outputs["nmcli"] = "wifi:disconnected\nloopback:connected (externally)\n"
        self.assertEqual(STATUS_LINE(), "No Wi-Fi/LAN  │  2026-01-02 9:05")

    def test_sink_event_refreshes_only_audio_before_the_next_poll(self) -> None:
        audio = Mock()
        self.contexts.enter_context(patch("subprocess.Popen", return_value=audio))
        outputs: list[str] = []
        self.outputs["wpctl"] = "Volume: 0.35\n"
        self.outputs["nmcli"] = "wifi:connected\n"
        chunks = iter(
            [
                b"Event 'change' on client #2\nEvent 'change' on sink-input #3\n",
                b"Event 'change' on si",
                b"nk #1\n",
            ]
        )

        def read(*_args: object) -> bytes:
            self.outputs["wpctl"] = "Volume: 0.40\n"
            return next(chunks)

        globals_ = STATUS_LINE.__globals__
        self.contexts.enter_context(
            patch.dict(
                globals_,
                {
                    "show": lambda details: outputs.append(STATUS_LINE(details)),
                    "select": Mock(
                        side_effect=[([audio.stdout], [], [])] * 3 + [KeyboardInterrupt]
                    ),
                    "os": SimpleNamespace(read=read),
                    "time": SimpleNamespace(monotonic=lambda: 0),
                },
            )
        )
        with self.assertRaises(KeyboardInterrupt):
            globals_["follow"]()
        self.assertEqual(
            outputs,
            [
                "🔊 35%  │  Wi-Fi  │  2026-01-02 9:05",
                "🔊 40%  │  Wi-Fi  │  2026-01-02 9:05",
            ],
        )
        self.assertEqual(
            [c.args[0][0] for c in self.mock_run.call_args_list],
            ["nmcli", "bluetoothctl", "wpctl", "wpctl"],
        )
        audio.kill.assert_called_once()
        audio.wait.assert_called_once()

    def test_missing_pactl_falls_back_to_polling(self) -> None:
        self.contexts.enter_context(patch("subprocess.Popen", side_effect=FileNotFoundError))
        sleep = Mock(side_effect=[None, KeyboardInterrupt])
        show = Mock()
        globals_ = STATUS_LINE.__globals__
        self.contexts.enter_context(
            patch.dict(
                globals_,
                {
                    "show": show,
                    "time": SimpleNamespace(monotonic=lambda: 0, sleep=sleep),
                },
            )
        )
        with self.assertRaises(KeyboardInterrupt):
            globals_["follow"]()
        self.assertEqual(show.call_count, 2)
        self.assertEqual([c.args for c in sleep.call_args_list], [(3,), (3,)])
