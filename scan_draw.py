# SPDX-FileCopyrightText: 2026 ACGGIT
# SPDX-FileCopyrightText: 2026 sunkanwei
# SPDX-License-Identifier: GPL-3.0-only
"""Draw a transient generation volume in world space, without scene objects."""

import blf
import bpy
import gpu
from bpy_extras.view3d_utils import location_3d_to_region_2d
from gpu_extras.batch import batch_for_shader
from mathutils import Vector

_ring = ((-0.5, -0.5, 0), (0.5, -0.5, 0), (0.5, 0.5, 0), (-0.5, 0.5, 0))
_geometry = None


def clear():
    global _geometry
    _geometry = None


def batches():
    global _geometry
    if _geometry is None:
        line = gpu.shader.from_builtin("POLYLINE_UNIFORM_COLOR")
        fill = gpu.shader.from_builtin("UNIFORM_COLOR")
        edges = [(i, (i + 1) % 4) for i in range(4)]
        cube = _ring + tuple((x, y, 1) for x, y, _ in _ring)
        frame = (
            edges + [(i + 4, j + 4) for i, j in edges] + [(i, i + 4) for i in range(4)]
        )
        _geometry = (
            line,
            fill,
            batch_for_shader(line, "LINES", {"pos": cube}, indices=frame),
            batch_for_shader(line, "LINES", {"pos": _ring}, indices=edges),
            batch_for_shader(
                fill, "TRIS", {"pos": _ring}, indices=((0, 1, 2), (0, 2, 3))
            ),
        )
    return _geometry


def volume(scan, time):
    line, fill, frame, rim, sheet = batches()
    blend, depth, mask = (
        gpu.state.blend_get(),
        gpu.state.depth_test_get(),
        gpu.state.depth_mask_get(),
    )
    scale = bpy.context.preferences.system.ui_scale
    try:
        gpu.state.blend_set("ALPHA")
        gpu.state.depth_test_set("LESS_EQUAL")
        gpu.state.depth_mask_set(False)
        with gpu.matrix.push_pop():
            gpu.matrix.translate(scan.position)
            gpu.matrix.scale_uniform(scan.side)
            line.bind()
            line.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
            line.uniform_float("lineWidth", 1.6 * scale)
            line.uniform_float("color", (0.96, 0.78, 0.24, 0.68))
            frame.draw(line)
            if scan.status != "running":
                return
            height = 1.0 - ((time - scan.started) / 1.9) % 1.0
            gpu.matrix.translate((0, 0, height))
            fill.bind()
            fill.uniform_float("color", (1.0, 0.66, 0.06, 0.14))
            sheet.draw(fill)
            line.bind()
            for n, (width, alpha) in enumerate(((2.6, 1.0), (1.8, 0.4), (1.3, 0.18))):
                if n:
                    if height + n * 0.025 > 1:
                        break
                    gpu.matrix.translate((0, 0, 0.025))
                line.uniform_float("lineWidth", width * scale)
                line.uniform_float("color", (1.0, 0.78, 0.12, alpha))
                rim.draw(line)
    finally:
        gpu.state.depth_mask_set(mask)
        gpu.state.depth_test_set(depth)
        gpu.state.blend_set(blend)


_LABELS = {
    "preparing": "准备素材",
    "sending": "正在提交",
    "queued": "排队中",
    "running": "正在生成",
    "downloading": "下载中",
    "paused": "接收中断",
    "upload_paused": "准备素材中断",
    "unknown": "提交待核对",
}


def label(scan):
    ctx = bpy.context
    points = [
        location_3d_to_region_2d(
            ctx.region, ctx.region_data, scan.position + Vector((x, y, z)) * scan.side
        )
        for x, y, _ in _ring
        for z in (0, 1)
    ]
    if any(p is None for p in points):
        return
    center_x = (min(p.x for p in points) + max(p.x for p in points)) / 2
    top = max(p.y for p in points)
    text = _LABELS.get(scan.status, "")
    if scan.status == "running" and scan.progress is not None:
        text += f"  {scan.progress:.0f}%"
    scale = ctx.preferences.system.ui_scale
    blf.size(0, 14 * scale)
    w, _ = blf.dimensions(0, text)
    blf.enable(0, blf.SHADOW)
    try:
        blf.shadow(0, 5, 0.03, 0.03, 0.03, 1)
        blf.position(0, center_x - w / 2, top + 8 * scale, 0)
        blf.color(0, 1, 0.9, 0.57, 1)
        blf.draw(0, text)
    finally:
        blf.disable(0, blf.SHADOW)
