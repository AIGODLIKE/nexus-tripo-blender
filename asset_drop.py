# SPDX-FileCopyrightText: 2026 ACGGIT
# SPDX-FileCopyrightText: 2026 sunkanwei
# SPDX-License-Identifier: GPL-3.0-only
"""Place local library models at the native viewport release point."""

import json
import math
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import bpy
from bpy_extras import view3d_utils
from mathutils import Quaternion, Vector

from .nexus_web import WebDragPreview
from . import image_board
from .drop_preview import DropPreview
from .studio_drop import studio_blocks, studio_landing, visible_studio


def target_region(target, owner):
    if (
        not target
        or target.over_web
        or target.area_type != "VIEW_3D"
        or target.window_pointer != owner
    ):
        return None
    window = next(
        (w for w in bpy.context.window_manager.windows if w.as_pointer() == owner), None
    )
    if not window:
        return None
    for area in window.screen.areas:
        if area.as_pointer() != target.area_pointer or area.type != "VIEW_3D":
            continue
        regions = [
            r
            for r in area.regions
            if r.type == "WINDOW"
            and (
                target.region_pointer is None or r.as_pointer() == target.region_pointer
            )
        ]
        if (
            len(regions) == 1
            and 0 <= target.x < regions[0].width
            and 0 <= target.y < regions[0].height
        ):
            return window, area, regions[0]
    return None


def viewport_ray(context, xy):
    region, view = context.region, context.region_data
    graph = context.evaluated_depsgraph_get()
    origin = view3d_utils.region_2d_to_origin_3d(region, view, xy)
    direction = view3d_utils.region_2d_to_vector_3d(region, view, xy)
    distance = -origin.z / direction.z if abs(direction.z) > 1e-4 else -1
    depth_point = view3d_utils.region_2d_to_location_3d(
        region, view, xy, view.view_location
    )
    fallback = depth_point
    if distance >= 0:
        # Intersect from a nearby point in ortho. Its ray origin can be an entire
        # far-clip distance away even when the ground is right under the cursor.
        start = origin if view.is_perspective else depth_point
        step = -start.z / direction.z
        if abs(step) <= context.space_data.clip_end:
            fallback = start + direction * step
    hit, point, normal, _, obj, _ = context.scene.ray_cast(graph, origin, direction)
    if hit and not obj.original.visible_get(
        view_layer=context.view_layer, viewport=context.space_data
    ):
        # Scene raycasts include geometry excluded from a viewport's local view.
        hit, obj, nearest = False, None, math.inf
        for instance in graph.object_instances:
            mesh = instance.object
            owner = instance.parent if instance.is_instance else mesh
            if mesh.type != "MESH" or not owner.original.visible_get(
                view_layer=context.view_layer, viewport=context.space_data
            ):
                continue
            world = instance.matrix_world
            inverse = world.inverted_safe()
            found, local, n, _ = mesh.ray_cast(
                inverse @ origin, inverse.to_3x3() @ direction
            )
            if found:
                projected = world @ local
                depth = (projected - origin).length_squared
                if depth < nearest:
                    nearest, hit, point, obj = depth, True, projected, mesh
                    normal = (inverse.to_3x3().transposed() @ n).normalized()
    return hit, point, normal, obj.original if obj else None, fallback


def place_at(uid, destination):
    result = bpy.ops.nexus_tripo.place(
        "EXEC_DEFAULT", True, asset=uid, destination=json.dumps(destination)
    )
    if "FINISHED" not in result:
        raise ValueError("未能放置资产。")


