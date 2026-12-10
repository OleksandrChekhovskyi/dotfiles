#!/usr/bin/env python3
"""Reconcile named groups of pinned Git repositories (Python 3.11+, Unix).

Requires Git. plugins.json declares groups, each with a target directory and a list of
repositories given as a URL and a branch or tag ref; plugins.lock pins every repository to
an exact commit. Track both files in Git. Targets support ~ and ${XDG_DATA_HOME} (default
~/.local/share). The optional group setting "editor" names the editor a group belongs to:
its help indexes are built with that binary, and the whole group is skipped with a message
when the binary is not on PATH, so a machine with only one editor installed still syncs.

sync installs the locked commits and never selects newer ones, so a missing or stale pin
requires an explicit update. sync and status cover every group when none is named, which with
the skipping above means whatever this machine has an editor for; update takes a group, or
--all to bump every pin. Add a repository by editing the manifest and running
update GROUP NAME; remove one by deleting its entry and running sync GROUP. A repository
pinned to a tag ref stays on that tag, so bumping it means editing ref in the manifest rather
than running update. blink.cmp is pinned this way because it downloads a prebuilt library for
the release it is checked out at. Changing a group's target means emptying its repository list
and syncing at the old target first, then restoring the list under the new one.

Ownership records live under ${XDG_STATE_HOME:-~/.local/state}/dotfiles/plugins. Keep that
state: existing directories cannot be adopted without it. Unknown paths, changed origins, and
local edits are refused, so every checkout this script deletes is reproducible: check out an
older plugins.lock and sync to get it back.

link GROUP NAME PATH replaces a checkout with a symlink to an existing clone of the same origin,
so a fork can be developed in place and loaded by the editor without a push. Links are recorded
in the state directory, never in the manifest, because the path is machine-specific. sync and
update move a linked clone to its pin, resetting its branch so a rebased fork follows, only when
nothing could be lost: the work tree is clean, HEAD is already on origin, and a checked-out
branch tracks the manifest ref. A clone ahead of its pin stays until update pins its pushed
work; otherwise they report why the clone stayed. update still resolves the pin from the
remote, so bumping the lock means pushing first. unlink GROUP NAME drops the symlink, and the
next sync restores the pin.

Dependencies must be listed explicitly. Submodules, binary installation, and build hooks are
not supported; treesitter.py builds Neovim's parsers from the checkout this script installs.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Any, Iterator

ROOT = Path(__file__).resolve().parent
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*\Z")
SHA = re.compile(r"[0-9a-f]{40}\Z")
IN_PROGRESS = ("rebase-merge", "rebase-apply", "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD",
               "sequencer", "BISECT_LOG")


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    value = json.loads(path.read_text())
    if not isinstance(value, dict):
        raise ValueError(f"{path}: expected an object")
    return value


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            json.dump(value, file, indent=2, sort_keys=True)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def git(*args: str, cwd: Path | None = None) -> str:
    result = subprocess.run(
        ["git", *args], cwd=cwd, text=True, capture_output=True,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
    )
    if result.returncode:
        raise ValueError(result.stderr.strip() or f"git failed: {args}")
    return result.stdout.strip()


def expand_target(value: str) -> Path:
    # Never evaluate shell expressions.
    if not isinstance(value, str):
        raise ValueError("target must be a string")
    value = value.replace("${XDG_DATA_HOME}",
                          os.environ.get("XDG_DATA_HOME") or "~/.local/share")
    if "$" in value:
        raise ValueError(f"unsupported target variable: {value}")
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise ValueError(f"target must be absolute: {value}")
    return path.resolve()


def manifest(path: Path) -> dict[str, Any]:
    data = read_json(path)
    if set(data) != {"groups"} or not isinstance(data["groups"], dict):
        raise ValueError("manifest must contain a groups object")
    groups = data["groups"]
    targets: list[Path] = []
    for group, spec in groups.items():
        if (not NAME.fullmatch(group) or not isinstance(spec, dict)
                or not {"target", "repos"} <= spec.keys()
                or set(spec) - {"target", "repos", "editor"}):
            raise ValueError(f"invalid group: {group}")
        if "editor" in spec and not (isinstance(spec["editor"], str)
                                     and NAME.fullmatch(spec["editor"])):
            raise ValueError(f"{group}: editor must be the name of a binary on PATH")
        target = expand_target(spec["target"])
        if target == Path.home().resolve() or target == Path("/"):
            raise ValueError(f"unsafe target: {target}")
        if any(target == old or target in old.parents or old in target.parents for old in targets):
            raise ValueError("group targets must not overlap")
        targets.append(target)
        if not isinstance(spec["repos"], dict):
            raise ValueError(f"{group}: repos must be an object")
        for name, repo in spec["repos"].items():
            if (not NAME.fullmatch(name) or not isinstance(repo, dict)
                    or set(repo) != {"url", "ref"}):
                raise ValueError(f"invalid repository: {group}/{name}")
            if any(not isinstance(v, str) or not v or v.startswith("-") for v in repo.values()):
                raise ValueError(f"invalid URL/ref: {group}/{name}")
            git("check-ref-format", repo["ref"])
            if not repo["ref"].startswith(("refs/heads/", "refs/tags/")):
                raise ValueError(f"{name}: use a full refs/heads/... or refs/tags/... ref")
    return groups


@contextmanager
def process_lock(path: Path) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("another plugin operation is running") from None
        yield


def inspect(path: Path, owner: dict[str, str]) -> tuple[str, bool]:
    if path.is_symlink() or not (path / ".git").is_dir():
        raise ValueError(f"not a Git checkout: {path}")
    # Clones made by hand commonly carry the .git suffix a manifest URL omits.
    if (git("remote", "get-url", "origin", cwd=path).removesuffix(".git")
            != owner["url"].removesuffix(".git")):
        raise ValueError(f"origin changed: {path}")
    head = git("rev-parse", "HEAD", cwd=path)
    # Ignored build artifacts are not local work; plugins that download them fetch them again.
    dirty = bool(git("status", "--porcelain", "--untracked-files=all", cwd=path))
    return head, dirty


def inspect_link(path: Path, source: str, repo: dict[str, str]) -> tuple[str, bool]:
    if not path.is_symlink() or path.resolve() != Path(source):
        raise ValueError(f"not a link to {source}: {path}")
    return inspect(Path(source), repo)


def follow(clone: Path, repo: dict[str, str], commit: str) -> str | None:
    """Move a linked clone to commit unless that could lose work; return why it stays."""
    if inspect(clone, repo)[1]:
        return "local changes"
    if any((clone / ".git" / name).exists() for name in IN_PROGRESS):
        return "a Git operation is in progress"
    branch = git("rev-parse", "--symbolic-full-name", "HEAD", cwd=clone)
    seen: list[str] = []
    if branch != "HEAD":
        # Ref names cannot contain ":".
        remote, ref, upstream = git(
            "for-each-ref", "--format=%(upstream:remotename):%(upstream:remoteref):%(upstream)",
            branch, cwd=clone).split(":", 2)
        if (remote, ref) != ("origin", repo["ref"]):
            return f"{branch.removeprefix('refs/heads/')} does not track {repo['ref']}"
        seen = git("log", "--walk-reflogs", "--ignore-missing", "--format=%H", upstream,
                   cwd=clone).split()

    def succeeds(*args: str) -> bool:
        try:
            git(*args, cwd=clone)
        except ValueError:
            return False
        return True

    def on_origin() -> bool:
        return bool(git("for-each-ref", "--contains", "HEAD", "refs/remotes/origin/", cwd=clone))

    def has_pin() -> bool:
        return succeeds("rev-parse", "--verify", "--quiet", f"{commit}^{{commit}}")

    # Pushed fork work waits for update to pin it rather than being rewound.
    if succeeds("merge-base", "--is-ancestor", commit, "HEAD"):
        return "ahead of the pin"
    # Fetching a rebased branch drops its old commits from the origin refs but not from the
    # upstream's reflog, so check both before fetching, and the refreshed refs after.
    published = on_origin() or bool(
        seen and not git("rev-list", "-n1", "HEAD", "--not", *seen, cwd=clone))
    # The clone's hooks are not this script's to run, and a failing one would misreport the move.
    no_hooks = ("-c", "core.hooksPath=/dev/null")
    if not (published and has_pin()):
        try:
            git(*no_hooks, "fetch", "--quiet", "origin", cwd=clone)
            if not has_pin():
                git(*no_hooks, "fetch", "--quiet", "origin", commit, cwd=clone)
        except ValueError as error:
            return f"fetch failed: {error}"
    if not (published or on_origin()):
        return "HEAD is not on origin"
    # Unlike reset, checkout can refuse to replace ignored files.
    target = ["-B", branch.removeprefix("refs/heads/")] if branch != "HEAD" else ["--detach"]
    try:
        git(*no_hooks, "checkout", "--quiet", "--no-overwrite-ignore", *target, commit, cwd=clone)
    except ValueError as error:
        return str(error)
    return None


def discard(path: Path) -> None:
    """Delete a checkout this script owns; callers must have refused any local changes first."""
    shutil.rmtree(path)
    print(f"delete {path}")


def helptags(path: Path, editor: str) -> None:
    doc = path / "doc"
    if not doc.is_dir():
        return
    result = subprocess.run(
        [editor, "-u", "NONE", "-i", "NONE", "-n", "-es",
         "-c", "execute 'helptags ' . fnameescape($DOTFILES_PLUGIN_DOC)", "-c", "qa!"],
        env={**os.environ, "DOTFILES_PLUGIN_DOC": str(doc)}, capture_output=True, text=True,
    )
    if result.returncode:
        raise ValueError(f"helptags failed: {doc}: {result.stderr.strip()}")
    with (path / ".git/info/exclude").open("a") as file:
        file.write("\n/doc/tags\n/doc/tags-??\n")


def checkout(parent: Path, repo: dict[str, str], commit: str | None) -> tuple[Path, str]:
    parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".plugins-", dir=parent))
    try:
        git("init", "--quiet", str(staging))
        git("remote", "add", "origin", repo["url"], cwd=staging)
        git("fetch", "--quiet", "--depth=1", "origin", commit or repo["ref"], cwd=staging)
        resolved = git("rev-parse", "FETCH_HEAD^{commit}", cwd=staging)
        if commit and resolved != commit:
            raise ValueError(f"requested {commit}, fetched {resolved}")
        git("-c", "core.hooksPath=/dev/null", "checkout", "--quiet", "--detach", resolved,
            cwd=staging)
        # Shallow fetches store no ref names; plugins that identify their own release
        # with "git describe" need one.
        git("update-ref", repo["ref"], resolved, cwd=staging)
        if (staging / ".gitmodules").exists():
            raise ValueError("submodules are not supported")
        return staging, resolved
    except BaseException:
        shutil.rmtree(staging)
        raise


def links(state_dir: Path) -> dict[str, dict[str, str]]:
    records = read_json(state_dir / "links.json")
    for group, entries in records.items():
        if not NAME.fullmatch(group) or not isinstance(entries, dict):
            raise ValueError(f"invalid link record: {group}")
        for name, source in entries.items():
            if (not NAME.fullmatch(name) or not isinstance(source, str)
                    or not Path(source).is_absolute()):
                raise ValueError(f"invalid link record: {group}/{name}")
    return records


def link(args: argparse.Namespace, state_dir: Path) -> None:
    spec = manifest(args.manifest).get(args.group)
    if not spec or args.name not in spec["repos"]:
        raise ValueError(f"unknown repository: {args.group}/{args.name}")
    if not args.path:
        raise ValueError("link requires the path of an existing clone")
    repo = spec["repos"][args.name]
    source = Path(args.path).expanduser().resolve()
    target = expand_target(spec["target"])
    if target == source or target in source.parents:
        raise ValueError(f"clone must live outside {target}")
    inspect(source, repo)
    state_path = state_dir / "installed.json"
    state = read_json(state_path)
    owners = state.get(args.group, {}).get("repos", {})
    path = target / args.name
    if path.is_symlink():
        path.unlink()
    elif path.exists():
        if args.name not in owners:
            raise ValueError(f"{path}: unowned path")
        head, dirty = inspect(path, owners[args.name])
        if dirty or head != owners[args.name]["commit"]:
            raise ValueError(f"{path}: local changes; refusing to replace checkout")
        discard(path)
    # Drop ownership before the symlink exists, so an interrupted run leaves nothing adopted.
    owners.pop(args.name, None)
    write_json(state_path, state)
    target.mkdir(parents=True, exist_ok=True)
    path.symlink_to(source)
    records = links(state_dir)
    records.setdefault(args.group, {})[args.name] = str(source)
    write_json(state_dir / "links.json", records)
    print(f"link {args.group}/{args.name} -> {source}")


def unlink(args: argparse.Namespace, state_dir: Path) -> None:
    spec = manifest(args.manifest).get(args.group)
    if not spec:
        raise ValueError(f"unknown group: {args.group}")
    records = links(state_dir)
    if args.name not in records.get(args.group, {}):
        raise ValueError(f"not linked: {args.group}/{args.name}")
    path = expand_target(spec["target"]) / args.name
    if path.is_symlink():
        path.unlink()
    del records[args.group][args.name]
    if not records[args.group]:
        del records[args.group]
    write_json(state_dir / "links.json", records)
    print(f"unlink {args.group}/{args.name}; sync {args.group} restores the pinned checkout")


def reconcile(args: argparse.Namespace, state_dir: Path) -> None:
    groups = manifest(args.manifest)
    lock = read_json(args.lockfile)
    state_path = state_dir / "installed.json"
    state = read_json(state_path)
    records = links(state_dir)
    for group, record in state.items():
        if (not NAME.fullmatch(group) or not isinstance(record, dict)
                or set(record) != {"target", "repos"}
                or not isinstance(record["repos"], dict)):
            raise ValueError(f"invalid ownership record: {group}")
        if str(expand_target(record["target"])) != record["target"]:
            raise ValueError(f"ownership target changed: {group}")
        for name, owner in record["repos"].items():
            if (not NAME.fullmatch(name) or not isinstance(owner, dict)
                    or set(owner) != {"url", "commit"}
                    or not isinstance(owner["url"], str)
                    or not isinstance(owner["commit"], str)
                    or not SHA.fullmatch(owner["commit"])):
                raise ValueError(f"invalid ownership record: {group}/{name}")
    for group, pins in lock.items():
        if not NAME.fullmatch(group) or not isinstance(pins, dict):
            raise ValueError(f"invalid lock group: {group}")
        for name, pin in pins.items():
            if (not NAME.fullmatch(name) or not isinstance(pin, dict)
                    or set(pin) != {"url", "ref", "commit"}
                    or any(not isinstance(value, str) for value in pin.values())
                    or not SHA.fullmatch(pin["commit"])):
                raise ValueError(f"invalid lock entry: {group}/{name}")
    if args.all and args.group:
        raise ValueError("specify either a group or --all")
    every = args.all or not args.group
    # Bumping every pin at once is a deliberate act, so update alone is refused; sync and
    # status describe the whole machine and are the commands typed without an argument.
    if every and not args.all and args.command == "update":
        raise ValueError("update takes a group, or --all to bump every pin")
    selected = sorted(set(groups) | set(state) | set(lock)) if every else [args.group]
    if args.name and (args.command != "update" or args.all):
        raise ValueError("a repository name requires update GROUP NAME")
    # Earlier versions moved replaced checkouts here instead of deleting them; the first sync
    # on each machine drops what they left. Remove this once every machine has synced.
    trash = state_dir / "trash"
    if trash.is_dir() and args.command != "status" and not args.dry_run:
        shutil.rmtree(trash, ignore_errors=True)
        print(f"delete {trash}")

    for group in selected:
        if group not in groups and group not in state:
            if group not in lock:
                raise ValueError(f"unknown group: {group}")
            print(f"{group}: remove stale lock entries (no local installation)")
            if args.command != "status" and not args.dry_run:
                del lock[group]
                write_json(args.lockfile, lock)
            continue
        previous = state.get(group, {})
        spec = groups.get(group, {"target": previous.get("target"), "repos": {}})
        # An editor missing from this machine is not an error: leave the group untouched,
        # pins included, so installing the editor later and syncing again is all it takes.
        editor = spec.get("editor")
        if editor and not shutil.which(editor):
            print(f"{group}: skipped ({editor} is not installed)")
            continue
        target = expand_target(spec["target"])
        if previous and previous["target"] != str(target):
            raise ValueError(f"{group}: target changed; empty and sync the old group first")
        owners = previous.get("repos", {})
        repos = spec["repos"]
        pins = lock.get(group, {})
        linked = records.get(group, {})
        if args.name and args.name not in repos:
            raise ValueError(f"unknown repository: {group}/{args.name}")
        if target.exists():
            unknown = {p.name for p in target.iterdir()} - owners.keys() - linked.keys()
            if unknown:
                raise ValueError(f"{target}: unowned paths: {', '.join(sorted(unknown))}")
        observations = {}
        for name, owner in owners.items():
            path = target / name
            if path.exists() or path.is_symlink():
                observations[name] = inspect(path, owner)
        heads = {name: inspect_link(target / name, source, repos[name])
                 for name, source in linked.items() if name in repos}

        # Validate the whole group before network access or filesystem changes.
        for name, repo in repos.items():
            updating = args.command == "update" and (not args.name or args.name == name)
            pin = pins.get(name, {})
            valid = (pin.get("url") == repo["url"] and pin.get("ref") == repo["ref"]
                     and bool(SHA.fullmatch(pin.get("commit", ""))))
            if not updating and not valid and args.command != "status":
                raise ValueError(f"{group}/{name}: missing/stale lock; run update {group} {name}")
            if name in heads:
                head, dirty = heads[name]
                pinned = (f", pinned {pin['commit'][:12]}"
                          if valid and not updating and head != pin["commit"] else "")
                print(f"{group}/{name}: linked {linked[name]} at {head[:12]}{pinned}"
                      f"{' (dirty)' if dirty else ''}")
                continue
            if name in observations:
                head, dirty = observations[name]
                if args.command != "status" and (dirty or head != owners[name]["commit"]):
                    raise ValueError(f"{group}/{name}: local changes; refusing to replace checkout")
            current = observations.get(name)
            status = "missing" if current is None else (
                "dirty" if current[1] else "ok" if valid and current[0] == pin["commit"]
                else "mismatched")
            print(f"{group}/{name}: {'update' if updating else status}")
        for name in sorted(owners.keys() - repos.keys()):
            head, dirty = observations.get(name, (owners[name]["commit"], False))
            modified = dirty or head != owners[name]["commit"]
            if modified and args.command != "status":
                raise ValueError(f"{group}/{name}: local changes; refusing to remove checkout")
            print(f"{group}/{name}: remove{' (local changes)' if modified else ''}")
        for name in sorted(linked.keys() - repos.keys()):
            print(f"{group}/{name}: unlink (clone kept)")
        if args.command == "status" or args.dry_run:
            continue

        # The process lock means any staging directory still here was orphaned by a crash.
        for orphan in sorted(target.parent.glob(".plugins-*")):
            shutil.rmtree(orphan, ignore_errors=True)
            print(f"delete {orphan}")

        prepared: dict[str, tuple[Path, str]] = {}
        new_pins = {}
        try:
            for name, repo in repos.items():
                updating = args.command == "update" and (not args.name or args.name == name)
                if name in heads:
                    if updating:
                        staging, commit = checkout(target.parent, repo, None)
                        shutil.rmtree(staging)
                        print(f"pin {group}/{name} {commit}")
                    else:
                        commit = pins[name]["commit"]
                    new_pins[name] = {**repo, "commit": commit}
                    continue
                commit = None if updating else pins[name]["commit"]
                if (updating or name not in observations or observations[name][0] != commit
                        or owners[name]["url"] != repo["url"]):
                    staging, commit = checkout(target.parent, repo, commit)
                    if (name in observations and observations[name][0] == commit
                            and owners[name]["url"] == repo["url"]):
                        shutil.rmtree(staging)
                        new_pins[name] = {**repo, "commit": commit}
                        continue
                    prepared[name] = staging, commit
                    if editor:
                        helptags(staging, editor)
                new_pins[name] = {**repo, "commit": commit}
            target.mkdir(parents=True, exist_ok=True)
            state[group] = {"target": str(target), "repos": owners}
            for name in sorted(owners.keys() - repos.keys()):
                path = target / name
                if path.exists():
                    discard(path)
                del owners[name]
                write_json(state_path, state)
            stale = sorted(linked.keys() - repos.keys())
            for name in stale:
                path = target / name
                if path.is_symlink():
                    path.unlink()
                del linked[name]
            if stale:
                if not linked:
                    del records[group]
                write_json(state_dir / "links.json", records)
            for name, (staging, commit) in prepared.items():
                path = target / name
                if path.exists():
                    discard(path)
                # Record ownership before activation, so an interrupted run can recover.
                owners[name] = {"url": repos[name]["url"], "commit": commit}
                write_json(state_path, state)
                staging.rename(path)
                print(f"install {group}/{name} {commit}")
            if not repos:
                state.pop(group, None)
                lock.pop(group, None)
            else:
                lock[group] = new_pins
            write_json(state_path, state)
            write_json(args.lockfile, lock)
        finally:
            for staging, _ in prepared.values():
                if staging.exists():
                    shutil.rmtree(staging)

        # Clones move last: a fetch failing in one leaves the installs and lock complete.
        for name, (head, _) in heads.items():
            commit = new_pins[name]["commit"]
            if head == commit:
                continue
            reason = follow(Path(linked[name]), repos[name], commit)
            if reason:
                print(f"{group}/{name}: linked clone left at {head[:12]}: {reason}")
            else:
                print(f"move {group}/{name} {commit}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--manifest", type=Path, default=ROOT / "plugins.json")
    parser.add_argument("--lockfile", type=Path, default=ROOT / "plugins.lock")
    parser.add_argument("--state-dir", type=Path, default=Path(
        os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state"
    ) / "dotfiles/plugins")
    parser.add_argument("command", choices=("sync", "update", "status", "link", "unlink"))
    parser.add_argument("group", nargs="?", help="default: every group, for sync and status")
    parser.add_argument("name", nargs="?")
    parser.add_argument("path", nargs="?")
    parser.add_argument("--all", action="store_true", help="every group; update requires it")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        with process_lock(args.state_dir / "operation.lock"):
            if args.command in ("link", "unlink"):
                if not args.group or not args.name or args.all or args.dry_run:
                    raise ValueError(f"{args.command} takes a group and a repository")
                (link if args.command == "link" else unlink)(args, args.state_dir)
            else:
                if args.path:
                    raise ValueError(f"{args.command} takes no path")
                reconcile(args, args.state_dir)
        return 0
    except (ValueError, OSError, TypeError, KeyError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
