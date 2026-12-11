"""Exercise the status blocks without live desktop services, batteries, or window managers."""

from __future__ import annotations

from contextlib import ExitStack
from datetime import datetime
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
from types import SimpleNamespace
from typing import Any
import unittest
from unittest.mock import Mock, patch

SCRIPT = Path(__file__).resolve().parents[1] / "home.linux/.local/bin/desktop-status"
STATUS_LINE = runpy.run_path(str(SCRIPT))["status_line"]
GLOBALS = STATUS_LINE.__globals__
POLL_INTERVAL = GLOBALS["POLL_INTERVAL"]
# The readable, writable, and exceptional lists that select() returns.
Ready = tuple[list[object], list[object], list[object]]


def window(name: str, *, focused: bool = False, kind: str = "con") -> dict[str, Any]:
    return {"type": kind, "name": name, "focused": focused, "nodes": [], "floating_nodes": []}


class DesktopStatusTest(unittest.TestCase):
    def setUp(self) -> None:
        self.contexts = ExitStack()
        self.addCleanup(self.contexts.close)
        self.environ = self.contexts.enter_context(patch.dict(os.environ))
        for name in ("SWAYSOCK", "I3SOCK", "DISPLAY"):
            self.environ.pop(name, None)
        self.supply = Path(self.contexts.enter_context(tempfile.TemporaryDirectory()))
        self.runtime = Path(self.contexts.enter_context(tempfile.TemporaryDirectory()))
        self.environ.update(XDG_RUNTIME_DIR=str(self.runtime), WAYLAND_DISPLAY="wayland-1")
        self.proc = Path(self.contexts.enter_context(tempfile.TemporaryDirectory()))
        self.rules = self.supply / "evdev.lst"
        self.rules.write_text(
            "! layout\n  us   English (US)\n  ru   Russian\n"
            "! variant\n  dvorak   us: English (Dvorak)\n"
        )
        self.now = datetime(2026, 1, 2, 9, 5)
        self.contexts.enter_context(
            patch.dict(
                GLOBALS,
                {
                    "POWER_SUPPLY": self.supply,
                    "PROC": self.proc,
                    "XKB_RULES": self.rules,
                    "datetime": SimpleNamespace(now=lambda: self.now),
                },
            )
        )
        # Command output by full command line, or by command name for any arguments.
        self.outputs: dict[str, str | Exception] = {}
        self.mock_run = self.contexts.enter_context(patch("subprocess.run", side_effect=self.probe))

    def probe(self, args: tuple[str, ...], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        missing = FileNotFoundError(args[0])
        result = self.outputs.get(" ".join(args), self.outputs.get(args[0], missing))
        if isinstance(result, Exception):
            raise result
        return subprocess.CompletedProcess(args, 0, stdout=result)

    def commands(self) -> list[str]:
        return [" ".join(c.args[0]) for c in self.mock_run.call_args_list]

    def battery(self, name: str, **attrs: str) -> None:
        device = self.supply / name
        device.mkdir()
        for key, value in {"type": "Battery", **attrs}.items():
            (device / key).write_text(value + "\n")

    def gammastep(
        self, period: str, pid: int = 42, command: str = "gammastep", display: str = "wayland-1"
    ) -> None:
        process = self.proc / str(pid)
        process.mkdir(exist_ok=True)
        (process / "comm").write_text(command + "\n")
        (self.runtime / f"gammastep-period-{display}").write_text(f"{period} {pid}\n")

    def sway_keyboard(self, active: str, *layouts: str) -> None:
        devices = [
            {"type": "pointer"},
            {"type": "keyboard", "xkb_active_layout_name": active, "xkb_layout_names": layouts},
        ]
        self.outputs["swaymsg -r -t get_inputs"] = json.dumps(devices)

    def follow(self, select: object, read: object = None) -> list[str]:
        """Run the event loop until select() stops it; return each redraw as a plain line."""
        lines: list[str] = []
        self.contexts.enter_context(
            patch.dict(
                GLOBALS,
                {
                    "show": lambda state: lines.append(STATUS_LINE(state)),
                    "write": Mock(),
                    "select": select,
                    "os": SimpleNamespace(read=read, environ=os.environ),
                    "sys": SimpleNamespace(stdin=SimpleNamespace(fileno=lambda: 0)),
                    "time": SimpleNamespace(monotonic=lambda: 0),
                },
            )
        )
        with self.assertRaises(KeyboardInterrupt):
            GLOBALS["follow"]()
        return lines

    def ready(self, *indexes: int) -> Mock:
        """Report one event source ready per select() call, then stop the loop."""
        pending = iter(indexes)

        def select(readers: list[object], *_args: object) -> Ready:
            index = next(pending, None)
            if index is None:
                raise KeyboardInterrupt
            return [readers[index]], [], []

        return Mock(side_effect=select)

    def test_clock_only_when_optional_data_is_unavailable(self) -> None:
        self.outputs["wpctl"] = subprocess.TimeoutExpired("wpctl", 1)
        self.assertEqual(STATUS_LINE(), "2026-01-02 9:05")

    def test_laptop_segments(self) -> None:
        self.battery("BAT0", capacity="12", status="Discharging")
        self.battery("BAT1", capacity="0", present="0")
        self.battery("BAT2", capacity="80", status="Discharging")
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
            "\U000f007a 12%!   \U000f0081 80%-   \U000f057e 35%   \U000f00af 1   \U000f05a9   "
            "2026-01-02 9:05",
        )

    def test_charging_full_muted_and_ethernet(self) -> None:
        self.battery("BAT0", capacity="53", status="Charging")
        self.battery("BAT1", capacity="100", status="Full")
        self.now = self.now.replace(hour=18)
        self.outputs.update(
            {
                "wpctl": "Volume: 0.35 [MUTED]\n",
                "nmcli": "wifi:disconnected\nethernet:connected (externally)\n",
                "bluetoothctl": "",
            }
        )
        self.assertEqual(
            STATUS_LINE(),
            "\U000f0084 53%+   \U000f0079 100%   \U000f0581 35%   \U000f0200   2026-01-02 18:05",
        )

    def test_disconnected_wifi_does_not_count_loopback(self) -> None:
        self.outputs["nmcli"] = "wifi:disconnected\nloopback:connected (externally)\n"
        self.assertEqual(STATUS_LINE(), "\U000f05aa   2026-01-02 9:05")

    def test_blocks_carry_gaps_colors_and_stable_width(self) -> None:
        self.environ["I3SOCK"] = "/run/i3.sock"
        self.outputs["i3-msg -r -t get_tree"] = json.dumps(window("editor", focused=True))
        self.battery("BAT0", capacity="12", status="Discharging")
        self.outputs.update({"wpctl": "Volume: 0.35 [MUTED]\n", "nmcli": "wifi:disconnected\n"})
        write = Mock()
        with patch.dict(GLOBALS, {"write": write}):
            GLOBALS["show"](GLOBALS["read_state"]())
        text = write.call_args.args[0]
        self.assertTrue(text.endswith(",\n"))
        blocks = {block["name"]: block for block in json.loads(text[:-2])}
        self.assertEqual(list(blocks), ["title", "battery", "volume", "network", "clock", "edge"])
        self.assertEqual(blocks["title"]["color"], GLOBALS["TITLE_COLOR"])
        self.assertEqual(blocks["battery"]["color"], GLOBALS["ALERT"])
        self.assertEqual(blocks["volume"]["color"], GLOBALS["INACTIVE"])
        self.assertEqual(blocks["volume"]["min_width"], "\U000f057e 99%")
        self.assertEqual(blocks["network"]["color"], GLOBALS["INACTIVE"])
        self.assertNotIn("color", blocks["clock"])
        # Wider gaps set the title, the status blocks, and the clock apart, and a blank block
        # rather than bar padding insets the clock from the screen edge.
        self.assertEqual(
            [(block["separator"], block["separator_block_width"]) for block in blocks.values()],
            [(False, 28), (False, 14), (False, 14), (False, 28), (False, 0), (False, 0)],
        )
        self.assertEqual((blocks["edge"]["full_text"], blocks["edge"]["min_width"]), ("\u200b", 10))

    def test_icons_are_raised_and_keep_the_text_height(self) -> None:
        self.battery("BAT0", capacity="80", status="Discharging")
        self.outputs["nmcli"] = "wifi:connected\n"
        self.now = self.now.replace(hour=18)
        protocol_block = GLOBALS["protocol_block"]
        battery, network, clock = (
            protocol_block(b, 20) for b in GLOBALS["blocks"](GLOBALS["read_state"]())
        )
        icon = '<span rise="1024">{}</span><span font_family="monospace">\u200b</span>'
        self.assertEqual(battery["full_text"], icon.format("\U000f0081") + " 80%-")
        self.assertEqual(network["full_text"], icon.format("\U000f05a9"))
        self.assertEqual((battery["markup"], network["markup"]), ("pango", "pango"))
        self.assertNotIn("icon", battery)
        # Text without an icon, such as a window title, stays plain and needs no escaping.
        self.assertEqual(clock, {**clock, "full_text": "2026-01-02 18:05"})
        self.assertNotIn("markup", clock)

    def test_night_light_at_night_at_twilight_and_paused(self) -> None:
        self.gammastep("night")
        self.assertEqual(STATUS_LINE(), "\U000f0594   2026-01-02 9:05")
        self.gammastep("transition")
        self.assertEqual(STATUS_LINE(), "\U000f059a   2026-01-02 9:05")
        self.gammastep("none")
        self.assertEqual(
            GLOBALS["night_light"](),
            [
                {
                    "name": "night_light",
                    "icon": "\U000f0594",
                    "full_text": "",
                    "color": GLOBALS["INACTIVE"],
                }
            ],
        )

    def test_night_light_hidden_in_daytime_and_once_gammastep_exits(self) -> None:
        self.gammastep("daytime")
        self.assertEqual(STATUS_LINE(), "2026-01-02 9:05")
        # The hook that runs as gammastep exits can record a PID another process holds.
        self.gammastep("none", pid=1, command="systemd")
        self.assertEqual(STATUS_LINE(), "2026-01-02 9:05")
        (self.runtime / "gammastep-period-wayland-1").write_text("night 4")
        self.assertEqual(STATUS_LINE(), "2026-01-02 9:05")

    def test_night_light_follows_the_gammastep_of_its_own_display(self) -> None:
        self.gammastep("night", pid=42, display="wayland-1")
        self.gammastep("none", pid=43, display=":1")
        self.assertEqual(GLOBALS["gammastep"](), ("night", 42))
        del self.environ["WAYLAND_DISPLAY"]
        self.environ["DISPLAY"] = ":1"
        self.assertEqual(GLOBALS["gammastep"](), ("none", 43))

    def test_night_light_click_signals_the_recorded_gammastep(self) -> None:
        self.gammastep("night")
        kill = self.contexts.enter_context(
            patch("os.kill", side_effect=lambda *_args: self.gammastep("none"))
        )
        sleep = self.contexts.enter_context(patch("time.sleep"))
        self.assertEqual(GLOBALS["click"]({"name": "night_light", "button": 1}), ["night_light"])
        kill.assert_called_once_with(42, GLOBALS["signal"].SIGUSR1)
        sleep.assert_not_called()
        self.assertEqual(GLOBALS["night_light"]()[0]["color"], GLOBALS["INACTIVE"])

        kill.reset_mock()
        (self.runtime / "gammastep-period-wayland-1").unlink()
        GLOBALS["click"]({"name": "night_light", "button": 1})
        kill.assert_not_called()

    def test_focused_window_title(self) -> None:
        self.environ["I3SOCK"] = "/run/i3.sock"
        long_title = "x" * 100
        workspace = window("1", kind="workspace")
        workspace["nodes"] = [window("editor"), window(long_title, focused=True)]
        workspace["floating_nodes"] = [window("dialog", kind="floating_con")]
        self.outputs["i3-msg -r -t get_tree"] = json.dumps({"nodes": [workspace]})
        title = "x" * 79 + "…"
        self.assertEqual(STATUS_LINE(), f"{title}   2026-01-02 9:05")
        self.assertEqual(GLOBALS["window_title"]()[0]["short_text"], "x" * 29 + "…")

        workspace["nodes"][1]["focused"] = False
        workspace["floating_nodes"][0]["focused"] = True
        self.outputs["i3-msg -r -t get_tree"] = json.dumps({"nodes": [workspace]})
        self.assertEqual(STATUS_LINE(), "dialog   2026-01-02 9:05")

    def test_empty_workspace_has_no_title(self) -> None:
        self.environ["SWAYSOCK"] = "/run/sway.sock"
        tree = {"nodes": [window("1", focused=True, kind="workspace")]}
        self.outputs["swaymsg -r -t get_tree"] = json.dumps(tree)
        self.assertEqual(STATUS_LINE(), "2026-01-02 9:05")

    def test_sway_layout_code(self) -> None:
        self.environ.update(SWAYSOCK="/run/sway.sock", DISPLAY=":0")
        self.sway_keyboard("Russian", "English (US)", "Russian")
        self.assertEqual(STATUS_LINE(), "\U000f030c RU   2026-01-02 9:05")
        self.sway_keyboard("English (Dvorak)", "English (Dvorak)", "Russian")
        self.assertEqual(STATUS_LINE(), "\U000f030c US   2026-01-02 9:05")

    def test_single_layout_is_hidden(self) -> None:
        self.environ["SWAYSOCK"] = "/run/sway.sock"
        self.sway_keyboard("English (US)", "English (US)")
        self.assertEqual(STATUS_LINE(), "2026-01-02 9:05")

    def test_x11_layout_code(self) -> None:
        self.environ["DISPLAY"] = ":0"
        self.outputs["setxkbmap"] = "rules:      evdev\nlayout:     us,ru,ua\n"
        xkb = SimpleNamespace(group=lambda: 2)
        self.contexts.enter_context(patch.dict(GLOBALS, {"xkb": lambda: xkb}))
        self.assertEqual(STATUS_LINE(), "\U000f030c UA   2026-01-02 9:05")

    def test_volume_clicks(self) -> None:
        self.assertEqual(GLOBALS["click"]({"name": "volume", "button": 1}), ["volume"])
        self.assertEqual(GLOBALS["click"]({"name": "volume", "button": 4}), ["volume"])
        self.assertEqual(GLOBALS["click"]({"name": "clock", "button": 1}), [])
        self.assertEqual(
            self.commands(),
            [
                "wpctl set-mute @DEFAULT_AUDIO_SINK@ toggle",
                "wpctl set-volume -l 1.0 @DEFAULT_AUDIO_SINK@ 5%+",
            ],
        )

    def test_layout_clicks(self) -> None:
        self.environ["SWAYSOCK"] = "/run/sway.sock"
        GLOBALS["click"]({"name": "layout", "button": 3})
        self.assertEqual(self.commands(), ["swaymsg input type:keyboard xkb_switch_layout prev"])

        del self.environ["SWAYSOCK"]
        self.environ["DISPLAY"] = ":0"
        self.outputs["setxkbmap"] = "layout:     us,ru,ua\n"
        xkb = Mock(group=Mock(return_value=2))
        self.contexts.enter_context(patch.dict(GLOBALS, {"xkb": lambda: xkb}))
        GLOBALS["click"]({"name": "layout", "button": 1})
        xkb.lock.assert_called_once_with(0)

    def test_click_events_from_the_bar(self) -> None:
        self.contexts.enter_context(patch("subprocess.Popen", side_effect=FileNotFoundError))
        self.outputs["wpctl"] = "Volume: 0.35\n"
        chunks = iter(
            [
                b'[\n{"name": "volume", "button": 1}\n',
                b',{"name": "clock", "button": 1}\n,{"name": "volume", "butt',
            ]
        )

        def read(*_args: object) -> bytes:
            self.outputs["wpctl"] = "Volume: 0.35 [MUTED]\n"
            return next(chunks)

        lines = self.follow(self.ready(0, 0), read)
        self.assertEqual(
            lines, ["\U000f057e 35%   2026-01-02 9:05", "\U000f0581 35%   2026-01-02 9:05"]
        )
        self.assertEqual(self.commands().count("wpctl set-mute @DEFAULT_AUDIO_SINK@ toggle"), 1)

    def test_sink_event_refreshes_only_audio_before_the_next_poll(self) -> None:
        audio = Mock()
        self.contexts.enter_context(patch("subprocess.Popen", return_value=audio))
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

        lines = self.follow(self.ready(1, 1, 1), read)
        self.assertEqual(
            lines,
            [
                "\U000f057e 35%   \U000f05a9   2026-01-02 9:05",
                "\U000f057e 40%   \U000f05a9   2026-01-02 9:05",
            ],
        )
        self.assertEqual(
            [command.split()[0] for command in self.commands()],
            ["wpctl", "bluetoothctl", "nmcli", "wpctl"],
        )
        audio.kill.assert_called_once()
        audio.wait.assert_called_once()

    def test_sway_events_refresh_the_layout_and_title(self) -> None:
        self.environ["SWAYSOCK"] = "/run/sway.sock"
        popen = self.contexts.enter_context(patch("subprocess.Popen"))
        self.sway_keyboard("English (US)", "English (US)", "Russian")
        self.outputs["swaymsg -r -t get_tree"] = json.dumps(window("shell", focused=True))

        def read(*_args: object) -> bytes:
            self.sway_keyboard("Russian", "English (US)", "Russian")
            self.outputs["swaymsg -r -t get_tree"] = json.dumps(window("editor", focused=True))
            return b'{"change": "xkb_layout"}\n'

        # Sources in order: clicks, audio, windows, keyboard.
        lines = self.follow(self.ready(3, 2), read)
        self.assertEqual(
            lines,
            [
                "shell   \U000f030c US   2026-01-02 9:05",
                "shell   \U000f030c RU   2026-01-02 9:05",
                "editor   \U000f030c RU   2026-01-02 9:05",
            ],
        )
        self.assertEqual(
            [c.args[0] for c in popen.call_args_list],
            [
                ["pactl", "subscribe"],
                ["swaymsg", "-t", "subscribe", "-m", '["window", "workspace"]'],
                ["swaymsg", "-t", "subscribe", "-m", '["input"]'],
            ],
        )

    def test_i3_watches_windows_with_i3_msg_and_layouts_with_xkb(self) -> None:
        self.environ.update(I3SOCK="/run/i3.sock", DISPLAY=":0")
        sources = GLOBALS["event_sources"]()
        self.assertEqual(list(sources), ["audio", "windows", "keyboard"])
        self.assertEqual(sources["keyboard"], GLOBALS["Xkb"].watch)
        popen = self.contexts.enter_context(patch("subprocess.Popen"))
        sources["windows"]()
        self.assertEqual(popen.call_args.args[0][0], "i3-msg")

    def test_missing_subscribers_fall_back_to_polling(self) -> None:
        popen = self.contexts.enter_context(
            patch("subprocess.Popen", side_effect=FileNotFoundError)
        )
        clock = [0.0]

        def select(
            readers: list[object], _writers: object, _errors: object, timeout: float
        ) -> Ready:
            self.assertEqual(len(readers), 1)  # Only the bar's clicks.
            clock[0] += timeout
            if clock[0] > 2 * POLL_INTERVAL:
                raise KeyboardInterrupt
            return [], [], []

        show = Mock()
        self.contexts.enter_context(
            patch.dict(
                GLOBALS,
                {
                    "show": show,
                    "write": Mock(),
                    "select": select,
                    "sys": SimpleNamespace(stdin=SimpleNamespace(fileno=lambda: 0)),
                    "time": SimpleNamespace(monotonic=lambda: clock[0]),
                },
            )
        )
        with self.assertRaises(KeyboardInterrupt):
            GLOBALS["follow"]()
        # Each poll redraws and retries the missing subscriber.
        self.assertEqual(show.call_count, 3)
        self.assertEqual(popen.call_count, 3)