class AssetDrop:
    def __init__(self, host, window_key, owner):
        self.host, self.window_key, self.owner = host, window_key, owner
        self.armed = self.active = self.observer = None
        self.stretch = None
        self.handler = self.marker = None
        self.preview = DropPreview()
        self.open = True
        self.board = None
        self.message = ""
        self.revision = 0
        self.poll = self.tick
        self.window_check = self.check_window

    def report(self, text):
        if self.message != text:
            self.message = text
            self.revision += 1

    def prepare(self, library, uid):
        if self.active:
            return
        item = library.get(uid)
        if item["kind"] not in {"model", "image"} or item["status"] != "ready":
            raise ValueError("请选择已保存的模型或图片。")
        path = library.path(item)
        if item["kind"] == "model":
            self.preview.prepare(path, item, bpy.context.scene)
        return item["kind"], path

    def watch_window(self):
        if not bpy.app.timers.is_registered(self.window_check):
            bpy.app.timers.register(self.window_check, first_interval=1)

    def check_window(self):
        # A host close or native area removal need not call our toolbar operator.
        try:
            status = self.host.browser(self.window_key).state().status
        except RuntimeError:
            status = "closed"
        if status in {"closed", "closing", "error"}:
            self.close(checking=True)
            return None
        self.preview.load()
        return 1

    def observe(self):
        if "RUNNING_MODAL" not in bpy.ops.nexus_tripo.drag_input("INVOKE_DEFAULT"):
            raise ValueError("无法接收此次鼠标拖动。")

    def arm(self, library, uid):
        if self.active and self.active.get("drag"):
            previous = self.host.drag_state(self.active["drag"])
            if previous is None or previous.phase != "dragging":
                self.tick(in_poll=False)
        if self.active:
            raise ValueError("上一次拖放正在结束，请重新拖动。")
        self.disarm()
        self.report("")
        kind, path = self.prepare(library, uid)
        token = uuid4().hex
        self.armed = dict(token=token, uid=uid, kind=kind, path=path, angle=0.0)
        try:
            self.observe()
            return token
        except Exception:
            self.disarm()
            raise

    def disarm(self):
        self.armed = None

    def begin(self, token):
        if not self.armed or self.armed["token"] != token:
            return False
        asset = self.armed
        try:
            if asset["kind"] == "image":
                self.board = image_board.BoardPreview(asset["path"])
            result = self.host.begin_drag(
                self.window_key,
                preview=WebDragPreview(
                    path=Path(__file__).parent / "web/image-templates.png",
                    size=(1, 1),
                    opacity=0.0,
                    offset=(0, 0),
                ),
                mode="release",
            )
            self.active, self.armed = asset, None
            asset["drag"] = result.drag_id
            self.handler = bpy.types.SpaceView3D.draw_handler_add(
                self.draw, (), "WINDOW", "POST_VIEW"
            )
            bpy.app.timers.register(self.poll, first_interval=0.01)
            return True
        except Exception:
            self.disarm()
            self.end()
            raise

    def draw(self):
        if self.marker is None:
            return
        target, dest = self.marker
        ctx = bpy.context
        if (
            ctx.window.as_pointer() == self.owner
            and ctx.area.as_pointer() == target.area_pointer
            and (
                not target.region_pointer
                or ctx.region.as_pointer() == target.region_pointer
            )
        ):
            if self.active["kind"] == "image":
                if self.board:
                    try:
                        self.board.draw(dest)
                    except (MemoryError, RuntimeError):
                        self.close_board()
                        self.report("无法显示图片预览，仍可松手放置。")
            else:
                self.preview.draw(ctx, dest)

    def wheel(self, event):
        if not self.marker or event.type not in {
            "WHEELUPMOUSE",
            "WHEELDOWNMOUSE",
            "TRACKPADPAN",
        }:
            return False
        if event.type == "TRACKPADPAN":
            step = (event.mouse_y - event.mouse_prev_y) * 0.5
        else:
            step = 1 if event.type == "WHEELUPMOUSE" else -1
            step *= 1 if event.shift else 15
        self.active["angle"] += math.radians(step)
        return True

    def resolve(self, context, target):
        group = context.collection
        if (
            not context.region_data
            or context.mode != "OBJECT"
            or not context.scene.is_editable
            or not group
            or not group.is_editable
            or group.hide_select
            or group.hide_viewport
            or not context.view_layer.active_layer_collection.visible_get()
        ):
            return None
        xy = target.x, target.y
        event = SimpleNamespace(
            type="MOUSEMOVE",
            value="NOTHING",
            mouse_region_x=xy[0],
            mouse_region_y=xy[1],
            mouse_x=round(context.region.x + xy[0]),
            mouse_y=round(context.region.y + xy[1]),
        )
        app = visible_studio(context)
        if studio_blocks(app, event):
            return None
        ray = viewport_ray(context, xy)
        if self.active.get("kind") == "image":
            dest = image_board.destination(context, ray, self.active["angle"])
            dest.update(scene=context.scene.session_uid, collection=group.session_uid)
            self.marker = target, dest
            return dest
        hit, point, _, _, fallback = ray
        rotation = Quaternion((0, 0, 1), self.active.get("angle", 0))
        dest = dict(position=list(point if hit else fallback))
        existing = studio_landing(app, context, ray)
        if existing:
            landing, clearance = existing
            dest.update(
                position=list(landing.location),
                ground=landing.ground,
                push=list(landing.push),
                clearance=clearance,
            )
            if landing.align_to_normal:
                rotation = (
                    Vector((0, 0, 1)).rotation_difference(
                        Vector(landing.normal).normalized()
                    )
                    @ rotation
                )
        dest.update(
            rotation=list(rotation),
            scene=context.scene.session_uid,
            collection=group.session_uid,
        )
        self.marker = target, dest
        return dest

    def tick(self, *, in_poll=True):
        active = self.active
        if active is None or "drag" not in active:
            return None
        try:
            state = self.host.drag_state(active["drag"])
            self.marker = None
            self.preview.load()
            if active.get("kind") != "image" and self.preview.error:
                self.report(self.preview.error)
            if state and state.reason == "preview_failed":
                self.report("无法显示拖放预览，请重新拖动。")
            if state is not None and state.phase in {"dragging", "dropped"}:
                terminal = state.phase == "dropped"
                if terminal:
                    # Consume before invoking Blender; an operator/undo can re-enter callbacks.
                    active.pop("drag")
                    target = state.target
                    if (
                        active.get("kind") == "image"
                        and target
                        and target.window_pointer == self.owner
                        and target.over_web
                        and target.window_key == self.window_key
                        and target.web_x is not None
                        and target.web_y is not None
                    ):
                        self.host.bridge().event.emit(
                            "plugin.nexus_tripo.image_drop",
                            {"id": active["uid"], "x": target.web_x, "y": target.web_y},
                        )
                parts = target_region(state.target, self.owner)
                if parts is not None:
                    window, area, region = parts
                    with bpy.context.temp_override(
                        window=window, area=area, region=region
                    ):
                        dest = self.resolve(bpy.context, state.target)
                        if terminal and dest is not None:
                            self.close_board()
                            place_at(active["uid"], dest)
                        area.tag_redraw()
                if not terminal:
                    return 0.025
        except Exception as exc:
            self.report(str(exc))
        self.end(in_poll=in_poll)
        return None

    def close_board(self):
        if self.board:
            self.board.close()
            self.board = None

    def end(self, *, in_poll=False):
        active, self.active = self.active, None
        self.marker = self.observer = None
        if self.stretch is not None:
            self.stretch.cancel(bpy.context)
        try:
            if active and active.get("drag") and not self.host.disposed:
                self.host.cancel_drag(active["drag"])
        except RuntimeError as exc:
            self.report(str(exc))
        finally:
            self.close_board()
            if self.handler is not None:
                bpy.types.SpaceView3D.draw_handler_remove(self.handler, "WINDOW")
                self.handler = None
            if not in_poll and bpy.app.timers.is_registered(self.poll):
                bpy.app.timers.unregister(self.poll)

    def close(self, *, checking=False):
        self.disarm()
        self.end()
        self.open = False
        self.preview.clear()
        for window in bpy.context.window_manager.windows:
            if window.as_pointer() == self.owner:
                for area in window.screen.areas:
                    if area.type == "VIEW_3D":
                        area.tag_redraw()
        if not checking and bpy.app.timers.is_registered(self.window_check):
            bpy.app.timers.unregister(self.window_check)


