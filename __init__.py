# SPDX-FileCopyrightText: 2026 ACGGIT
# SPDX-FileCopyrightText: 2026 sunkanwei
# SPDX-License-Identifier: GPL-3.0-only
"""Nexus Tripo workbench for Blender, using the embedded Nexus UI Web host."""

import json
import os
import mimetypes
import sqlite3
from functools import lru_cache
from pathlib import Path
from uuid import UUID

import bpy
import bpy.utils.previews
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, EnumProperty, StringProperty
from bpy_extras.io_utils import ImportHelper

from . import credentials, generation_scan
from .asset_drop import AssetDrop, NEXUS_TRIPO_OT_drag_input
from .drop_controls import CONTROL_CLASSES
from .jobs import Jobs, account, legacy_rig_precheck
from .service import Connection
from .library import Library
from .nexus_web import (
    bind,
    register_provider,
    unregister_provider,
    web,
)
from .operations import OPS, active_spec, estimate, parameters
from .scene_io import add_image, add_local, place, snapshot

PLUGIN_ID = "nexus_tripo"
WINDOW = "studio"
_root = Path(__file__).parent
_plugin = None
_drop = None
_library = None
_jobs = None
_picker = {}
_restored = None
_owner = None
_icons = None
_asset_rows = []
_asset_version = 0
_PAGE_SIZE = 8


def library():
    global _library, _jobs
    if _library is None:
        path = bpy.utils.extension_path_user(__package__, path="library", create=True)
        _library = Library(path)
        _jobs = Jobs(_library)
    return _library


@lru_cache(maxsize=1)
def saved_key():
    try:
        return credentials.load(), ""
    except (OSError, UnicodeError):
        return None, "无法读取已保存的密钥，请检查系统凭据是否已解锁。"


def key_value():
    saved, _ = saved_key()
    if saved:
        return saved
    secret = os.environ.get("TRIPO_API_KEY", "").strip()
    region = os.environ.get("TRIPO_API_REGION", "").strip() or "global"
    return Connection(region, secret) if secret and region in {"cn", "global"} else None


def connected_key():
    if not bpy.app.online_access:
        raise ValueError("请先允许 Blender 联网。")
    key = key_value()
    if not key:
        raise ValueError("请先配置 Tripo API 密钥，本次操作尚未上传或扣费。")
    return key


def scene_parent():
    meshes = set()
    for obj in bpy.context.selected_objects:
        if obj.type == "MESH":
            meshes.add(obj)
        elif obj.type in {"ARMATURE", "EMPTY"}:
            meshes.update(
                child for child in obj.children_recursive if child.type == "MESH"
            )
    ids = {obj.get("tripo_asset_id") for obj in meshes}
    if len(ids) == 1:
        uid = ids.pop()
        if isinstance(uid, str) and library().find(uid) is not None:
            return uid
    return None


def state(known_version=None):
    global _restored, _asset_rows, _asset_version
    records = library().list()
    key = key_value()
    online = bpy.app.online_access
    token = account(key) if key and online else None
    if token and _restored != token:
        _restored = token
        _jobs.refresh(key)
        for item in records:
            if item.get("account") == token and item["status"] in {
                "queued",
                "running",
                "downloading",
                "checking",
            }:
                _jobs.schedule(item, key)
    elif not token:
        _restored = None
    names = [
        obj.name
        for obj in bpy.context.selected_objects
        if obj.type in {"MESH", "ARMATURE", "EMPTY"}
    ]
    with _jobs.lock:
        active = set(_jobs.active)
    assets = []
    for item in records:
        public = Library.visible(item)
        if token and item.get("account"):
            public["current_account"] = token == item["account"]
        if item["status"] in {"sending", "preparing"} and item["id"] not in active:
            with library().job_lock(item["id"]) as available:
                legacy_check = legacy_rig_precheck(item)
                if available and (item["status"] == "sending" or legacy_check):
                    public.update(
                        status="unknown",
                        message="提交结果不明，请核对原始回执中的任务编号。",
                    )
                    if legacy_check:
                        public["sending_stage"] = "precheck"
                elif available:
                    public.update(
                        status="upload_paused",
                        message="准备材料时中断，尚未发送创建请求。",
                    )
        assets.append(public)
    if assets != _asset_rows:
        _asset_rows = assets
        _asset_version += 1
    return dict(
        assets=_asset_rows[:_PAGE_SIZE] if known_version != _asset_version else None,
        assetCount=len(_asset_rows),
        assetVersion=_asset_version,
        scene="、".join(names[:5])
        + (f" 等 {len(names)} 个对象" if len(names) > 5 else ""),
        keyed=bool(key),
        online=online,
        balance=_jobs.balance.get(token),
        connectionError=_jobs.balance_error.get(token, "") if key else saved_key()[1],
        picker=dict(_picker),
        dragNotice=[_drop.revision, _drop.message] if _drop else [0, ""],
    )


