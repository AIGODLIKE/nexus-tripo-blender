# SPDX-FileCopyrightText: 2026 ACGGIT
# SPDX-FileCopyrightText: 2026 sunkanwei
# SPDX-License-Identifier: GPL-3.0-only
"""Own pending single-image placements for the originating viewport and file session."""

from dataclasses import dataclass
from itertools import product
from math import isfinite
from sqlite3 import Error as DatabaseError
from time import monotonic

import bpy
from bpy.app.handlers import persistent
from mathutils import Vector

from . import scan_draw
from .scene_io import bounds, mesh_corners

_SCANS = {}
_handlers = []
_next_read = 0.0
_SIDE = 2.0


@dataclass
class Scan:
    uid: str
    library: object
    window: int
    area: int
    space: int
    region: int
    scene: int
    layer: int
    layer_name: str
    collection: int
    position: Vector
    started: float
    side: float = _SIDE
    status: str = "preparing"
    progress: float | None = None
    flight: object = None
    pending_frame: tuple | None = None
    draw_failed: bool = False

    def destination(self):
        return dict(
            scene=self.scene,
            collection=self.collection,
            position=list(self.position),
            rotation=[1, 0, 0, 0],
        )

    def resolve_position(self, context, points, added):
        if not any(
            obj.type == "MESH"
            and obj.visible_get(
                view_layer=context.view_layer, viewport=context.space_data
            )
            for obj in added
        ):
            raise ValueError("原放置集合在当前视图中不可见。")
        low, high = bounds(points)
        return choose_position(context, self, high - low, set(added), keep=True)

    def target(self, *, after_undo=False):
        for window in bpy.context.window_manager.windows:
            if window.as_pointer() != self.window:
                continue
            if window.scene.session_uid != self.scene:
                break
            layer = window.view_layer
            if layer.as_pointer() != self.layer:
                # Undo rebuilds the RNA pointer of an otherwise unchanged view layer.
                if not after_undo or layer.name != self.layer_name:
                    break
                self.layer = layer.as_pointer()
            self.layer_name = layer.name
            for area in window.screen.areas:
                if (
                    area.as_pointer() == self.area
                    and area.spaces.active.as_pointer() == self.space
                ):
                    for region in area.regions:
                        if (
                            region.as_pointer() == self.region
                            and region.type == "WINDOW"
                        ):
                            return window, area, region
        return None


def box(base, size):
    half = Vector((size.x / 2, size.y / 2, 0))
    return base - half, base - half + size


def obstacles(context, scan, excluded):
    result = []
    graph = context.evaluated_depsgraph_get()
    for inst in graph.object_instances:
        obj = inst.object
        owner = inst.parent if inst.is_instance else obj
        if (
            obj.type
            not in {
                "MESH",
                "CURVE",
                "CURVES",
                "SURFACE",
                "FONT",
                "META",
                "VOLUME",
                "POINTCLOUD",
                "GREASEPENCIL",
            }
            or owner.original in excluded
            or obj.original in excluded
            or not owner.original.visible_get(
                view_layer=context.view_layer, viewport=context.space_data
            )
        ):
            continue
        result.append(bounds(mesh_corners(obj, inst.matrix_world)))
    for other in _SCANS.values():
        if other is not scan and other.scene == scan.scene:
            result.append(box(other.position, Vector((other.side,) * 3)))
    return result


def clear_sight(start, end, solids):
    direction = end - start
    for lo, hi in solids:
        near, far = 0.0, 1.0
        for i in range(3):
            if abs(direction[i]) < 1e-8:
                if start[i] < lo[i] or start[i] > hi[i]:
                    break
                continue
            a, b = (lo[i] - start[i]) / direction[i], (hi[i] - start[i]) / direction[i]
            near, far = max(near, min(a, b)), min(far, max(a, b))
            if far < near:
                break
        else:
            return False
    return True


def choose_position(context, scan, size, excluded=(), *, keep=False):
    solids = obstacles(context, scan, excluded)
    rotation = context.region_data.view_rotation
    direction = rotation @ Vector((0, 0, 1))
    right = rotation @ Vector((1, 0, 0))
    stride = max(scan.side, size.x, size.y) * 1.4
    gap = stride * 0.05
    # Broad, shallow ground geometry can extend a little above the world grid.
    floors = [
        (lo, hi)
        for lo, hi in solids
        if min(hi.x - lo.x, hi.y - lo.y) >= 4 * scan.side
        and hi.z - lo.z <= scan.side / 4
        and 0 < hi.z <= scan.side / 4
    ]
    first_free = None
    for radius in range(9):
        ring = [
            (x, y)
            for x in range(-radius, radius + 1)
            for y in range(-radius, radius + 1)
            if max(abs(x), abs(y)) == radius
        ]
        for x, y in sorted(
            ring,
            key=lambda p: (
                p[0] ** 2 + p[1] ** 2,
                -abs(p[0] * right.x + p[1] * right.y),
                -p[0] * right.x - p[1] * right.y,
                -p[0] * direction.x - p[1] * direction.y,
            ),
        ):
            base = scan.position + Vector((x * stride, y * stride, 0))
            base.z = 0
            low, high = box(base, size)
            for lo, hi in floors:
                if (
                    lo.x <= low.x
                    and lo.y <= low.y
                    and hi.x >= high.x
                    and hi.y >= high.y
                ):
                    base.z = max(base.z, hi.z)
            low.z, high.z = base.z, base.z + size.z
            if any(
                lo.x < high.x + gap
                and hi.x > low.x - gap
                and lo.y < high.y + gap
                and hi.y > low.y - gap
                and lo.z < high.z + gap
                and hi.z > low.z + 1e-5
                for lo, hi in solids
            ):
                continue
            if keep and radius == 0:
                return base
            center = base + Vector((0, 0, size.z / 2))
            eye = center + direction * max(size.length * 2.5, stride)
            # Probe inside the corners to avoid counting a supporting floor as an occluder.
            if all(
                clear_sight(center + (Vector(sign) * size) * 0.48, eye, solids)
                for sign in product((-1, 1), repeat=3)
            ):
                return base
            if first_free is None:
                first_free = base
    if first_free is None:
        raise ValueError("附近没有足够的空位。")
    return first_free