class NEXUS_TRIPO_OT_drag_input(bpy.types.Operator):
    bl_idname = "nexus_tripo.drag_input"
    bl_label = "拖放资产"
    bl_options = {"INTERNAL"}

    def invoke(self, context, event):
        from . import _drop

        if not _drop or not (_drop.armed or _drop.active):
            return {"CANCELLED"}
        self.owner = _drop
        self.owner.observer = self
        context.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        owner = self.owner
        if (
            owner.observer is self
            and owner.armed
            and (event.type in {"LEFTMOUSE", "WINDOW_DEACTIVATE", "ESC", "RIGHTMOUSE"})
        ):
            owner.disarm()
        if owner.observer is not self or not (owner.active or owner.armed):
            return {"FINISHED", "PASS_THROUGH"}
        if owner.active and (
            event.type == "WINDOW_DEACTIVATE"
            or event.value == "PRESS"
            and event.type in {"ESC", "RIGHTMOUSE"}
        ):
            drag_id = owner.active.get("drag")
            if drag_id and not owner.host.disposed:
                try:
                    result = owner.host.cancel_drag(drag_id)
                except RuntimeError:
                    result = None
                if (
                    result
                    and result.phase == "cancelled"
                    and event.type != "WINDOW_DEACTIVATE"
                ):
                    return {"RUNNING_MODAL"}
        if owner.active and owner.wheel(event):
            return {"RUNNING_MODAL"}
        return {"PASS_THROUGH"}
