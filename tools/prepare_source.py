# SPDX-FileCopyrightText: 2026 ACGGIT
# SPDX-FileCopyrightText: 2026 sunkanwei
# SPDX-License-Identifier: GPL-3.0-only
"""Export a history-free, audited public source copy without remotes or private files."""

from __future__ import annotations

import argparse
import shutil
import subprocess
from pathlib import Path

from check_release import ROOT, controlled_files, release_errors


def _copy_normalized(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_symlink():
        target.unlink()
    elif target.is_dir():
        shutil.rmtree(target)
    shutil.copyfile(source, target)
    target.chmod(0o755 if (source.stat().st_mode & 0o111) else 0o644)


def _prune_stale(destination: Path, keep: set[str]) -> None:
    for top in list(destination.iterdir()):
        if top.name == ".git":
            continue
        if top.is_symlink() or top.is_file():
            if top.name not in keep:
                top.unlink()
            continue
        if top.is_dir():
            for path in sorted(top.rglob("*"), reverse=True):
                rel = path.relative_to(destination).as_posix()
                if path.is_symlink() or path.is_file():
                    if rel not in keep:
                        path.unlink()
                elif path.is_dir() and not any(path.iterdir()):
                    path.rmdir()
            if not any(top.iterdir()):
                top.rmdir()


def prepare(root: Path, destination: Path, *, sync: bool = False) -> None:
    root, destination = root.resolve(), destination.absolute()
    resolved_dest = destination.resolve(strict=False)
    if (
        resolved_dest == root
        or root.is_relative_to(resolved_dest)
        or resolved_dest.is_relative_to(root)
    ):
        raise ValueError("Source destination must be outside the source repository")
    names = controlled_files(root)
    errors = release_errors(root, names)
    if errors:
        raise ValueError("\n".join(errors))
    if sync:
        if destination.is_symlink() or not destination.is_dir():
            raise ValueError("Sync destination must be an existing directory")
        _prune_stale(destination, set(names))
        for name in names:
            _copy_normalized(root / name, destination / name)
        errors = release_errors(destination, names, exact_framework_files=True)
        if errors:
            raise ValueError("\n".join(errors))
        return

    if destination.exists() or destination.is_symlink():
        raise ValueError("Source destination must not already exist")
    destination.mkdir(parents=True)
    try:
        for name in names:
            _copy_normalized(root / name, destination / name)
        errors = release_errors(destination, names, exact_framework_files=True)
        if errors:
            raise ValueError("\n".join(errors))
    except BaseException:
        shutil.rmtree(destination)
        raise


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Prepare or sync an audited local source copy; never uploads or modifies the source repo."
    )
    parser.add_argument("destination", type=Path)
    parser.add_argument(
        "--sync",
        action="store_true",
        help="Mirror controlled files into an existing public repository directory while preserving .git and deleting stale files.",
    )
    args = parser.parse_args()
    if subprocess.check_output(["git", "-C", str(ROOT), "status", "--porcelain"]):
        raise SystemExit("Commit the reviewed source before preparing its public copy")
    prepare(ROOT, args.destination, sync=args.sync)
    if args.sync:
        print("Synced audited source files into the destination directory.")
    else:
        print("Prepared an audited, history-free local source copy.")


if __name__ == "__main__":
    main()