_ALL_MEDIA_GLOB = "*.glb;*.gltf;*.fbx;*.stl;*.obj;*.png;*.jpg;*.jpeg;*.webp"


class NEXUS_TRIPO_OT_pick(bpy.types.Operator, ImportHelper):
    bl_idname = "nexus_tripo.pick"
    bl_label = "选择本机素材"
    filename_ext = ""
    filter_glob: StringProperty(
        default=_ALL_MEDIA_GLOB,
        options={"HIDDEN", "SKIP_SAVE"},
    )
    request_id: StringProperty(options={"SKIP_SAVE"})
    images_only: BoolProperty(default=False, options={"SKIP_SAVE"})

    models_only: BoolProperty(default=False, options={"SKIP_SAVE"})

    def invoke(self, context, event):
        if self.models_only:
            self.filter_glob = "*.glb;*.gltf;*.fbx;*.stl;*.obj"
        elif self.images_only:
            self.filter_glob = "*.png;*.jpg;*.jpeg;*.webp"
        else:
            self.filter_glob = _ALL_MEDIA_GLOB
        return ImportHelper.invoke(self, context, event)

    def execute(self, context):
        try:
            suffix = Path(self.filepath).suffix.lower()
            if self.models_only and suffix not in {
                ".glb",
                ".gltf",
                ".fbx",
                ".stl",
                ".obj",
            }:
                raise ValueError("请选择 GLB、glTF、FBX、STL 或 OBJ 模型。")
            if self.images_only and suffix not in {
                ".png",
                ".jpg",
                ".jpeg",
                ".webp",
            }:
                raise ValueError("请选择 PNG、JPEG 或 WebP 图片。")
            item = add_local(context, library(), self.filepath)
            _picker.update(
                request=self.request_id, asset=item["id"], error="", pending=False
            )
        except (OSError, RuntimeError, ValueError) as exc:
            _picker.update(
                request=self.request_id, asset="", error=str(exc), pending=False
            )
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}

    def cancel(self, context):
        _picker.update(request=self.request_id, asset="", error="", pending=False)


