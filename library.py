# SPDX-FileCopyrightText: 2026 ACGGIT
# SPDX-FileCopyrightText: 2026 sunkanwei
# SPDX-License-Identifier: GPL-3.0-only
"""Persistent local assets and their immutable source versions."""

from __future__ import annotations

from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import shutil
import sqlite3
import time
from uuid import UUID, uuid4

from .model_file import thumbnail
from .operations import animation_presets


class Library:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.db = self.root / "library.sqlite3"
        with closing(self.connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS assets(id TEXT PRIMARY KEY, created REAL NOT NULL, doc TEXT NOT NULL)"
            )

    def connect(self):
        return sqlite3.connect(self.db, timeout=8)

    def directory(self, identity):
        return self.root / str(UUID(identity))

    def create(self, name, kind, *, identity=None, **data):
        uid = str(UUID(identity)) if identity else str(uuid4())
        now = time.time()
        record = dict(
            id=uid,
            created=now,
            name=name,
            kind=kind,
            status="ready",
            files={},
            parent=None,
            favorite=False,
            archived=False,
        )
        record.update(data)
        with closing(self.connect()) as db, db:
            db.execute(
                "INSERT INTO assets VALUES(?,?,?)",
                (uid, now, json.dumps(record, ensure_ascii=False)),
            )
        return record

    @contextmanager
    def job_lock(self, uid, *, blocking=False):
        directory = self.directory(uid)
        directory.mkdir(exist_ok=True)
        with (directory / ".job-lock").open("a+b") as stream:
            if os.name == "nt":
                import msvcrt

                if stream.tell() == 0:
                    stream.write(bytes(1))
                    stream.flush()
                stream.seek(0)
                try:
                    msvcrt.locking(
                        stream.fileno(),
                        msvcrt.LK_LOCK if blocking else msvcrt.LK_NBLCK,
                        1,
                    )
                except OSError:
                    yield False
                    return
            else:
                import fcntl

                try:
                    fcntl.flock(
                        stream, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB)
                    )
                except BlockingIOError:
                    yield False
                    return
            yield True

    def find(self, uid):
        with closing(self.connect()) as db:
            row = db.execute("SELECT doc FROM assets WHERE id=?", (uid,)).fetchone()
        return json.loads(row[0]) if row else None

    def get(self, uid):
        item = self.find(uid)
        if item is None:
            raise ValueError("资产不存在。")
        return item

    def update(self, uid, **changes):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            claimed = changes.get("task") or changes.get("precheck")
            if (
                claimed
                and db.execute(
                    "SELECT 1 FROM assets WHERE id != ? AND "
                    "(json_extract(doc, '$.task') = ? OR json_extract(doc, '$.precheck') = ?) LIMIT 1",
                    (uid, claimed, claimed),
                ).fetchone()
            ):
                raise ValueError("该云端编号已关联其他资产。")
            row = db.execute("SELECT doc FROM assets WHERE id=?", (uid,)).fetchone()
            if not row:
                raise ValueError("资产不存在。")
            item = json.loads(row[0])
            item.update(changes)
            db.execute(
                "UPDATE assets SET doc=? WHERE id=?",
                (json.dumps(item, ensure_ascii=False), uid),
            )
        return item

    def list(self):
        with closing(self.connect()) as db:
            return [
                json.loads(row[0])
                for row in db.execute("SELECT doc FROM assets ORDER BY created DESC")
            ]

    def path(self, item, slot="main"):
        filename = item["files"].get(slot)
        if not filename or Path(filename).name != filename:
            raise ValueError("该版本缺少所需文件。")
        path = self.directory(item["id"]) / filename
        if not path.is_file():
            raise ValueError("本机文件已被移动或删除。")
        return path

    def add(self, path, kind, *, name=None, image_format=None, **metadata):
        path = Path(path)
        suffix = path.suffix.lower()
        if image_format is not None:
            suffix = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}.get(image_format)
            if not suffix:
                raise ValueError("请选择 PNG、JPEG 或 WebP 图片。")
        uid = str(uuid4())
        directory = self.directory(uid)
        directory.mkdir()
        try:
            target = directory / ("source" + suffix)
            shutil.copyfile(path, target)
            files = {"main": target.name}
            if target.suffix == ".glb" and thumbnail(target, directory / "preview.png"):
                files["preview"] = "preview.png"
            return self.create(
                name or path.stem, kind, identity=uid, files=files, **metadata
            )
        except Exception:
            shutil.rmtree(directory)
            raise

    @staticmethod
    def visible(item):
        keys = (
            "id",
            "created",
            "name",
            "kind",
            "status",
            "parent",
            "favorite",
            "archived",
            "operation",
            "progress",
            "message",
            "placement_note",
            "actual",
            "estimate",
            "rig_type",
            "riggable",
            "alignment",
            "triangles",
            "precheck",
            "sending_stage",
            "source_label",
            "task",
            "shape",
        )
        public = {k: item[k] for k in keys if k in item}
        if item.get("operation") == "rig":
            public["animations"] = animation_presets(
                item.get("args", {}).get("rig_type")
            )
        if item.get("operation") in {"smartmodel", "smartimage"}:
            public["can_complete"] = bool(item.get("segment_task"))
        if "args" in item:
            public["args"] = {
                k: item["args"][k] for k in ("model", "face_limit") if k in item["args"]
            }
        public["slots"] = list(item["files"])
        if item["kind"] == "image" and "main" in item["files"]:
            ext = Path(item["files"]["main"]).suffix[1:].upper()
            public["image_format"] = "JPEG" if ext == "JPG" else ext
        if item["kind"] == "model" and "main" in item["files"]:
            public["model_format"] = Path(item["files"]["main"]).suffix[1:].upper()
        return public
