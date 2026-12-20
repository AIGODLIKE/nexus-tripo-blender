# SPDX-FileCopyrightText: 2026 ACGGIT
# SPDX-FileCopyrightText: 2026 sunkanwei
# SPDX-License-Identifier: GPL-3.0-only
"""Run in an isolated, windowed, factory-startup Blender with offline mode."""

import importlib.util
import json
import os
import sys
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from unittest.mock import patch

import bpy
from mathutils import Vector

ctx = bpy.context
if bpy.app.background or bpy.app.online_access or "--factory-startup" not in sys.argv:
    raise RuntimeError(
        "Run this check in a separate Blender window with --factory-startup --offline-mode."
    )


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


ext = _load_addon()
scans = ext.generation_scan


def submit(op="image3d"):
    request = str(uuid4())
    data = dict(
        cmd="submit", op=op, request=request, values={}, sources={"main": image["id"]}
    )
    if op == "text3d":
        data["values"]["prompt"] = "a cup"
    uid = ext.command(data, None)
    lib.directory(uid).mkdir(exist_ok=True)
    assert ext.command(data, None) == uid
    return uid


def progress(uid, status, **kw):
    lib.update(uid, status=status, **kw)
    scans._next_read = 0
    scans.tick()


def ready(uid):
    # Reuse already downloaded bytes inside the isolated library.
    (lib.directory(uid) / "model.glb").write_bytes(model.read_bytes())
    progress(uid, "ready", kind="model", files={"main": "model.glb"})
    if uid in scans._SCANS:
        # A quick download must wait for the viewport to reach its destination.
        assert not objects(uid)
        flight = scans._SCANS[uid].flight
        assert flight
        flight.start -= 1
        scans.tick()


def objects(uid):
    return [o for o in ctx.scene.objects if o.get("tripo_asset_id") == uid]


def model_box(uid):
    points = [
        p
        for o in objects(uid)
        if o.type == "MESH"
        for p in scans.mesh_corners(o, o.matrix_world)
    ]
    return scans.bounds(points)


