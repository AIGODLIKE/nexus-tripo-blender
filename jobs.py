# SPDX-FileCopyrightText: 2026 ACGGIT
# SPDX-FileCopyrightText: 2026 sunkanwei
# SPDX-License-Identifier: GPL-3.0-only
"""Asynchronous submit, receive and resume without reissuing generation requests."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import hashlib
from http.client import HTTPException
import math
import shutil
import sqlite3
from pathlib import Path
from threading import Event, Lock
from urllib.error import URLError
from urllib.parse import urlsplit
from uuid import UUID

from .model_file import decoded_image_size, edit_image_size, glb_info, thumbnail
from .operations import (
    OPS,
    TASK_SOURCES,
    VIEWS,
    animation_presets,
    estimate,
    parameters,
)
from .service import ServiceError, Tripo

TASK_TYPES = {
    "image3d": "image_to_model",
    "text3d": "text_to_model",
    "views3d": "multiview_to_model",
    "draw": "text_to_image",
    "edit": "image_to_image",
    "views": "image_to_multiview",
    "editviews": "edit_multiview",
    "segment": "mesh_segmentation",
    "smartmodel": "smartsegment_model",
    "smartimage": "smartsegment_image",
    "complete": "mesh_completion",
    "retopo": "highpoly_to_lowpoly",
    "uv": "mesh_uv",
    "texture": "texture_model",
    "check": "animate_prerigcheck",
    "rig": "animate_rig",
    "animate": "animate_retarget",
}


def account(key):
    return hashlib.sha256((key.region + "/" + key.secret).encode()).hexdigest()


def valid_transform(scale, translate):
    return (
        type(scale) in (float, int)
        and math.isfinite(scale)
        and scale > 0
        and isinstance(translate, list)
        and len(translate) == 3
        and all(type(n) in (float, int) and math.isfinite(n) for n in translate)
    )


def output_files(code, args, output):
    if code == "check":
        if type(output.get("riggable")) is not bool:
            raise ValueError("服务未返回绑定检查结果。")
        return "report", {}
    if code in {"views", "editviews"}:
        views = (
            output.get("generate_multiview_image")
            or output.get("edit_multiview_image")
            or {}
        )
        links = {
            v: (views[v + "_view_url"], ".png")
            for v in VIEWS
            if views.get(v + "_view_url")
        }
        required = (
            {entry["view"] for entry in args["prompts"]}
            if code == "editviews"
            else set(VIEWS)
        )
        if not required.issubset(links):
            raise ValueError("四个视角的文件尚未全部取得，请稍后继续接收。")
        return "views", links
    if code in {"draw", "edit"}:
        return "image", {"main": (output["generated_image_url"], ".png")}
    link = output.get("model_url") or output.get("seg_model_url")
    if not link:
        raise ValueError("服务已完成，但未返回模型文件。")
    links = {
        "main": (
            link,
            ".fbx"
            if args.get("quad") and code in {"image3d", "text3d", "views3d"}
            else ".glb",
        )
    }
    for key in ("rendered_image_url", "uv_render_url", "mask_url"):
        if output.get(key):
            links["preview"] = (
                output[key],
                ".webp" if key == "uv_render_url" else ".png",
            )
            break
    return "model", links


def save_file(client, directory, kind, slot, url, fallback):
    ext = Path(urlsplit(url).path).suffix.lower()
    if ext not in {".jpg", ".jpeg", ".webp", ".png", ".glb", ".fbx"}:
        ext = fallback
    target = directory / (slot + ext)
    client.download(url, target)
    with target.open("rb") as f:
        magic = f.read(16)
    if magic.startswith(b"glTF"):
        ext = ".glb"
    elif magic.startswith(b"Kaydara FBX"):
        ext = ".fbx"
    elif magic.startswith(b"\x89PNG"):
        ext = ".png"
    elif magic.startswith(b"\xff\xd8"):
        ext = ".jpg"
    elif magic[8:12] == b"WEBP":
        ext = ".webp"
    elif magic.startswith(b"; FBX"):
        ext = ".fbx"
    else:
        raise ValueError("结果的文件格式无法识别，请继续接收原任务。")
    if (ext in {".glb", ".fbx"}) != (kind == "model" and slot == "main"):
        raise ValueError("文件类型与任务结果不一致，请继续接收原任务。")
    final = directory / (slot + ext)
    if target != final:
        target.replace(final)
    shape = None if kind == "model" and slot == "main" else decoded_image_size(final)
    return final.name, shape


def source_ids(code, sources):
    mode = OPS[code]["source"]
    if mode == "none":
        return {}
    if not isinstance(sources, dict):
        raise ValueError("请选择输入素材。")
    allowed_slots = (
        ("main", *VIEWS)
        if mode == "views"
        else ("main", "guide")
        if code == "texture"
        else ("main",)
    )
    if mode == "views" and sources.get("main"):
        allowed_slots = ("main",)
    return {k: sources[k] for k in allowed_slots if sources.get(k)}


def select_inputs(library, code, sources, key):
    mode = OPS[code]["source"]
    if mode == "none":
        return {}
    items = {k: library.get(v) for k, v in source_ids(code, sources).items()}
    for item in items.values():
        if item["status"] != "ready":
            raise ValueError("请选择已保存的素材版本。")
    main = items.get("main")
    if mode in TASK_SOURCES or (mode == "views" and main):
        allowed = TASK_SOURCES.get(mode, {"views", "editviews"})
        if (
            not main
            or main.get("operation") not in allowed
            or main.get("account") != account(key)
            or not main.get("task")
        ):
            raise ValueError("请选择当前密钥生成的对应前置任务结果。")
        if (
            mode == "segment_task"
            and main["operation"] != "segment"
            and not main.get("segment_task")
        ):
            raise ValueError("智能拆分结果缺少分割子任务编号，无法进行部件补全。")
        return {"main": main["id"]}
    if mode == "views":
        if (
            len(items) < 2
            or "front" not in items
            or any(i["kind"] != "image" for i in items.values())
        ):
            raise ValueError("请选择正面和至少一个其他视角的图片。")
    elif not main or main["kind"] != mode:
        raise ValueError("请先选择对应的图片或模型。")
    else:
        if "guide" in items and items["guide"]["kind"] != "image":
            raise ValueError("纹理参考须选择图片。")
    for item in items.values():
        path = library.path(item)
        limit = 20 if item["kind"] == "image" else 150
        if not 0 < path.stat().st_size <= limit * 1024 * 1024:
            raise ValueError(f"此操作的输入文件须大于零且不超过 {limit} MB。")
        if code == "uv":
            triangles = item.get("triangles")
            if type(triangles) is not int or triangles <= 0:
                from .scene_io import model_triangles

                triangles = model_triangles(path)
                library.update(item["id"], triangles=triangles)
            if triangles > 80000:
                raise ValueError("智能 UV 最多支持八万个三角面，请先重拓扑。")
        if code == "smartmodel" and path.suffix.lower() != ".glb":
            raise ValueError("智能拆分需要 GLB，可先放入场景并使用当前场景模型。")
        if code == "edit" and path.suffix.lower() == ".webp":
            raise ValueError("图片编辑请使用 PNG 或 JPEG。")
        if code == "edit":
            width, height = edit_image_size(path)
            if (
                min(width, height) < 14
                or width * height > 36000000
                or max(width, height) > 3 * min(width, height)
            ):
                raise ValueError(
                    "图片编辑要求宽高至少 14 像素、总计最多 3600 万像素，长边不得超过短边的三倍。"
                )
    return {k: i["id"] for k, i in items.items()}


def legacy_rig_precheck(item):
    # Older versions sent the free precheck while still marked as preparing.
    return (
        item.get("operation") == "rig"
        and item["status"] == "preparing"
        and not item.get("sending_stage")
        and not item.get("precheck")
    )


class Jobs:
    def __init__(self, library, client=Tripo):
        self.library = library
        self.client = client
        self.pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="Tripo")
        self.stop = Event()
        self.lock = Lock()
        self.active = set()
        self.balance = {}
        self.balance_error = {}
        self.refreshing = set()

    def close(self):
        self.stop.set()
        self.pool.shutdown(wait=False, cancel_futures=True)

    def refresh(self, key):
        token = account(key)
        with self.lock:
            if token in self.refreshing:
                return
            self.refreshing.add(token)

        def run():
            try:
                self.balance[token] = self.client(key).request("/account/balance")[
                    "balance"
                ]
                self.balance_error.pop(token, None)
            except Exception as exc:
                self.balance.pop(token, None)
                self.balance_error[token] = self.error(exc)
            finally:
                with self.lock:
                    self.refreshing.discard(token)

        self.pool.submit(run)

    @staticmethod
    def error(exc):
        if isinstance(exc, (ServiceError, ValueError)):
            return str(exc)[:350]
        if isinstance(exc, KeyError):
            return "服务返回缺少必要字段，请检查任务详情。"
        return f"接收或连接失败（{type(exc).__name__}）。请检查网络和本机存储。"

    def previous(self, key, code, args, request_id, requested):
        uid = str(UUID(request_id))
        item = self.library.find(uid)
        if item and (
            item.get("account") != account(key)
            or item.get("operation") != code
            or item.get("args") != args
            or item.get("request_sources", item.get("inputs")) != requested
        ):
            raise ValueError("操作编号已用于另一任务，请重新选择。")
        return item

    def submit(
        self,
        key,
        code,
        values,
        sources,
        request_id,
        *,
        on_created=None,
        scene_snapshot=None,
    ):
        if not key:
            raise ValueError("请先配置 API 密钥。")
        args = parameters(code, values)
        requested = source_ids(code, sources)
        previous = self.previous(key, code, args, request_id, requested)
        if previous:
            return previous["id"]
        if scene_snapshot is not None:
            sources = {**requested, "main": scene_snapshot()}
        inputs = select_inputs(self.library, code, sources, key)
        if (
            code == "texture"
            and not args.get("texture_prompt")
            and not inputs.get("guide")
        ):
            raise ValueError("请填写纹理描述或选择参考图片。")
        if code == "animate":
            rig = self.library.get(inputs["main"]).get("args", {}).get("rig_type")
            if args["animation"] not in animation_presets(rig):
                raise ValueError("所选动作不适用于此骨架，请选择匹配的动作。")
        parent_id = inputs.get("main") or inputs.get("front")
        parent = self.library.get(parent_id) if parent_id else {}
        try:
            item = self.library.create(
                OPS[code]["label"],
                "task",
                identity=request_id,
                status="preparing",
                sending_stage="upload",
                operation=code,
                args=args,
                inputs=inputs,
                **(
                    {"request_sources": requested} if scene_snapshot is not None else {}
                ),
                parent=parent_id,
                source_label=parent.get("name", ""),
                account=account(key),
                estimate=estimate(code, args),
            )
        except sqlite3.IntegrityError:
            previous = self.previous(key, code, args, request_id, requested)
            if previous:
                return previous["id"]
            raise
        self.schedule(item, key, fresh=True)
        if on_created is not None:
            on_created(item["id"])
        return item["id"]

    def schedule(self, item, key, *, fresh=False, recover_id=None):
        if not key or account(key) != item["account"]:
            raise ValueError("请使用提交此任务的 API 密钥。")
        resumable = (
            item.get("task")
            or (item.get("precheck") and item["status"] in {"checking", "paused"})
            or item["status"] in {"preparing", "upload_paused"}
        )
        if recover_id:
            recover_id = str(UUID(recover_id))
            if item.get("task") or (
                item["status"] not in {"unknown", "sending"}
                and not legacy_rig_precheck(item)
            ):
                raise ValueError("此任务已有处理结果，请刷新资产区。")
        elif not fresh and (
            not resumable
            or legacy_rig_precheck(item)
            or item["status"] in {"failed", "ready", "unknown", "sending"}
        ):
            raise ValueError("当前任务无法继续接收。")
        uid = item["id"]
        with self.lock:
            if uid in self.active:
                return
            self.active.add(uid)

        def run():
            try:
                with self.library.job_lock(uid, blocking=fresh) as acquired:
                    if not acquired:
                        return
                    try:
                        latest = self.library.get(uid)
                        if not fresh and legacy_rig_precheck(latest):
                            if not recover_id:
                                return
                            latest = self.library.update(
                                uid, status="unknown", sending_stage="precheck"
                            )
                        if recover_id:
                            if latest["status"] not in {
                                "unknown",
                                "sending",
                            } or latest.get("task"):
                                return
                            client = self.client(key)
                            try:
                                match = client.request("/tasks/" + recover_id)
                                precheck = latest.get("sending_stage") == "precheck"
                                operation = (
                                    "check" if precheck else latest["operation"]
                                )
                                if (
                                    match.get("task_id") != recover_id
                                    or match.get("type") != TASK_TYPES[operation]
                                ):
                                    raise ValueError("任务编号与此操作类型不符，请核对。")
                                remote = match.get("input")
                                if not isinstance(remote, dict):
                                    remote = {}
                                sent = latest.get("prepared") or {}
                                original_object = latest.get("input_object")
                                remote_file = remote.get("file")
                                remote_obj = (
                                    remote_file.get("object")
                                    if isinstance(remote_file, dict)
                                    else None
                                )
                                remote_object = (
                                    remote_obj.get("key")
                                    if isinstance(remote_obj, dict)
                                    and isinstance(remote_obj.get("key"), str)
                                    else None
                                )
                                if (
                                    original_object
                                    and remote_object
                                    and hashlib.sha256(
                                        remote_object.encode()
                                    ).hexdigest()
                                    != original_object
                                ):
                                    raise ValueError("原任务编号使用了另一份上传文件。")
                                for name in ("prompt", "model", "animation", "input"):
                                    if (
                                        name in sent
                                        and name in remote
                                        and remote[name] != sent[name]
                                    ):
                                        raise ValueError(
                                            "原任务编号与本次提交的素材或设置不符。"
                                        )
                                fields = (
                                    {"precheck": recover_id, "status": "checking"}
                                    if precheck
                                    else {"task": recover_id, "status": "queued"}
                                )
                                latest = self.library.update(uid, message="", **fields)
                            except Exception as exc:
                                self.library.update(
                                    uid, status="unknown", message=self.error(exc)
                                )
                                return
                            self.receive(latest, client, False)
                            return
                        if fresh and latest["status"] != "preparing":
                            return
                        if not fresh and latest["status"] in {
                            "preparing",
                            "upload_paused",
                        }:
                            self.receive(latest, self.client(key), True)
                            return
                        if (
                            not fresh
                            and not latest.get("task")
                            and latest["status"] not in {"checking", "paused"}
                        ):
                            return
                        if latest["status"] not in {"ready", "failed"}:
                            self.receive(latest, self.client(key), fresh)
                    except Exception as exc:
                        current = self.library.get(uid)
                        state = (
                            "paused"
                            if current.get("task") or current.get("precheck")
                            else "failed"
                        )
                        if current["status"] == "sending":
                            rejected = (
                                isinstance(exc, ServiceError)
                                and 400 <= exc.status < 500
                                and exc.status != 408
                            )
                            state = "failed" if rejected else "unknown"
                        elif current["status"] in {"preparing", "upload_paused"}:
                            state = "upload_paused"
                        elif current["status"] == "failed":
                            state = "failed"
                        self.library.update(
                            uid, status=state, message=self.error(exc)
                        )
            finally:
                with self.lock:
                    self.active.discard(uid)

        self.pool.submit(run)

    def body(self, client, item):
        code = item["operation"]
        mode = OPS[code]["source"]
        body = dict(item["args"])
        items = {k: self.library.get(v) for k, v in item["inputs"].items()}
        if mode == "views" and "main" in items:
            source = items["main"]
            if source["operation"] == "editviews":
                body["inputs"] = [
                    {view: client.upload(self.library.path(source, view))}
                    for view in VIEWS
                ]
            else:
                body["inputs"] = [{"task_id": source["task"]}]
        elif mode == "views":
            body["inputs"] = [
                {v: client.upload(self.library.path(items[v]))}
                for v in VIEWS
                if v in items
            ]
        elif mode in TASK_SOURCES:
            main = items["main"]
            body["input"] = (
                main.get("segment_task", main["task"])
                if mode == "segment_task"
                else main["task"]
            )
        elif mode != "none":
            body["input"] = client.upload(self.library.path(items["main"]))
        if code == "texture" and "guide" in items:
            prompt = dict(body.get("texture_prompt", {}))
            prompt["style_image" if "text" in prompt else "image"] = {
                "file_token": client.upload(self.library.path(items["guide"]))
            }
            body["texture_prompt"] = prompt
        return body

    def query_task(self, client, task):
        failures = 0
        while not self.stop.is_set():
            try:
                return client.request("/tasks/" + task)
            except (ServiceError, URLError, TimeoutError, ConnectionError) as exc:
                if isinstance(exc, ServiceError):
                    if exc.status == 429:
                        self.stop.wait(max(3, min(exc.retry_after, 120)))
                        continue
                    if exc.status not in {408, 500, 502, 503, 504}:
                        raise
                failures += 1
                if failures >= 3:
                    raise
                self.stop.wait(3 * failures)
        return None

    def finish_rig_check(self, uid, check_id, client):
        unknown = 0
        while not self.stop.is_set():
            result = self.query_task(client, check_id)
            if result is None:
                return
            if result["status"] == "success":
                if result.get("output", {}).get("riggable") is not True:
                    self.library.update(uid, status="failed")
                    raise ValueError("绑定检查未通过，未发起付费绑骨。")
                return
            if result["status"] in {"failed", "cancelled", "banned", "expired"}:
                self.library.update(uid, status="failed")
                raise ValueError("云端绑定检查失败，未发起付费绑骨。")
            unknown = (
                unknown + 1 if result["status"] not in {"queued", "running"} else 0
            )
            if unknown >= 3:
                raise ValueError("绑定检查状态暂不可辨认，请稍后继续接收。")
            self.stop.wait(3)

    def receive(self, item, client, fresh):
        uid = item["id"]
        code = item["operation"]
        if fresh:
            body = self.body(client, item)
            input_object = getattr(client, "upload_objects", {}).get(body.get("input"))
            if input_object:
                self.library.update(uid, input_object=input_object)
            if code == "rig":
                self.library.update(
                    uid, prepared=body, sending_stage="precheck", status="sending"
                )
                check = client.request(OPS["check"]["path"], {"input": body["input"]})
                check_id = str(UUID(check["task_id"]))
                self.library.update(
                    uid, precheck=check_id, prepared=body, status="checking"
                )
                self.finish_rig_check(uid, check_id, client)
        elif item.get("precheck") and not item.get("task"):
            self.finish_rig_check(uid, item["precheck"], client)
            body = item.get("prepared") or self.body(client, item)
        if not item.get("task"):
            if self.stop.is_set():
                return
            self.library.update(
                uid, status="sending", sending_stage="main", prepared=body
            )
            response = client.request(OPS[code]["path"], body)
            task = str(UUID(response["task_id"]))
            self.library.update(uid, task=task, status="queued", message="")
        else:
            task = str(UUID(item["task"]))
        unknown = 0
        while not self.stop.is_set():
            result = self.query_task(client, task)
            if result is None:
                return
            state = result.get("status")
            unknown = (
                unknown + 1
                if state
                not in {
                    "success",
                    "queued",
                    "running",
                    "failed",
                    "cancelled",
                    "banned",
                    "expired",
                }
                else 0
            )
            if unknown >= 3:
                raise ValueError("服务连续返回未知状态，请稍后继续接收原任务。")
            if state == "success":
                self.library.update(
                    uid,
                    status="downloading",
                    progress=100,
                    actual=result.get("credits_consumed"),
                )
                self.save_result(item, result["output"], client)
                return
            if state in {"failed", "cancelled", "banned", "expired"}:
                self.library.update(
                    uid,
                    status="failed",
                    message=str(result.get("error_message") or "云端任务已终止。")[
                        :350
                    ],
                )
                return
            self.library.update(
                uid,
                status="queued" if state == "queued" else "running",
                progress=result.get("progress"),
                message="",
            )
            self.stop.wait(3)

    def save_result(self, item, output, client):
        code = item["operation"]
        kind, links = output_files(code, item["args"], output)
        directory = self.library.directory(item["id"])
        directory.mkdir(exist_ok=True)
        stage = directory / ".receiving"
        stage.mkdir(exist_ok=True)
        with ExitStack() as rollback:
            try:
                files, meta, preview_error = self.receive_files(
                    item, client, kind, links, stage
                )
                for name in files.values():
                    target = directory / name
                    (stage / name).replace(target)
                    rollback.callback(target.unlink, missing_ok=True)
            finally:
                shutil.rmtree(stage)
            if kind == "report":
                meta.update(
                    riggable=output["riggable"], rig_type=output.get("rig_type", "")
                )
            if output.get("seg_task_id"):
                meta["segment_task"] = str(UUID(output["seg_task_id"]))
            if kind == "model" and item.get("parent"):
                parent = self.library.get(item["parent"])
                if parent["kind"] == "model":
                    old_scale, old_shift = parent.get("transform", [1.0, [0, 0, 0]])
                    scale, shift = (
                        output.get("normalize_scale"),
                        output.get("normalize_translation"),
                    )
                    if valid_transform(scale, shift):
                        meta["transform"] = [
                            old_scale * scale,
                            [v * scale + d for v, d in zip(old_shift, shift)],
                        ]
                    else:
                        meta["transform"] = [old_scale, old_shift]
                    if parent.get("alignment") or (
                        not valid_transform(scale, shift) and OPS[code]["source"] == "model"
                    ):
                        meta["alignment"] = "服务未提供完整对齐信息，请核对放置位置和比例。"
            self.library.update(
                item["id"],
                status="ready",
                kind=kind,
                files=files,
                message=(
                    "云端预览图未能接收。"
                    if preview_error and "preview" not in files
                    else ""
                ),
                **meta,
            )
            rollback.pop_all()

    def receive_files(self, item, client, kind, links, directory):
        files = {}
        meta = {}
        preview_error = ""
        for slot, (url, fallback) in links.items():
            try:
                files[slot], shape = save_file(
                    client, directory, kind, slot, url, fallback
                )
                if kind == "image" and slot == "main":
                    meta["shape"] = shape
            except (OSError, ValueError, HTTPException) as exc:
                if slot != "preview":
                    raise
                preview_error = self.error(exc)
        if item["operation"] == "editviews" and len(files) < len(VIEWS):
            source = self.library.get(item["inputs"]["main"])
            for view in VIEWS:
                if view not in files:
                    original = self.library.path(source, view)
                    target = directory / (view + original.suffix)
                    shutil.copyfile(original, target)
                    files[view] = target.name
        if kind == "model" and files["main"].endswith(".glb"):
            path = directory / files["main"]
            meta["triangles"] = glb_info(path)
            if "preview" not in files and thumbnail(path, directory / "preview.png"):
                files["preview"] = "preview.png"
        return files, meta, preview_error