@dataclass
class Flight:
    start: float
    origin: Vector
    distance: float
    goal: Vector
    end_distance: float
    rotation: object
    perspective: str
    previous: Vector
    previous_distance: float

    def advance(self, view, now):
        if (
            (view.view_location - self.previous).length > 1e-4
            or abs(view.view_distance - self.previous_distance) > 1e-4
            or abs(view.view_rotation.dot(self.rotation)) < 0.999999
            or view.view_perspective != self.perspective
        ):
            return False
        t = min(1.0, max(0.0, (now - self.start) / 0.46))
        ease = t * t * (3 - 2 * t)
        view.view_location = self.origin.lerp(self.goal, ease)
        view.view_distance = self.distance + (self.end_distance - self.distance) * ease
        self.previous = view.view_location.copy()
        self.previous_distance = view.view_distance
        return t < 1


def frame(context, scan, opening):
    view = context.region_data
    left, right = opening
    width = max(0.04, right - left)
    mx, my = (abs(view.window_matrix[i][i]) for i in (0, 1))
    if min(mx, my, view.view_distance) <= 1e-6:
        raise ValueError("当前视图无法取景。")
    # Horizontal/vertical viewport half-extents at unit viewing distance.
    factor = 1.0 if view.is_perspective else view.view_distance
    hx, hy = 1 / (mx * factor), 1 / (my * factor)
    radius = scan.side * 0.87
    end = radius / min(width * hx * 0.78, hy * 0.70) + (
        radius if view.is_perspective else 0
    )
    center = scan.position + Vector((0, 0, scan.side * 0.5))
    rotation = view.view_rotation.copy()
    goal = center - (rotation @ Vector((1, 0, 0))) * ((left + right - 1) * hx * end)
    origin = view.view_location.copy()
    scan.flight = Flight(
        monotonic(),
        origin,
        view.view_distance,
        goal,
        end,
        rotation,
        view.view_perspective,
        origin.copy(),
        view.view_distance,
    )


def draw(labels):
    ctx = bpy.context
    for scan in _SCANS.values():
        if (
            not scan.draw_failed
            and ctx.window.as_pointer() == scan.window
            and ctx.region.as_pointer() == scan.region
            and ctx.scene.session_uid == scan.scene
            and ctx.view_layer.as_pointer() == scan.layer
            and ctx.space_data.as_pointer() == scan.space
        ):
            try:
                if labels:
                    scan_draw.label(scan)
                else:
                    scan_draw.volume(scan, monotonic())
            except (RuntimeError, MemoryError):
                # Remove handlers and update the library on the timer, outside drawing.
                scan.draw_failed = True


def note(lib, uid, message):
    try:
        lib.update(uid, placement_note=message)
    except (DatabaseError, OSError, ValueError):
        # A presentation error must never turn an accepted job into a failed submission.
        print("Nexus Tripo：", message)


