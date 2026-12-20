# SPDX-FileCopyrightText: 2026 ACGGIT
# SPDX-FileCopyrightText: 2026 sunkanwei
# SPDX-License-Identifier: GPL-3.0-only
"""Audit controlled source files before packaging or public open-source release."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path, PurePosixPath


ROOT = Path(__file__).resolve().parents[1]
EXPECTED_WEBSITE = "https://github.com/AIGODLIKE/nexus-tripo-blender"

_ALLOWED_ROOT_DIRS = frozenset(
    {".github", "docs", "nexus_web", "tests", "tools", "web"}
)
_ALLOWED_ROOT_FILES = frozenset(
    {
        ".gitattributes",
        ".gitignore",
        "CONTRIBUTING.md",
        "LICENSE",
        "NOTICE.md",
        "README.md",
        "SECURITY.md",
        "blender_manifest.toml",
    }
)
_REQUIRED_FILES = (
    "LICENSE",
    "NOTICE.md",
    "README.md",
    "docs/English.md",
    "docs/\u5f00\u53d1.md",
    "CONTRIBUTING.md",
    "SECURITY.md",
    "nexus_web/LICENSE",
    "nexus_web/NOTICE.md",
    "nexus_web/THIRD_PARTY_LICENSES.md",
    "nexus_web/native/symbols/blender_pdb_resolver/THIRD_PARTY_LICENSES.md",
    "nexus_web/native/symbols/blender_pdb_resolver/blender_symbol_extractor.exe",
)

SECRET = re.compile(
    b"-----"
    b"BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"
    rb"|\b(?:gh[pousr]_[A-Za-z0-9]{30,}"
    rb"|github_pat_[A-Za-z0-9_]{30,}"
    rb"|glpat-[A-Za-z0-9_-]{18,}"
    rb"|sk-proj-[A-Za-z0-9_-]{24,}"
    rb"|sk-ant-[A-Za-z0-9_-]{24,}"
    rb"|tsk_[A-Za-z0-9_-]{20,}"
    rb"|LTAI[A-Za-z0-9]{12,})\b"
)
PERSONAL_TEXT = (
    ("macOS user path", re.compile(rb"/Users/[A-Za-z0-9._-]+")),
    ("Linux user path", re.compile(rb"/home/[A-Za-z0-9._-]+")),
    ("Windows user path", re.compile(rb"[A-Za-z]:[/\\]Users[/\\][A-Za-z0-9._-]+")),
)


def controlled_files(root: Path) -> list[str]:
    if (root / ".git").exists():
        raw = subprocess.check_output(["git", "-C", str(root), "ls-files", "-z"]).decode(
            "utf-8"
        )
        return [name for name in raw.split("\0") if name]
    return sorted(
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if (path.is_file() or path.is_symlink())
        and "__pycache__" not in path.relative_to(root).parts
    )


def private_path(name: str) -> bool:
    if not name or "\\" in name:
        return True
    path = PurePosixPath(name)
    if (
        not path.parts
        or path.is_absolute()
        or ".." in path.parts
        or path.as_posix() != name
    ):
        return True
    if any(
        part in {".git", "node_modules", "__pycache__", ".venv", ".ruff_cache"}
        for part in path.parts
    ):
        return True
    if path.name in {".DS_Store", ".env"}:
        return True
    if path.name.startswith(".env.") and path.name != ".env.example":
        return True
    if path.suffix.lower() in {".key", ".pem", ".pyc", ".pyo", ".log", ".zip"}:
        return True
    if len(path.parts) == 1:
        if name in _ALLOWED_ROOT_FILES:
            return False
        return not (path.suffix == ".py" and not name.startswith("."))
    return path.parts[0] not in _ALLOWED_ROOT_DIRS


def file_errors(root: Path, names: list[str]) -> list[str]:
    errors: list[str] = []
    resolved_root = root.resolve()
    for name in names:
        path = root / name
        if private_path(name):
            errors.append(f"Private or unsafe distribution path: {name}")
            continue
        if any(
            parent.is_symlink()
            for parent in (path, *path.parents)
            if parent.is_relative_to(root)
        ) or not path.resolve().is_relative_to(resolved_root):
            errors.append(f"Linked or external distribution path: {name}")
            continue
        if not path.is_file():
            errors.append(f"Missing distribution file: {name}")
            continue
        stat = path.stat()
        if stat.st_size > 100 * 1024 * 1024:
            errors.append(f"File exceeds ordinary GitHub file limit: {name}")
            continue
        if (stat.st_mode & 0o444) != 0o444:
            errors.append(
                f"Distribution file is not world-readable ({oct(stat.st_mode & 0o777)}): {name}"
            )
            continue
        data = path.read_bytes()
        if b"\0" not in data[:8192]:
            if SECRET.search(data):
                errors.append(
                    f"Possible private credential; inspect locally without publishing its value: {name}"
                )
            for label, pattern in PERSONAL_TEXT:
                if pattern.search(data):
                    errors.append(f"Disallowed {label} in distribution file: {name}")
    return errors


def _check_framework_identity(
    root: Path,
    manifest: dict[str, object],
    *,
    exact_files: bool | None = None,
) -> list[str]:
    errors: list[str] = []
    validator_path = root / "nexus_web/identity/build_validation.py"
    if not validator_path.is_file():
        return ["Missing embedded framework build validator: nexus_web/identity/build_validation.py"]
    spec = importlib.util.spec_from_file_location("_nexus_tripo_build_val", validator_path)
    if spec is None or spec.loader is None:
        return ["Cannot load embedded framework build validator"]
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    previous_dont_write = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
        fw_paths = module.framework_paths(manifest)
        require_exact = not (root / ".git").exists() if exact_files is None else exact_files
        module.check_delivery(root / "nexus_web", fw_paths, exact_files=require_exact)
    except Exception as exc:
        errors.append(f"Embedded nexus_web build-identity check failed: {exc}")
    finally:
        sys.dont_write_bytecode = previous_dont_write
        sys.modules.pop(spec.name, None)

    preload_path = root / "nexus_web/identity/preload_resources.json"
    if not preload_path.is_file():
        errors.append("Missing nexus_web/identity/preload_resources.json")
    else:
        preload = json.loads(preload_path.read_text(encoding="utf-8"))
        for entry in preload.get("resources", []):
            res_file = root / "nexus_web" / entry["path"]
            if not res_file.is_file():
                errors.append(f"Missing preload resource: nexus_web/{entry['path']}")
                continue
            raw = res_file.read_bytes()
            if len(raw) != entry["byte_length"] or hashlib.sha256(raw).hexdigest() != entry["sha256"]:
                errors.append(f"Preload resource digest mismatch: nexus_web/{entry['path']}")

    for platform_dir in ("nexus_web/bundles/macos/arm64", "nexus_web/bundles/windows/x64"):
        bridge_meta = root / platform_dir / "bridge.json"
        proof_meta = root / platform_dir / "bridge.build-proof.json"
        if not bridge_meta.is_file() or not proof_meta.is_file():
            errors.append(f"Missing native bridge metadata under {platform_dir}")
            continue
        bridge = json.loads(bridge_meta.read_text(encoding="utf-8"))
        proof = json.loads(proof_meta.read_text(encoding="utf-8"))
        binary = root / platform_dir / bridge["bridge_filename"]
        if not binary.is_file():
            errors.append(f"Missing native bridge binary: {platform_dir}/{bridge['bridge_filename']}")
            continue
        digest = hashlib.sha256(binary.read_bytes()).hexdigest()
        if digest != bridge.get("sha256"):
            errors.append(f"Bridge digest mismatch against bridge.json: {platform_dir}")
        expected_proof_sha = proof.get("sha256") or proof.get("artifacts", {}).get(bridge["bridge_filename"])
        if digest != expected_proof_sha:
            errors.append(f"Bridge digest mismatch against bridge.build-proof.json: {platform_dir}")

    return errors


def release_errors(
    root: Path,
    names: list[str] | None = None,
    *,
    exact_framework_files: bool | None = None,
) -> list[str]:
    names = controlled_files(root) if names is None else names
    name_set = set(names)
    errors = file_errors(root, names)

    manifest_path = root / "blender_manifest.toml"
    if not manifest_path.is_file():
        return [*errors, "Missing blender_manifest.toml"]
    manifest = tomllib.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("id") != "nexus_tripo":
        errors.append(f"Unexpected extension id in blender_manifest.toml: {manifest.get('id')!r}")
    if manifest.get("website") != EXPECTED_WEBSITE:
        errors.append(
            f"Unexpected website in blender_manifest.toml: {manifest.get('website')!r}"
        )
    if manifest.get("license") != ["SPDX:GPL-3.0-only"]:
        errors.append("Combined distribution must declare SPDX:GPL-3.0-only in blender_manifest.toml")

    runtime = manifest.get("build", {}).get("paths", [])
    if len(runtime) != len(set(runtime)):
        errors.append("Duplicate entries in blender_manifest.toml [build].paths")
    runtime_set = set(runtime)
    for item in runtime:
        if item not in name_set or not (root / item).is_file():
            errors.append(f"Runtime file is missing from controlled source: {item}")

    for name in names:
        parent = PurePosixPath(name).parent
        must_package = (
            name in {"LICENSE", "NOTICE.md"}
            or name.startswith(("web/", "nexus_web/"))
            or (parent == PurePosixPath(".") and name.endswith(".py"))
        )
        if must_package and name not in runtime_set:
            errors.append(f"Runtime manifest omits controlled runtime or legal file: {name}")

    for required in _REQUIRED_FILES:
        if required not in name_set or not (root / required).is_file():
            errors.append(f"Missing required release material: {required}")

    errors.extend(
        _check_framework_identity(root, manifest, exact_files=exact_framework_files)
    )
    return errors


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate Nexus Tripo open-source distribution boundaries.")
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    errors = release_errors(args.root.resolve())
    if errors:
        raise SystemExit("\n".join(errors))
    print(
        "Release material checks passed: controlled files, manifest, GPL-3.0-only, "
        "privacy/credential scan, and embedded Nexus UI Web build identity."
    )


if __name__ == "__main__":
    main()
