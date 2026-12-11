"""Test the Sway and i3 exit helper against canned window trees."""

from __future__ import annotations

from collections.abc import Sequence
from contextlib import ExitStack
import json
from pathlib import Path
import runpy
import tempfile
from typing import Any
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "home.linux/.local/bin/wm-exit"
HELPER = runpy.run_path(str(SCRIPT))


def node(
    con: int, kind: str = "con", children: Sequence[Any] = (), **fields: Any
) -> dict[str, Any]:
    return {"id": con, "type": kind, "nodes": list(children), "floating_nodes": [], **fields}


def workspace(*windows: dict[str, Any], floating: Sequence[Any] = ()) -> dict[str, Any]:
    space = node(3, "workspace", windows, floating_nodes=list(floating))
    return node(1, "root", [node(2, "output", [space])])


class ExecCalledError(Exception):
    """Stands in for os.execlp, which never returns."""


class WindowIdsTest(unittest.TestCase):
    def ids(self, tree: dict[str, Any]) -> list[int]:
        return sorted(HELPER["window_ids"](tree))

    def test_finds_wayland_and_x11_windows_at_any_depth(self) -> None:
        split = node(10, children=[node(11, pid=100, window=None), node(12, window=0x400001)])
        tree = workspace(split, floating=[node(13, "floating_con", pid=101)])
        self.assertEqual(self.ids(tree), [11, 12, 13])

    def test_skips_split_containers_and_i3_placeholders(self) -> None:
        tree = workspace(node(10, children=[node(11, window=None)]))
        self.assertEqual(self.ids(tree), [])

    def test_keeps_i3_docks(self) -> None:
        dock = node(20, "dockarea", [node(21, window=0x200001)])
        tree = node(1, "root", [node(2, "output", [dock, node(3, "workspace")])])
        self.assertEqual(self.ids(tree), [])


class MainTest(unittest.TestCase):
    def setUp(self) -> None:
        self.contexts = contexts = ExitStack()
        self.addCleanup(contexts.close)
        self.argv = contexts.enter_context(patch("sys.argv", ["wm-exit", "sway"]))
        runtime = contexts.enter_context(tempfile.TemporaryDirectory())
        sockets = {"SWAYSOCK": f"{runtime}/sway-ipc.sock", "I3SOCK": f"{runtime}/i3-ipc.sock"}
        contexts.enter_context(patch.dict("os.environ", {"XDG_RUNTIME_DIR": runtime, **sockets}))
        self.trees: list[dict[str, Any]] = []
        self.tree = contexts.enter_context(patch("subprocess.check_output"))
        self.tree.side_effect = lambda _: json.dumps(self.trees.pop(0))
        self.send_command = contexts.enter_context(patch("subprocess.run"))
        self.exec = contexts.enter_context(patch("os.execlp", side_effect=ExecCalledError))
        self.nag = contexts.enter_context(patch("subprocess.Popen"))
        contexts.enter_context(patch("time.sleep"))
        self.clock = contexts.enter_context(patch("time.monotonic", return_value=100))

    def main(self, *trees: dict[str, Any]) -> tuple[str, ...]:
        self.trees = list(trees)
        with self.assertRaises(ExecCalledError):
            HELPER["main"]()
        return self.exec.call_args.args

    def test_exits_without_killing_when_no_windows_are_open(self) -> None:
        self.assertEqual(self.main(workspace()), ("swaymsg", "swaymsg", "exit"))
        self.send_command.assert_not_called()

    def test_closes_every_window_and_exits_once_they_are_gone(self) -> None:
        windows = workspace(node(11, pid=100), node(12, pid=101))
        self.assertEqual(self.main(windows, windows, workspace()), ("swaymsg", "swaymsg", "exit"))
        self.assertEqual(
            self.send_command.call_args.args[0], ["swaymsg", "[con_id=11] kill; [con_id=12] kill"]
        )

    def outlast_timeout(self, *trees: dict[str, Any]) -> None:
        def tick(_: float) -> None:
            self.clock.return_value += HELPER["TIMEOUT_SECONDS"]

        self.contexts.enter_context(patch("time.sleep", side_effect=tick))
        self.trees = list(trees)

    def test_offers_to_exit_anyway_and_exits_once_the_last_window_closes(self) -> None:
        prompt = workspace(node(11, pid=100))
        self.outlast_timeout(prompt, prompt, workspace())
        self.nag.return_value.poll.return_value = None
        with self.assertRaises(ExecCalledError):
            HELPER["main"]()
        self.assertEqual(
            self.nag.call_args.args[0],
            [
                "swaynag",
                "-t",
                "warning",
                "-m",
                "1 window still open. Exit anyway?",
                "-Z",
                "Exit anyway",
                "swaymsg exit",
            ],
        )
        self.assertEqual(self.exec.call_args.args, ("swaymsg", "swaymsg", "exit"))

    def test_keeps_the_session_when_the_nag_bar_is_dismissed(self) -> None:
        prompt = workspace(node(11, pid=100))
        self.outlast_timeout(prompt, prompt)
        self.nag.return_value.poll.return_value = 0
        HELPER["main"]()
        self.exec.assert_not_called()

    def test_keeps_the_session_when_the_bar_is_dismissed_as_the_last_window_closes(self) -> None:
        prompt = workspace(node(11, pid=100))
        self.outlast_timeout(prompt, prompt, workspace())
        self.nag.return_value.poll.side_effect = [None, 0]
        HELPER["main"]()
        self.exec.assert_not_called()

    def test_leaves_windows_alone_while_another_exit_runs(self) -> None:
        first = HELPER["lock"](HELPER["SESSIONS"]["sway"])
        self.addCleanup(first.close)
        HELPER["main"]()
        self.tree.assert_not_called()
        self.send_command.assert_not_called()
        self.exec.assert_not_called()

    def test_locks_each_window_manager_session_separately(self) -> None:
        first = HELPER["lock"](HELPER["SESSIONS"]["sway"])
        self.addCleanup(first.close)
        self.argv[1:] = ["i3"]
        self.assertEqual(self.main(workspace()), ("i3-msg", "i3-msg", "exit"))

    def test_uses_the_tools_of_the_named_window_manager(self) -> None:
        self.argv[1:] = ["i3"]
        self.assertEqual(self.main(workspace()), ("i3-msg", "i3-msg", "exit"))

    def test_refuses_an_unknown_window_manager(self) -> None:
        self.argv[1:] = ["xfwm4"]
        with self.assertRaisesRegex(SystemExit, "Usage"):
            HELPER["main"]()
        self.exec.assert_not_called()


if __name__ == "__main__":
    unittest.main()