def start(context, lib, uid, opening):
    # Background Blender can expose RNA areas but has no live GPU viewport or undo HUD.
    if bpy.app.background or uid in _SCANS:
        return
    try:
        if (
            not context.area
            or context.area.type != "VIEW_3D"
            or not context.region_data
            or context.mode != "OBJECT"
        ):
            raise ValueError("当前视图无法自动放置。")
        if context.space_data.lock_object or context.space_data.lock_cursor:
            raise ValueError("当前视角已锁定。")
        view = context.region_data
        base = view.view_location.copy()
        base.z = 0
        scan = Scan(
            uid,
            lib,
            context.window.as_pointer(),
            context.area.as_pointer(),
            context.space_data.as_pointer(),
            context.region.as_pointer(),
            context.scene.session_uid,
            context.view_layer.as_pointer(),
            context.view_layer.name,
            context.collection.session_uid,
            base,
            monotonic(),
        )
        scan.position = choose_position(context, scan, Vector((scan.side,) * 3))
        for other in _SCANS.values():
            if other.region == scan.region:
                other.flight = None
                other.pending_frame = None
        if not (
            isinstance(opening, (list, tuple))
            and len(opening) == 2
            and all(isinstance(v, (int, float)) and isfinite(v) for v in opening)
            and 0 <= opening[0] < opening[1] <= 1
        ):
            opening = (0, 1)
        if view.view_perspective == "CAMERA":
            rotation = view.view_matrix.to_quaternion().inverted()
            view.view_perspective = "PERSP"
            view.view_rotation = rotation
            # Blender rebuilds the user projection on redraw after exiting camera view.
            scan.pending_frame = tuple(opening)
        else:
            frame(context, scan, opening)
        _SCANS[uid] = scan
        if not _handlers:
            for labels, phase in ((False, "POST_VIEW"), (True, "POST_PIXEL")):
                _handlers.append(
                    bpy.types.SpaceView3D.draw_handler_add(
                        draw, (labels,), "WINDOW", phase
                    )
                )
        if not bpy.app.timers.is_registered(tick):
            bpy.app.timers.register(tick, first_interval=0)
        context.area.tag_redraw()
    except Exception as exc:
        finish(uid)
        if not _SCANS:
            clear()
        note(lib, uid, f"生成任务已接收。{exc} 可从资产区手动放入。")


def for_placement(context, uid):
    scan = _SCANS.get(uid)
    if not scan or scan.target() != (context.window, context.area, context.region):
        raise ValueError("原生成视图已关闭。")
    return scan


def finish(uid):
    scan = _SCANS.pop(uid, None)
    if scan and (target := scan.target()):
        target[1].tag_redraw()


def is_busy(context):
    if context.mode != "OBJECT" or context.window_manager.is_interface_locked:
        return True
    return any(
        op.bl_rna.identifier.startswith(("TRANSFORM_OT_", "SCULPT_OT_", "PAINT_OT_"))
        or op.bl_rna.identifier in {
            "NEXUS_TRIPO_OT_drag_input",
            "NEXUS_TRIPO_OT_stretch",
        }
        or {"BLOCKING", "GRAB_CURSOR", "GRAB_CURSOR_X", "GRAB_CURSOR_Y"}
        & getattr(op, "bl_options", set())
        for op in context.window.modal_operators
    )


def update(scan, context):
    item = scan.library.get(scan.uid)
    scan.status = item["status"]
    progress = item.get("progress")
    scan.progress = (
        progress if type(progress) in (int, float) and isfinite(progress) else None
    )
    if scan.status == "ready":
        if is_busy(context):
            note(scan.library, scan.uid, "已保存。结束当前操作后，可从资产区手动放入。")
            finish(scan.uid)
        elif not scan.flight:
            result = bpy.ops.nexus_tripo.place(
                "EXEC_DEFAULT", True, asset=scan.uid, from_scan=True
            )
            if "FINISHED" not in result:
                raise ValueError("自动放置未完成。")
    elif scan.status == "failed":
        finish(scan.uid)


def tick():
    global _next_read
    now = monotonic()
    poll = now >= _next_read
    if poll:
        _next_read = now + 0.4
    animate = False
    for uid, scan in tuple(_SCANS.items()):
        try:
            if scan.draw_failed:
                raise ValueError("当前视图无法绘制扫描框。")
            target = scan.target()
            if not target:
                finish(uid)
                note(
                    scan.library,
                    uid,
                    "原生成视图已关闭或切换，完成后可从资产区手动放入。",
                )
                continue
            window, area, region = target
            with bpy.context.temp_override(window=window, area=area, region=region):
                if scan.pending_frame is not None:
                    frame(bpy.context, scan, scan.pending_frame)
                    scan.pending_frame = None
                if scan.flight and not scan.flight.advance(
                    bpy.context.region_data, now
                ):
                    scan.flight = None
                if poll or (scan.status == "ready" and not scan.flight):
                    update(scan, bpy.context)
                if uid not in _SCANS:
                    continue
                moving = bool(scan.flight or scan.status == "running")
                animate |= moving
                if poll or moving:
                    area.tag_redraw()
        except (
            KeyError,
            ValueError,
            RuntimeError,
            OSError,
            ReferenceError,
            AttributeError,
            DatabaseError,
        ) as exc:
            finish(uid)
            note(scan.library, uid, f"自动放置已停止，可从资产区手动放入。{exc}")
    if not _SCANS:
        release_drawing()
        return None
    return 1 / 30 if animate else 0.16


def release_drawing():
    global _next_read
    for handler in _handlers:
        bpy.types.SpaceView3D.draw_handler_remove(handler, "WINDOW")
    _handlers.clear()
    scan_draw.clear()
    _next_read = 0.0


@persistent
def after_history(*_):
    for scan in _SCANS.values():
        scan.target(after_undo=True)


@persistent
def clear(*_):
    for uid, scan in tuple(_SCANS.items()):
        finish(uid)
        note(scan.library, uid, "生成展示已关闭，完成后可从资产区手动放入。")
    if bpy.app.timers.is_registered(tick):
        bpy.app.timers.unregister(tick)
    release_drawing()