class NEXUS_TRIPO_OT_key(bpy.types.Operator):
    bl_idname = "nexus_tripo.key"
    bl_label = "Tripo API 连接"
    key: StringProperty(name="API 密钥", subtype="PASSWORD", options={"SKIP_SAVE"})
    clear_key: BoolProperty(name="从本机移除已保存的密钥", options={"SKIP_SAVE"})

    region: EnumProperty(
        name="密钥所属站点",
        items=[
            ("global", "国际站", "developers.tripo3d.ai"),
            ("cn", "中国大陆站", "developers.tripo3d.com"),
        ],
        options={"SKIP_SAVE"},
    )

    def draw(self, context):
        self.layout.prop(self, "region")
        self.layout.prop(self, "key")
        previous = key_value()
        if previous and self.region == previous.region:
            balance = _jobs.balance.get(account(previous)) if _jobs else None
            if balance is not None:
                self.layout.label(text=f"当前 API 余额：{balance} 积分")
            self.layout.label(text="密钥留空时保留当前连接。")
        saved, error = saved_key()
        if saved:
            self.layout.prop(self, "clear_key")
        if error:
            self.layout.label(text=error, icon="ERROR")
        self.layout.label(text="密钥由系统安全保存，下次打开会自动连接。")
        self.layout.label(text="Tripo Studio 网页会员积分与 OpenAPI 积分相互独立。")
        self.layout.label(text="国际站与中国大陆站密钥互不通用，请按密钥归属选择。")
        if os.environ.get("TRIPO_API_KEY", "").strip():
            self.layout.label(text="本机未保存密钥时使用环境变量。")

    def invoke(self, context, event):
        self.key = ""
        saved_key.cache_clear()
        previous = key_value()
        self.clear_key = False
        if previous and bpy.app.online_access:
            library()
            _jobs.refresh(previous)
        self.region = previous.region if previous else "global"
        return context.window_manager.invoke_props_dialog(self, width=380)

    def execute(self, context):
        global _restored
        secret = self.key.strip()
        self.key = ""
        try:
            if self.clear_key:
                credentials.forget()
            elif secret:
                if not secret.isascii() or not secret.isprintable() or " " in secret:
                    raise ValueError("请检查 API 密钥中是否包含空格或无效字符。")
                credentials.save(Connection(self.region, secret))
            elif (previous := key_value()) and self.region != previous.region:
                raise ValueError("切换站点时请填写该站点的 API 密钥。")
        except (OSError, ValueError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        saved_key.cache_clear()
        _restored = None
        return {"FINISHED"}


class NEXUS_TRIPO_OT_place(bpy.types.Operator):
    bl_idname = "nexus_tripo.place"
    bl_label = "放入场景"
    bl_options = {"REGISTER", "UNDO"}
    asset: StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    destination: StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    from_scan: BoolProperty(options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context):
        try:
            scan = (
                generation_scan.for_placement(context, self.asset)
                if self.from_scan
                else None
            )
            if scan:
                dest = scan.destination()
            else:
                dest = json.loads(self.destination) if self.destination else None
            place(
                context,
                library(),
                self.asset,
                dest,
                resolve_position=scan.resolve_position if scan else None,
            )
            if scan:
                # Blender can replay this operator after the live reservation has ended.
                self.destination = json.dumps(dest)
                self.from_scan = False
            generation_scan.finish(self.asset)
        except (OSError, ValueError, RuntimeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


def handle(payload, context):
    try:
        window_id, space_id = _owner or (0, 0)
        for window in bpy.context.window_manager.windows:
            if window.as_pointer() != window_id:
                continue
            for area in window.screen.areas:
                if (
                    area.type == "VIEW_3D"
                    and area.spaces.active.as_pointer() == space_id
                ):
                    region = next(r for r in area.regions if r.type == "WINDOW")
                    with bpy.context.temp_override(
                        window=window, area=area, region=region
                    ):
                        return {"ok": True, "data": command(payload, context)}
        raise ValueError("工作台所在的三维视图已关闭，请从目标视图重新打开。")
    except (ValueError, KeyError, OSError, RuntimeError, sqlite3.Error) as exc:
        return {"ok": False, "error": str(exc)[:350]}


def command(payload, context):
    data = payload if isinstance(payload, dict) else {}
    cmd = data.get("cmd")
    lib = library()
    if cmd == "init":
        cancel_gesture()
        return {"ops": {code: active_spec(code) for code in OPS}}
    if cmd == "state":
        return state(data.get("version"))
    if cmd == "assets":
        offset = data.get("offset")
        if type(offset) is not int or offset < 0:
            raise ValueError("资产页位置无效。")
        if data.get("version") != _asset_version:
            return None
        return _asset_rows[offset : offset + _PAGE_SIZE]
    if cmd == "quote":
        return estimate(
            data["op"], parameters(data["op"], data.get("values", {}), for_quote=True)
        )
    if cmd == "preview":
        item = lib.get(data["id"])
        slot = (
            "preview"
            if "preview" in item["files"]
            else "front"
            if item["kind"] == "views"
            else "main"
        )
        if slot == "main" and item["kind"] != "image":
            return None
        path = lib.path(item, slot)
        return _plugin.bridge().resource.image(
            "thumb-" + item["id"],
            path=str(path),
            mime=mimetypes.guess_type(path.name)[0] or "image/png",
            window_key=WINDOW,
        )
    if cmd == "key":
        bpy.ops.nexus_tripo.key("INVOKE_DEFAULT")
    elif cmd == "pick":
        rid = str(UUID(data["request"]))
        if _picker.get("pending"):
            raise ValueError("已有文件选择对话框。")
        result = bpy.ops.nexus_tripo.pick(
            "INVOKE_DEFAULT",
            request_id=rid,
            images_only=bool(data.get("images")),
            models_only=bool(data.get("models")),
        )
        _picker.update(
            request=rid, asset="", error="", pending="RUNNING_MODAL" in result
        )
    elif cmd == "snapshot":
        return snapshot(bpy.context, lib, scene_parent())["id"]
    elif cmd in {"drag_prepare", "drag_arm", "drag_begin", "drag_abandon"}:
        if not _drop or not _drop.open or context.window_key != WINDOW:
            raise ValueError("请重新打开 Nexus Tripo。")
        if cmd == "drag_prepare":
            if not _drop.armed:
                _drop.prepare(lib, data["id"])
            return True
        if cmd == "drag_arm":
            if _picker.get("pending"):
                raise ValueError("请先关闭文件选择窗口。")
            return _drop.arm(lib, data["id"])
        if cmd == "drag_begin":
            return _drop.begin(data["token"])
        if _drop.armed and _drop.armed["token"] == data["token"]:
            _drop.disarm()
        return True
    elif cmd == "place":
        result = bpy.ops.nexus_tripo.place("EXEC_DEFAULT", True, asset=data["id"])
        if "FINISHED" not in result:
            raise ValueError("放入场景失败。")
    elif cmd == "manage":
        item = lib.get(data["id"])
        action = data["action"]
        if action == "name":
            name = str(data["name"]).strip()[:100]
            if not name:
                raise ValueError("请填写资产名称。")
            lib.update(item["id"], name=name)
        elif action in {"favorite", "archived"}:
            lib.update(item["id"], **{action: not item.get(action)})
        else:
            raise ValueError("未知资产操作。")
    elif cmd == "submit":
        key = connected_key()
        code = data["op"]
        values = data.get("values", {})
        sources = dict(data.get("sources") or {})
        scene_snapshot = None
        if data.get("scene"):
            if OPS[code]["source"] != "model":
                raise ValueError("此操作不接受场景模型。")
            sources["main"] = {
                "scene": bpy.context.scene.session_uid,
                "selection": sorted(
                    obj.session_uid for obj in bpy.context.selected_objects
                ),
            }

            def scene_snapshot():
                return snapshot(bpy.context, lib, scene_parent())["id"]

        def start_scan(uid):
            generation_scan.start(bpy.context, lib, uid, data.get("opening"))

        return _jobs.submit(
            key,
            code,
            values,
            sources,
            data["request"],
            on_created=start_scan if code == "image3d" else None,
            scene_snapshot=scene_snapshot,
        )
    elif cmd == "resume":
        _jobs.schedule(lib.get(data["id"]), connected_key())
    elif cmd == "recover":
        _jobs.schedule(lib.get(data["id"]), connected_key(), recover_id=data["task"])
    else:
        raise ValueError("未知操作。")
    return True


def drop_image(data, context):
    try:
        if not isinstance(data, dict) or not isinstance(data.get("resourceId"), str):
            raise ValueError("拖入的图片无效，请重新选择。")
        taken = context.resource.take(data["resourceId"])
        if taken.mime not in {"image/png", "image/jpeg", "image/webp"}:
            raise ValueError("请选择 PNG、JPEG 或 WebP 图片。")
        raw_name = data.get("name")
        name = (
            Path(raw_name).stem[:100]
            if isinstance(raw_name, str) and raw_name.strip()
            else ""
        ) or "参考图"
        record = add_image(library(), taken.path, name=name)
        return {"ok": True, "data": Library.visible(record)}
    except (KeyError, OSError, RuntimeError, ValueError, sqlite3.Error) as exc:
        return {"ok": False, "error": str(exc)[:350]}


def plugin():
    global _plugin
    if _plugin is None or _plugin.disposed:
        _plugin = bind(PLUGIN_ID, root=_root)
        _plugin.bridge().action("plugin.nexus_tripo.studio", handle)
        _plugin.bridge().action(
            "plugin.nexus_tripo.drop_image",
            drop_image,
            permissions=("nexus_web.action.plugin.call", "nexus_web.resource.write"),
        )
    return _plugin


class NEXUS_TRIPO_OT_open(bpy.types.Operator):
    bl_idname = "nexus_tripo.open_window"
    bl_label = "Nexus Tripo"
    bl_description = "打开或收起 Nexus Tripo 工作台"

    @classmethod
    def poll(cls, context):
        return context.area is not None and context.area.type == "VIEW_3D"

    def execute(self, context):
        global _owner, _drop
        try:
            host = plugin()
            closed = host.close_window(WINDOW)
            if not closed.ok:
                raise ValueError(closed.message)
            reset_drop()
            if closed.closed:
                return {"FINISHED"}
            _owner = (
                context.window.as_pointer(),
                context.area.spaces.active.as_pointer(),
            )
            _drop = AssetDrop(host, WINDOW, _owner[0])
            result = host.open_window(
                WINDOW,
                web.window(
                    web.local_app("web/index.html"),
                    title="Nexus Tripo",
                    size=web.window_size(
                        (1920, 1200), minimum=(380, 280), auto_fit=True
                    ),
                    placement=web.window_placement("center"),
                    transparent=True,
                    external_files=web.external_files(
                        accept=("image/png", "image/jpeg", "image/webp"),
                        gestures=("drop",),
                        max_files=1,
                        max_file_bytes=20 * 1024**2,
                        max_batch_bytes=20 * 1024**2,
                    ),
                ),
            )
            if not result.ok:
                raise ValueError(result.message + " " + (result.hint or ""))
            _drop.watch_window()
        except (RuntimeError, ValueError, ImportError, AttributeError) as exc:
            reset_drop()
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


def header(self, context):
    self.layout.operator(
        NEXUS_TRIPO_OT_open.bl_idname, text="", icon_value=_icons["tripo"].icon_id
    )


@persistent
def cancel_gesture(*_):
    if _drop:
        _drop.disarm()
        _drop.end()


@persistent
def reset_drop(*_):
    global _drop, _owner
    if _drop:
        _drop.close()
    _drop = _owner = None


CLASSES = (
    NEXUS_TRIPO_OT_key,
    NEXUS_TRIPO_OT_pick,
    NEXUS_TRIPO_OT_place,
    NEXUS_TRIPO_OT_drag_input,
    *CONTROL_CLASSES,
    NEXUS_TRIPO_OT_open,
)


def register():
    global _icons
    _icons = bpy.utils.previews.new()
    _icons.load("tripo", str(_root / "web" / "tripo.png"), "IMAGE")
    register_provider()
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.app.handlers.load_pre.append(reset_drop)
    bpy.app.handlers.load_pre.append(generation_scan.clear)
    bpy.app.handlers.undo_pre.append(cancel_gesture)
    bpy.app.handlers.redo_pre.append(cancel_gesture)
    bpy.app.handlers.undo_post.append(generation_scan.after_history)
    bpy.app.handlers.redo_post.append(generation_scan.after_history)
    bpy.types.VIEW3D_HT_header.append(header)


def unregister():
    global _plugin, _library, _jobs, _restored, _owner, _icons
    bpy.app.handlers.load_pre.remove(reset_drop)
    bpy.app.handlers.load_pre.remove(generation_scan.clear)
    generation_scan.clear()
    bpy.app.handlers.undo_pre.remove(cancel_gesture)
    bpy.app.handlers.redo_pre.remove(cancel_gesture)
    bpy.app.handlers.undo_post.remove(generation_scan.after_history)
    bpy.app.handlers.redo_post.remove(generation_scan.after_history)
    reset_drop()
    bpy.types.VIEW3D_HT_header.remove(header)
    if _icons is not None:
        bpy.utils.previews.remove(_icons)
        _icons = None
    if _jobs:
        _jobs.close()
    if _plugin:
        _plugin.dispose()
    _plugin = _library = _jobs = _restored = _owner = None
    saved_key.cache_clear()
    _asset_rows.clear()
    _picker.clear()
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
    unregister_provider()
