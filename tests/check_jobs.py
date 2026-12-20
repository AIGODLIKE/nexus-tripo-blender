# SPDX-FileCopyrightText: 2026 ACGGIT
# SPDX-FileCopyrightText: 2026 sunkanwei
# SPDX-License-Identifier: GPL-3.0-only
"""Offline public-contract and billing-boundary checks, run with factory-startup Blender."""

from contextlib import contextmanager
from pathlib import Path
from io import BytesIO
from datetime import date
import importlib.util
import json
import os
import shutil
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from uuid import uuid4
from unittest.mock import patch

import bpy


def _load_addon():
    root = Path(__file__).resolve().parents[1]
    name = "nexus_tripo"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(
        name, root / "__init__.py", submodule_search_locations=[str(root)]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# Load the add-on directly from its directory regardless of the checkout folder name.
addon = _load_addon()
from nexus_tripo.jobs import Jobs, TASK_TYPES  # noqa: E402
from nexus_tripo.library import Library  # noqa: E402
from nexus_tripo.operations import OPS, parameters, estimate, P, VIEWS  # noqa: E402
from nexus_tripo import operations  # noqa: E402
from nexus_tripo.scene_io import snapshot  # noqa: E402
from nexus_tripo.service import Connection, ServiceError, Tripo  # noqa: E402


def done(jobs, uid):
    deadline = monotonic() + 10
    while monotonic() < deadline:
        with jobs.lock:
            if uid not in jobs.active:
                return jobs.library.get(uid)
        sleep(0.01)
    raise AssertionError("Local worker did not finish")


def check_file_transport(tmp, image_path):
    client = Tripo(Connection("global", "offline-transport-fixture"))
    observed = []

    class Response(BytesIO):
        def __init__(self, value, length=None):
            super().__init__(value)
            self.headers = {
                "Content-Length": str(len(value) if length is None else length)
            }

    class Tickets:
        def open(self, request, timeout):
            observed.append(request.get_method())
            if request.get_method() == "POST":
                assert request.full_url == "https://openapi.tripo3d.ai/v3/files/presign"
                assert json.loads(request.data) == {"format": "png"}
                assert (
                    request.get_header("Authorization")
                    == "Bearer offline-transport-fixture"
                )
                return Response(
                    json.dumps(
                        {
                            "code": 0,
                            "data": {
                                "presigned_url": "https://fixture.invalid/upload",
                                "file_token": "file_test",
                            },
                        }
                    ).encode()
                )
            assert request.full_url == "https://fixture.invalid/upload"
            assert request.get_header("Authorization") is None
            assert request.data.read() == image_path.read_bytes()
            return Response(b"")

    class IncompleteDownload:
        def open(self, url, timeout):
            assert url == "https://fixture.invalid/output"
            return Response(b"short", length=20)

    client.api = Tickets()
    assert client.upload(image_path) == "file_test" and observed == ["POST", "PUT"]
    client.files = IncompleteDownload()
    target = tmp / "existing.png"
    target.write_bytes(b"existing image")
    try:
        client.download("https://fixture.invalid/output", target)
    except ServiceError:
        pass
    else:
        raise AssertionError("Incomplete download replaced a local file")
    assert target.read_bytes() == b"existing image" and not list(tmp.glob(".partial-*"))

    class NonDictResponse:
        def open(self, request, timeout):
            return Response(b"[]")

    client.api = NonDictResponse()
    try:
        client.request("/account/balance")
    except ServiceError:
        pass
    else:
        raise AssertionError("Non-dict HTTP 200 JSON must raise ServiceError")


class Fixture:
    def __init__(self, model, picture):
        self.model = model
        self.picture = picture
        self.pending = {}
        self.posts = []
        self.riggable = True
        self.rejected = None
        self.interrupt = None

    def upload(self, path):
        assert path.is_file()
        if self.interrupt == "expired-upload":
            raise ServiceError("上传签名已过期", status=403)
        return "file_" + path.stem

    def download(self, url, path):
        if self.interrupt == "download":
            self.interrupt = None
            raise TimeoutError()
        assert url in {
            "https://fixture.invalid/model.glb",
            "https://fixture.invalid/pic.png",
        }
        shutil.copyfile(self.model if url.endswith("glb") else self.picture, path)
        if self.interrupt == "corrupt-image" and url.endswith("png"):
            with path.open("r+b") as stream:
                stream.seek(32)
                stream.write(bytes(path.stat().st_size - 32))

    def request(self, path, body=None):
        if body is not None:
            uid = str(uuid4())
            code = next(k for k, op in OPS.items() if op["path"] == path)
            if code == "smartmodel" and body["seg_type"] == "image":
                code = "smartimage"
            self.posts.append((uid, code, body))
            self.pending[uid] = code
            if code == self.rejected:
                raise ServiceError("Request rejected", status=400)
            if self.interrupt == "post":
                self.interrupt = None
                raise TimeoutError()
            return {"task_id": uid}
        assert path.startswith("/tasks/")
        uid = path.removeprefix("/tasks/")
        code = self.pending[uid]
        if self.interrupt in {"poll", "poll-outage"}:
            if self.interrupt == "poll":
                self.interrupt = None
            raise TimeoutError()
        picture = "https://fixture.invalid/pic.png"
        if code in {"draw", "edit"}:
            output = {"generated_image_url": picture}
        elif code in {"views", "editviews"}:
            views = ("front",) if code == "editviews" else VIEWS
            output = {
                "generate_multiview_image": {v + "_view_url": picture for v in views}
            }
        elif code == "check":
            output = {"riggable": self.riggable, "rig_type": "biped"}
        elif code.startswith("smart"):
            output = {
                "seg_model_url": "https://fixture.invalid/model.glb",
                "seg_task_id": str(uuid4()),
                "mask_url": picture,
            }
        else:
            output = {
                "model_url": "https://fixture.invalid/model.glb",
                "normalize_scale": 2.0,
                "normalize_translation": [1.0, 2.0, 3.0],
            }
        return {
            "task_id": uid,
            "type": TASK_TYPES[code],
            "status": "success",
            "output": output,
            "credits_consumed": 0,
        }


with TemporaryDirectory() as tmp:
    library = Library(Path(tmp))
    model = snapshot(bpy.context, library)
    image = library.add(library.path(model, "preview"), "image")
    check_file_transport(Path(tmp), library.path(image))
    cloud = Fixture(library.path(model), library.path(image))
    key = Connection("global", "local-fixture-only")
    jobs = Jobs(library, lambda _: cloud)
    assets = {}
    for code in OPS:
        mode = OPS[code]["source"]
        if mode == "image":
            sources = {"main": image["id"]}
        elif mode == "model":
            sources = {"main": model["id"]}
        elif mode == "views":
            sources = {"front": image["id"], "left": image["id"]}
        elif mode in {"segment_task", "rig_task", "views_task"}:
            parent = {
                "segment_task": "smartmodel",
                "rig_task": "rig",
                "views_task": "views",
            }[mode]
            sources = {"main": assets[parent]["id"]}
        else:
            sources = {}
        if code == "texture":
            sources["guide"] = image["id"]
        options = {"prompt": "测试", "description": "陶瓷"}
        request = str(uuid4())
        created = []
        uid = jobs.submit(
            key, code, options, sources, request, on_created=created.append
        )
        record = done(jobs, uid)
        assert record["status"] == "ready", (code, record)
        post_count = len(cloud.posts)
        assert (
            jobs.submit(key, code, options, sources, request, on_created=created.append)
            == uid
            and len(cloud.posts) == post_count
            and created == [uid]
        )
        args = cloud.posts[-1][2]
        assert record["actual"] == 0 and record["estimate"] is not None
        if mode in {"image", "model"}:
            assert args["input"].startswith("file_")
        if code == "texture":
            assert args["texture_prompt"] == {
                "text": "陶瓷",
                "style_image": {"file_token": "file_source"},
            }
            assert record["transform"] == [2.0, [1.0, 2.0, 3.0]]
        if code == "complete":
            assert args["input"] == assets["smartmodel"]["segment_task"]
        if code == "views3d":
            assert args["inputs"] == [{"front": "file_source"}, {"left": "file_source"}]
        if code in {"views", "editviews"}:
            assert set(record["files"]) == set(VIEWS)
        if record["kind"] == "model":
            assert record["triangles"] == 12 and library.path(record).exists()
        assets[code] = record

    original = assets["image3d"]
    try:
        jobs.submit(key, "image3d", {}, {"main": assets["draw"]["id"]}, original["id"])
    except ValueError as error:
        assert "操作编号" in str(error)
    else:
        raise AssertionError(
            "Reusing a request with different input returned an unrelated job"
        )
    incomplete = library.create(
        "Incomplete split",
        "model",
        operation="smartimage",
        account=original["account"],
        task=str(uuid4()),
    )
    before = len(cloud.posts)
    try:
        jobs.submit(key, "complete", {}, {"main": incomplete["id"]}, str(uuid4()))
    except ValueError as error:
        assert "子任务" in str(error)
    else:
        raise AssertionError("A smart split without its child task reached completion")
    assert len(cloud.posts) == before
    rig_options = {
        rig: library.visible({**assets["rig"], "args": {"rig_type": rig}})["animations"]
        for rig in operations.RIGS["options"]
    }
    assert not rig_options["avian"] and not rig_options["others"]
    assert rig_options["quadruped"] == ["preset:quadruped:walk"]
    available = [preset for presets in rig_options.values() for preset in presets]
    assert sorted(available) == sorted(operations.ANIMATION["options"])

    cloud.interrupt = "corrupt-image"
    uid = jobs.submit(key, "draw", {"prompt": "松树"}, {}, str(uuid4()))
    damaged = done(jobs, uid)
    assert damaged["status"] == "paused" and damaged["task"] and not damaged["files"]
    assert not any(p.name != ".job-lock" for p in library.directory(uid).iterdir())
    before = len(cloud.posts)
    cloud.interrupt = None
    jobs.schedule(damaged, key)
    repaired = done(jobs, uid)
    assert repaired["shape"][0] > 0 and repaired["status"] == "ready"
    assert len(cloud.posts) == before

    replace_path = Path.replace

    def fail_second_view(path, target):
        if (
            path.parent.name == ".receiving"
            and path.stem == "left"
            and target.parent == path.parent.parent
        ):
            raise OSError("disk full")
        return replace_path(path, target)

    with patch.object(Path, "replace", fail_second_view):
        uid = jobs.submit(key, "views", {}, {"main": image["id"]}, str(uuid4()))
        interrupted = done(jobs, uid)
    assert interrupted["status"] == "paused" and not interrupted["files"]
    assert not any(p.name != ".job-lock" for p in library.directory(uid).iterdir())
    before = len(cloud.posts)
    jobs.schedule(interrupted, key)
    assert done(jobs, uid)["status"] == "ready" and len(cloud.posts) == before

    edited_views = jobs.body(
        cloud,
        {
            "operation": "views3d",
            "args": parameters("views3d", {}),
            "inputs": {"main": assets["editviews"]["id"]},
        },
    )
    assert edited_views["inputs"] == [{view: "file_" + view} for view in VIEWS]

    assert estimate("image3d", parameters("image3d", {})) == 30
    assert estimate("texture", parameters("texture", {})) == 10
    assert estimate("retopo", parameters("retopo", {"model": "v1.0"})) == 10
    assert "smart_uv" not in parameters("retopo", {"model": "v2.0", "smart_uv": True})
    assert (
        estimate(
            "draw",
            parameters(
                "draw",
                {"prompt": "灯", "model": "chat_image_2.5_flare", "quality": "high"},
            ),
        )
        == 25
    )
    assert estimate("image3d", parameters("image3d", {"model": P})) == 110
    for series, cost in ((P, 100), (OPS["image3d"]["fields"][0]["default"], 25)):
        args = parameters("image3d", {"model": series, "quad": True, "texture": False})
        assert estimate("image3d", args) == cost and not args["pbr"]
    image_options = {
        "prompt": "灯",
        "model": "banana_pro",
        "ratio": "16:9",
        "four_k": True,
    }
    for operation in ("draw", "edit"):
        args = parameters(operation, image_options)
        assert (args["size"], args["aspect_ratio"], estimate(operation, args)) == (
            "4K",
            "16:9",
            20,
        )
    for operation in ("draw", "edit"):
        settings = {"model": "banana", "ratio": "9:16"}
        args = parameters(operation, settings, for_quote=True)
        assert args["size"] == "768x1344" and estimate(operation, args) == 5
        try:
            parameters(operation, settings)
        except ValueError as error:
            assert "描述" in str(error)
        else:
            raise AssertionError(
                "Quoting an empty draft must not enable paid submission"
            )
    for ratio, proportions in (
        ("16:9", (16, 9)), ("9:16", (9, 16)),
        ("4:3", (4, 3)), ("3:4", (3, 4)),
    ):
        args = parameters("draw", {"prompt": "灯", "model": "seedream_v4", "ratio": ratio})
        width, height = map(int, args["size"].split("x"))
        assert width * height >= 4_194_304
        assert width * proportions[1] == height * proportions[0]
    assert "prompt" not in parameters("edit", {"template": "t_pose"})
    with patch.object(operations, "date") as clock:
        for day, available in ((date(2026, 11, 30), True), (date(2026, 12, 1), False)):
            clock.today.return_value = day
            for op, old in (
                ("image3d", operations.H25),
                ("segment", operations.GEOMETRIC_SPLIT),
            ):
                spec = operations.active_spec(op)
                assert (old in spec["fields"][0]["options"]) == available
                if available:
                    assert parameters(op, {"model": old})["model"] == old
                else:
                    assert parameters(op, {})["model"] != old
                    try:
                        parameters(op, {"model": old})
                    except ValueError as error:
                        assert "停止服务" in str(error)
                    else:
                        raise AssertionError("An expired setting reached submission")
    assert (
        parameters("image3d", {"delight": True})["texture_version"] == "v3.5-20260815"
    )
    assert (
        parameters("image3d", {"texture": False, "generate_parts": True})["pbr"]
        is False
    )

    inputs = {"main": image["id"]}
    for phase in ("post", "poll", "poll-outage", "download"):
        before = len(cloud.posts)
        cloud.interrupt = phase
        uid = jobs.submit(key, "image3d", {}, inputs, str(uuid4()))
        item = done(jobs, uid)
        if phase == "poll":
            assert item["status"] == "ready" and len(cloud.posts) == before + 1
            continue
        assert item["status"] == ("unknown" if phase == "post" else "paused")
        cloud.interrupt = None
        jobs.close()
        jobs = Jobs(Library(library.root), lambda _: cloud)
        if phase == "post":
            try:
                jobs.schedule(item, key)
            except ValueError:
                pass
            else:
                raise AssertionError("Unknown submission was retried")
            jobs.schedule(item, key, recover_id=assets["draw"]["task"])
            assert done(jobs, uid)["status"] == "unknown"
            jobs.schedule(item, key, recover_id=cloud.posts[-1][0])
        else:
            jobs.schedule(item, key)
        assert done(jobs, uid)["status"] == "ready" and len(cloud.posts) == before + 1

    before = len(cloud.posts)
    cloud.interrupt = "expired-upload"
    uid = jobs.submit(key, "image3d", {}, inputs, str(uuid4()))
    interrupted = done(jobs, uid)
    assert interrupted["status"] == "upload_paused" and len(cloud.posts) == before
    cloud.interrupt = None
    jobs.schedule(interrupted, key)
    assert done(jobs, uid)["status"] == "ready" and len(cloud.posts) == before + 1

    before = len(cloud.posts)
    cloud.interrupt = "post"
    uid = jobs.submit(key, "rig", {}, {"main": model["id"]}, str(uuid4()))
    lost_check = done(jobs, uid)
    assert (
        lost_check["status"] == "unknown" and lost_check["sending_stage"] == "precheck"
    )
    jobs.schedule(lost_check, key, recover_id=assets["rig"]["task"])
    assert done(jobs, uid)["status"] == "unknown"
    jobs.schedule(lost_check, key, recover_id=cloud.posts[-1][0])
    assert done(jobs, uid)["status"] == "ready"
    assert [c for _, c, _ in cloud.posts[before:]] == ["check", "rig"]

    # A 0.1.9 crash could leave the precheck receipt missing in "preparing".
    cloud.interrupt = "post"
    uid = jobs.submit(key, "rig", {}, {"main": model["id"]}, str(uuid4()))
    done(jobs, uid)
    original_check = cloud.posts[-1][0]
    legacy = library.update(uid, status="preparing", sending_stage=None, prepared=None)
    before = len(cloud.posts)
    try:
        jobs.schedule(legacy, key)
    except ValueError:
        pass
    else:
        raise AssertionError("An unconfirmed legacy precheck must not be replayed")
    jobs.schedule(legacy, key, recover_id=original_check)
    assert done(jobs, uid)["status"] == "ready"
    assert [code for _, code, _ in cloud.posts[before:]] == ["rig"]

    for riggable, rejected, expected in (
        (False, None, ["check"]),
        (True, "rig", ["check", "rig"]),
    ):
        before = len(cloud.posts)
        cloud.riggable, cloud.rejected = riggable, rejected
        uid = jobs.submit(key, "rig", {}, {"main": model["id"]}, str(uuid4()))
        assert done(jobs, uid)["status"] == "failed"
        assert [c for _, c, _ in cloud.posts[before:]] == expected
    addon._library, addon._jobs = library, jobs
    assert "assets" not in addon.command({"cmd": "init"}, None)
    first = addon.command({"cmd": "state"}, None)
    rows = list(first["assets"])
    version = first["assetVersion"]
    assert 0 < len(rows) < first["assetCount"]
    while len(rows) < first["assetCount"]:
        page = addon.command(
            {"cmd": "assets", "offset": len(rows), "version": version}, None
        )
        assert page
        rows.extend(page)
    assert [r["id"] for r in rows] == [r["id"] for r in library.list()]
    assert addon.state(version)["assets"] is None
    library.update(rows[0]["id"], name="修改后的名称")
    assert addon.state(version)["assetVersion"] != version
    stale = addon.command({"cmd": "assets", "offset": 0, "version": version}, None)
    assert stale is None

    # Worker exception writeback must execute while .job-lock is still held.
    lock_depth = [0]
    observed_depths = []
    orig_lock = jobs.library.job_lock
    orig_update = jobs.library.update

    @contextmanager
    def tracked_lock(uid, *, blocking=False):
        with orig_lock(uid, blocking=blocking) as acquired:
            if acquired:
                lock_depth[0] += 1
            try:
                yield acquired
            finally:
                if acquired:
                    lock_depth[0] -= 1

    def tracked_update(uid, **changes):
        if changes.get("status") == "unknown":
            observed_depths.append(lock_depth[0])
        return orig_update(uid, **changes)

    with (
        patch.object(jobs.library, "job_lock", tracked_lock),
        patch.object(jobs.library, "update", tracked_update),
    ):
        cloud.interrupt = "post"
        locked_uid = jobs.submit(key, "image3d", {}, {"main": image["id"]}, str(uuid4()))
        assert done(jobs, locked_uid)["status"] == "unknown"
    assert observed_depths and all(d >= 1 for d in observed_depths), observed_depths

    # Recovering a task whose remote input has {"file": {"object": None}} must not crash.
    cloud.interrupt = None
    null_obj_task = cloud.posts[-1][0]
    orig_request = cloud.request

    def null_object_request(path, body=None):
        result = orig_request(path, body)
        if body is None and path == "/tasks/" + null_obj_task:
            result = {**result, "input": {"file": {"object": None}}}
        return result

    with patch.object(cloud, "request", null_object_request):
        jobs.schedule(library.get(locked_uid), key, recover_id=null_obj_task)
        assert done(jobs, locked_uid)["status"] == "ready"

    # Empty TRIPO_API_REGION falls back to "global".
    with (
        patch.object(addon, "saved_key", return_value=(None, "")),
        patch.dict(os.environ, {"TRIPO_API_KEY": "env-test-key", "TRIPO_API_REGION": ""}),
    ):
        conn = addon.key_value()
        assert conn == Connection("global", "env-test-key"), conn

    jobs.close()
    print(
        "TRIPO_OFFLINE_OK",
        len(assets),
        "operations; repeat delivery, network recovery, task association and rig billing verified",
    )
