# SPDX-FileCopyrightText: 2026 ACGGIT
# SPDX-FileCopyrightText: 2026 sunkanwei
# SPDX-License-Identifier: GPL-3.0-only
"""Unit tests for the Nexus Tripo open-source distribution gate."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from check_release import controlled_files, file_errors, private_path, release_errors


class DistributionBoundaryTests(unittest.TestCase):
    def test_allowlist_and_private_paths(self) -> None:
        blocked = [
            "NOTES.md",
            "NOTICE",
            "private_dir/report.json",
            "scratch.txt",
            ".hidden.py",
            ".env",
            ".env.production",
            ".DS_Store",
            ".ruff_cache/0.15.4/cache",
            "docs/private.pem",
            "dist/nexus_tripo-0.1.12.zip",
            "../outside.py",
            "docs\\nested.md",
        ]
        for name in blocked:
            with self.subTest(blocked=name):
                self.assertTrue(private_path(name))

        allowed = [
            ".gitattributes",
            ".gitignore",
            ".github/workflows/check.yml",
            "README.md",
            "NOTICE.md",
            "CONTRIBUTING.md",
            "SECURITY.md",
            "LICENSE",
            "blender_manifest.toml",
            "scene_io.py",
            "docs/English.md",
            "docs/\u5f00\u53d1.md",
            "nexus_web/cef/secret_keys.py",
            "web/app.js",
            "tools/check_release.py",
            "tests/check_drop.cjs",
        ]
        for name in allowed:
            with self.subTest(allowed=name):
                self.assertFalse(private_path(name))

    def test_symlinks_and_escaping_targets_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "real.py").write_text("value = 1\n", encoding="utf-8")
            try:
                (root / "link.py").symlink_to(root / "real.py")
            except OSError as exc:
                if os.name == "nt":
                    self.skipTest(f"Symlink creation unavailable on Windows: {exc}")
                raise
            self.assertEqual(file_errors(root, ["real.py"]), [])
            self.assertTrue(file_errors(root, ["link.py"]))

    def test_secret_patterns_are_blocked_without_echoing_secret(self) -> None:
        samples = [
            "gh" + "p_" + "a" * 36,
            "tsk" + "_" + "x" * 28,
            "LT" + "AI" + "5tAbCdEfGh123456",
            "-----" + "BEGIN RSA PRIVATE KEY-----\nbody\n",
        ]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "docs").mkdir()
            for idx, value in enumerate(samples):
                filename = f"docs/sample_{idx}.md"
                (root / filename).write_text(value, encoding="utf-8")
                errors = file_errors(root, [filename])
                with self.subTest(sample=idx):
                    self.assertTrue(errors)
                    self.assertNotIn(value.strip(), "\n".join(errors))

    def test_personal_user_paths_are_rejected(self) -> None:
        samples = [
            "/Us" + "ers/alice/project",
            "/ho" + "me/alice/project",
            "C:\\Us" + "ers\\alice\\project",
            "C:/Us" + "ers/alice/project",
        ]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "docs").mkdir()
            for idx, value in enumerate(samples):
                filename = f"docs/path_{idx}.md"
                (root / filename).write_text(value + "\n", encoding="utf-8")
                with self.subTest(sample=idx):
                    self.assertTrue(file_errors(root, [filename]))

    @unittest.skipIf(os.name == "nt", "POSIX mode bits do not apply on Windows")
    def test_non_world_readable_files_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sample = root / "sample.py"
            sample.write_text("x = 1\n", encoding="utf-8")
            sample.chmod(0o600)
            errors = file_errors(root, ["sample.py"])
            self.assertTrue(any("world-readable" in err for err in errors), errors)
            sample.chmod(0o644)
            self.assertEqual(file_errors(root, ["sample.py"]), [])

    def test_manifest_website_is_enforced(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / "blender_manifest.toml"
            manifest.write_text(
                'id = "nexus_tripo"\n'
                'website = "https://github.com/example/other"\n'
                'license = ["SPDX:GPL-3.0-only"]\n'
                "[build]\npaths = []\n",
                encoding="utf-8",
            )
            errors = release_errors(root, ["blender_manifest.toml"])
            self.assertTrue(any("Unexpected website" in err for err in errors), errors)

    def test_controlled_files_skips_pycache_in_non_git_copy(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "app.py").write_text("x = 1\n", encoding="utf-8")
            cache = root / "tools" / "__pycache__"
            cache.mkdir(parents=True)
            (cache / "check_release.cpython-311.pyc").write_bytes(b"\0pyc")
            self.assertEqual(controlled_files(root), ["app.py"])


if __name__ == "__main__":
    unittest.main()