with TemporaryDirectory() as tmp, ExitStack() as cleanup:
    lib = ext.Library(Path(tmp) / "library")
    ext._library = lib
    ext._jobs = ext.Jobs(lib)
    image = ext.add_local(ctx, lib, Path(ext.__file__).parent / "web/image-templates.png")
    model = Path(tmp) / "model.glb"
    if fixture := os.getenv("TRIPO_SCAN_MODEL"):
        model = Path(fixture)
    else:
        bpy.ops.export_scene.gltf(filepath=str(model), use_selection=True)
    ext.register()
    cleanup.callback(ext.unregister)
    win = ctx.window
    area = next(a for a in win.screen.areas if a.type == "VIEW_3D")
    region = next(r for r in area.regions if r.type == "WINDOW")
    with (
        ctx.temp_override(area=area, region=region),
        patch.object(
            ext, "connected_key", return_value=ext.Connection("global", "offline")
        ),
        patch.object(ext._jobs, "schedule"),
    ):
        bpy.ops.mesh.primitive_cube_add(size=1)
        ctx.active_object.dimensions = (100, 100, 0.2)
        ctx.view_layer.update()
        bpy.ops.ed.undo_push(message="Before generation")
        first, second = submit(), submit()
        assert first in scans._SCANS and second in scans._SCANS, lib.get(first).get(
            "placement_note"
        )
        a, b = (scans._SCANS[k].position.copy() for k in (first, second))
        assert (a - b).length >= scans._SIDE
        assert max(abs(a.x), abs(a.y)) > 1 and abs(a.z - 0.1) < 1e-5
        assert submit("text3d") not in scans._SCANS
        progress(first, "paused")
        assert scans._SCANS[first].status == "paused"
        progress(first, "running", progress=41)
        assert scans._SCANS[first].progress == 41
        ready(second)
        assert second not in scans._SCANS and objects(second), lib.get(second).get(
            "placement_note"
        )
        lo, hi = model_box(second)
        size = hi - lo
        stored = ctx.window_manager.operators[-1]
        assert (
            not stored.from_scan
            and (Vector(json.loads(stored.destination)["position"]) - b).length < 0.001
        )
        assert (Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z)) - b).length < 0.001
        assert bpy.ops.ed.undo() == {"FINISHED"}
        scans.tick()
        assert first in scans._SCANS and not objects(second)
        assert bpy.ops.ed.redo() == {"FINISHED"}
        scans.tick()
        assert first in scans._SCANS and objects(second)
        bpy.ops.mesh.primitive_cube_add(size=3, location=a + Vector((0, 0, 1.5)))
        ready(first)
        assert objects(first) and first not in scans._SCANS, lib.get(first).get(
            "placement_note"
        )
        lo, hi = model_box(first)
        assert (hi - lo - size).length < 0.001 and (
            a - Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z))
        ).length > 1
        assert bpy.ops.ed.undo() == {"FINISHED"}
        assert (
            not objects(first)
            and objects(second)
            and lib.path(lib.get(first)).is_file()
        )
        scans.tick()
        assert not objects(first)
        assert bpy.ops.ed.redo() == {"FINISHED"}
        placed = model_box(first)
        assert (placed[0] - lo).length < 0.001 and (placed[1] - hi).length < 0.001
        scans.tick()
        assert len(objects(first)) > 0 and first not in scans._SCANS
        manual = submit()
        (lib.directory(manual) / "model.glb").write_bytes(model.read_bytes())
        lib.update(manual, kind="model", status="ready", files={"main": "model.glb"})
        bpy.ops.nexus_tripo.place("EXEC_DEFAULT", True, asset=manual)
        count = len(objects(manual))
        scans.tick()
        assert count and len(objects(manual)) == count and manual not in scans._SCANS
        failed = submit()
        progress(failed, "failed")
        assert failed not in scans._SCANS
        navigated = submit()
        moved = ctx.region_data.view_location + Vector((0.5, 0, 0))
        ctx.region_data.view_location = moved
        progress(navigated, "running")
        assert scans._SCANS[navigated].flight is None
        assert scans._SCANS[navigated].progress is None
        assert (ctx.region_data.view_location - moved).length < 1e-5
        progress(navigated, "failed")
        draw_failure = submit()
        with patch.object(scans.scan_draw, "volume", side_effect=RuntimeError) as draw:
            scans.draw(False)
            scans.draw(False)
            draw.assert_called_once()
        scans.tick()
        assert draw_failure not in scans._SCANS and lib.get(draw_failure).get(
            "placement_note"
        )
        ctx.space_data.lock_cursor = True
        locked = submit()
        assert locked not in scans._SCANS and lib.get(locked).get("placement_note")
        ctx.space_data.lock_cursor = False
        switched = submit()
        original = win.scene
        win.scene = bpy.data.scenes.new("Other file scene")
        ready(switched)
        assert (
            not objects(switched)
            and switched not in scans._SCANS
            and lib.get(switched).get("placement_note")
        )
        win.scene = original
        assert not objects(switched)
        editing = submit()
        bpy.ops.mesh.primitive_cube_add()
        bpy.ops.object.mode_set(mode="EDIT")
        ready(editing)
        assert not objects(editing) and lib.get(editing).get("placement_note")
        bpy.ops.object.mode_set(mode="OBJECT")
        layer = ctx.view_layer.active_layer_collection
        hidden_group = bpy.data.collections.new("Hidden before delivery")
        ctx.scene.collection.children.link(hidden_group)
        group_layer = ctx.view_layer.layer_collection.children[hidden_group.name]
        ctx.view_layer.active_layer_collection = group_layer
        hidden = submit()
        ctx.view_layer.active_layer_collection = layer
        group_layer.exclude = True
        before = set(bpy.data.objects)
        ready(hidden)
        assert set(bpy.data.objects) == before and lib.get(hidden).get("placement_note")
        win.scene = bpy.data.scenes.new("Empty scan stage")
        big = submit()
        reserved = scans._SCANS[big].position.copy()
        assert (reserved.xy - ctx.region_data.view_location.xy).length < 0.001
        # The scene changes after reservation; only the final, much wider object overlaps.
        bpy.ops.mesh.primitive_cube_add(
            size=1, location=reserved + Vector((2.5, 0, 0.5))
        )
        lib.update(big, transform=[0.05, [0, 0, 0]])
        ready(big)
        lo, hi = model_box(big)
        assert (hi - lo - size * 20).length < 0.01
        assert ((hi.xy + lo.xy) * 0.5 - reserved.xy).length > 1
        crowded = submit()
        bpy.ops.mesh.primitive_cube_add(size=1000, location=(0, 0, 50))
        before = set(ctx.scene.objects)
        ready(crowded)
        assert set(ctx.scene.objects) == before and lib.get(crowded).get(
            "placement_note"
        )
        assert lib.path(lib.get(crowded)).is_file()
        assert not scans._SCANS and not scans._handlers
        win.scene = bpy.data.scenes.new("Start another file")
        closing = submit()
        assert closing in scans._SCANS
        scans.clear()
        ready(closing)
        assert not objects(closing) and lib.get(closing).get("placement_note")
        assert not scans._handlers and not bpy.app.timers.is_registered(scans.tick)
    print("SCAN INTEGRATION PASSED")
