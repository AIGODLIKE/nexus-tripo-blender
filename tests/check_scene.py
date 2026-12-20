# SPDX-FileCopyrightText: 2026 ACGGIT
# SPDX-FileCopyrightText: 2026 sunkanwei
# SPDX-License-Identifier: GPL-3.0-only
"""Run inside factory-startup Blender to check selected-file isolation and undo."""

import importlib
import importlib.util
import json
import pathlib
import sys
import tempfile
from dataclasses import replace
from math import pi
from types import SimpleNamespace
from unittest.mock import patch

import bmesh
import bpy
from bpy import context as ctx
from mathutils import Matrix, Quaternion, Vector


def _load_addon():
    root = pathlib.Path(__file__).resolve().parents[1]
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
io = importlib.import_module(ext.place.__module__)
libmod = importlib.import_module("nexus_tripo.library")
asset_drop = importlib.import_module("nexus_tripo.asset_drop")
controls = importlib.import_module("nexus_tripo.drop_controls")
nexus = importlib.import_module("nexus_tripo.nexus_web")


def bounds(ob):
    pts = [ob.matrix_world @ v.co for v in ob.data.vertices]
    return tuple(round(f(p[k] for p in pts), 4) for k in range(3) for f in (min, max))


with tempfile.TemporaryDirectory() as tmp:
    lib = libmod.Library(pathlib.Path(tmp) / "lib")
    cube = ctx.active_object
    cube.name = "Edited"
    cube.location = (2.5, -1, 0.5)
    cube.scale = (1.3, 0.8, 1.1)
    bpy.ops.mesh.primitive_ico_sphere_add(location=(7, 9, 0))
    other = ctx.active_object
    other.name = "Unselected"
    other.select_set(False)
    cube.select_set(True)
    ctx.view_layer.objects.active = cube
    mat = bpy.data.materials.new("Orange")
    mat.diffuse_color = (1, 0.45, 0.03, 1)
    cube.data.materials.clear()
    cube.data.materials.append(mat)
    bpy.ops.object.mode_set(mode="EDIT")
    bm = bmesh.from_edit_mesh(cube.data)
    next(iter(bm.verts)).co.x = -3.25
    bmesh.update_edit_mesh(cube.data)
    snap = io.snapshot(ctx, lib)
    assert ctx.mode == "EDIT_MESH", ctx.mode
    bpy.ops.object.mode_set(mode="OBJECT")
    ctx.view_layer.update()
    orig = bounds(cube)
    assert orig[0] < 0 and snap["triangles"] == 12 and "preview" in snap["files"], snap
    assert len(ctx.scene.objects) == 4
    assert len(ctx.selected_objects) == 1 and ctx.active_object == cube
    lib = libmod.Library(lib.root)
    assert lib.list()[0]["id"] == snap["id"]
    added = io.place(ctx, lib, snap["id"])
    meshes = [o for o in added if o.type == "MESH"]
    assert len(meshes) == 1 and bounds(meshes[0]) == orig, (
        orig,
        [bounds(o) for o in meshes],
    )
    assert (
        any(m and m.name.startswith("Orange") for m in meshes[0].data.materials)
        and "Unselected" not in meshes[0].name
    )
    assert len(ctx.scene.objects) == 5
    original_objects = set(ctx.scene.objects)
    original_active = ctx.active_object
    obj = pathlib.Path(tmp) / "triangle.obj"
    obj.write_text("o Triangle\nv 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")
    second = io.add_local(ctx, lib, obj)
    assert second["triangles"] == 1 and set(ctx.scene.objects) == original_objects
    assert ctx.active_object == original_active, (ctx.active_object, original_active)
    ext._library = lib
    bpy.utils.register_class(ext.NEXUS_TRIPO_OT_place)
    count = len(ctx.scene.objects)
    bpy.ops.ed.undo_push(message="Before Tripo placement")
    assert "FINISHED" in bpy.ops.nexus_tripo.place(
        "EXEC_DEFAULT", True, asset=snap["id"]
    )
    assert len(ctx.scene.objects) == count + 1
    assert bpy.ops.ed.undo.poll()
    bpy.ops.ed.undo()
    assert len(ctx.scene.objects) == count and lib.path(snap).is_file()
    bpy.ops.ed.redo()
    assert len(ctx.scene.objects) == count + 1
    bpy.utils.unregister_class(ext.NEXUS_TRIPO_OT_place)
    ext._library = None
    source = ctx.scene.objects["Edited"]
    bpy.ops.object.select_all(action="DESELECT")
    source.select_set(True)
    ctx.view_layer.objects.active = source
    source.rotation_euler.z = 0.4
    modifier = source.modifiers.new("Visible bevel", "BEVEL")
    modifier.width = 0.15
    modifier.segments = 2
    ctx.view_layer.update()
    evaluated = source.evaluated_get(ctx.evaluated_depsgraph_get())
    original_bounds = bounds(evaluated)
    edited = io.snapshot(ctx, lib)
    assert edited["triangles"] > 12 and len(source.modifiers) == 1
    placed = io.place(ctx, lib, edited["id"])
    new_mesh = next(o for o in placed if o.type == "MESH")
    assert bounds(new_mesh) == original_bounds
    # Reproduce only the published normalization formula, using real Blender geometry.
    scale, shift = 0.25, [0.2, 0.3, -0.4]
    blender_shift = Vector((shift[0], -shift[2], shift[1]))
    new_mesh.matrix_world = (
        Matrix.Translation(blender_shift)
        @ Matrix.Scale(scale, 4)
        @ new_mesh.matrix_world
    )
    ctx.view_layer.update()
    normalized = io.snapshot(ctx, lib)
    lib.update(normalized["id"], transform=[scale, shift])
    aligned = io.place(ctx, lib, normalized["id"])
    assert bounds(next(o for o in aligned if o.type == "MESH")) == original_bounds
    print(
        "TRIPO_SCENE_OK",
        json.dumps(
            {
                "triangles": snap["triangles"],
                "bounds": orig,
                "model_files": snap["files"],
                "undo_redo": True,
                "obj_import": True,
                "reopen": True,
                "visible_modifier": True,
                "inverse_normalization": True,
            }
        ),
    )

# Exercise the native importers with the same rotated, animated hierarchy in both formats.
with tempfile.TemporaryDirectory() as tmp:
    folder = pathlib.Path(tmp)
    lib = libmod.Library(folder / "assets")
    bpy.ops.object.select_all(action="DESELECT")
    bpy.ops.object.armature_add(location=(1, 2, 0))
    rig = ctx.object
    for frame, x in ((1, 1), (11, 3)):
        rig.location.x = x
        rig.keyframe_insert(data_path="location", frame=frame)
    ctx.scene.frame_set(1)
    bpy.ops.mesh.primitive_cube_add(size=2)
    body = ctx.object
    body.parent = rig
    body.scale = (1, 0.5, 1)
    body.location = (0, 0, 1)
    rig.select_set(True)
    ctx.view_layer.objects.active = rig
    glb, fbx = folder / "animated.glb", folder / "animated.fbx"
    bpy.ops.export_scene.gltf(
        filepath=str(glb), use_selection=True, export_format="GLB"
    )
    bpy.ops.export_scene.fbx(
        filepath=str(fbx),
        use_selection=True,
        add_leaf_bones=False,
        bake_anim_use_all_actions=False,
        bake_anim_use_nla_strips=False,
    )
    ext._library = lib
    bpy.utils.register_class(ext.NEXUS_TRIPO_OT_place)
    view = next(a for a in ctx.screen.areas if a.type == "VIEW_3D")
    region = next(r for r in view.regions if r.type == "WINDOW")
    old_fbx = lib.add(fbx, "model")
    from nexus_tripo.jobs import select_inputs

    before_count = set(bpy.data.user_map())
    select_inputs(lib, "uv", {"main": old_fbx["id"]}, None)
    assert lib.get(old_fbx["id"])["triangles"] == 12
    assert set(bpy.data.user_map()) == before_count
    for file in (glb, fbx):
        scene = ctx.scene
        fps = 48 if file == fbx else 24
        scene.render.fps = fps
        scene.frame_set(1)
        rec = lib.add(file, "model", transform=[0.5, [0.1, 0.2, -0.3]])
        pos = Vector((6, -3, 2))
        dest = dict(
            position=list(pos),
            rotation=list(Quaternion((0, 0, 1), pi / 2)),
            scene=scene.session_uid,
            collection=ctx.collection.session_uid,
        )
        bpy.ops.ed.undo_push(message="Before dropping animated model")
        count = len(scene.objects)
        result = bpy.ops.nexus_tripo.place(
            "EXEC_DEFAULT", True, asset=rec["id"], destination=json.dumps(dest)
        )
        assert "FINISHED" in result
        assert scene.render.fps == fps
        placed = [o for o in scene.objects if o.get("tripo_asset_id") == rec["id"]]
        assert len(placed) == 2 and ctx.active_object.type == "ARMATURE"
        assert ext.scene_parent() == rec["id"]
        mesh = next(o for o in placed if o.type == "MESH")
        box = bounds(mesh)
        base = Vector(((box[0] + box[1]) / 2, (box[2] + box[3]) / 2, box[4]))
        assert (base - pos).length < 0.001, (file.suffix, base, pos)
        assert abs(box[1] - box[0] - 2) < 0.001 and abs(box[3] - box[2] - 4) < 0.001, (
            box
        )
        preview = asset_drop.DropPreview()
        before_preview = set(bpy.data.user_map())
        try:
            preview.prepare(lib.path(rec), rec, scene)
            preview.worker.wait(timeout=30)
            preview.load()
            assert preview.data is not None and not preview.error, preview.error
            positions, color, triangles = preview.data
            assert (color[:, 0] == color[:, 1]).all() and (
                color[:, 1] == color[:, 2]
            ).all()
            matrix = io.landing_matrix(preview.bounds, dest)
            pts = [matrix @ Vector(v) for v in positions]
            assert len(triangles) == 12
            assert all(
                abs(f(p[k] for p in pts) - box[k * 2 + i]) < 0.001
                for k in range(3)
                for i, f in enumerate((min, max))
            )
            assert set(bpy.data.user_map()) == before_preview
        finally:
            preview.clear()
        # FBX keys are placed one frame after time zero, at the project's rate.
        start = mesh.matrix_world.translation.copy()
        if file == fbx:
            scene.frame_set(13)
            halfway = mesh.matrix_world.translation - start
            assert (halfway - Vector((0, 2, 0))).length < 0.03, halfway
        scene.frame_set(41)
        delta = mesh.matrix_world.translation - start
        assert (delta - Vector((0, 4, 0))).length < 0.01, (file.suffix, delta)
        # Resizing must survive animation evaluation without altering its keyed channels.
        arm = ctx.active_object
        target = controls.StretchTarget(arm)
        target.apply(Matrix.Scale(1.5, 4))
        ctx.view_layer.update()
        sized = arm.matrix_world.copy()
        scene.frame_set(1)
        scene.frame_set(41)
        assert (arm.matrix_world.translation - sized.translation).length < 1e-4
        assert (arm.matrix_world.to_scale() - sized.to_scale()).length < 1e-4
        target.restore()
        scene.frame_set(1)
        bpy.ops.ed.undo()
        assert len(ctx.scene.objects) == count
        bpy.ops.ed.redo()
        restored = next(
            o
            for o in ctx.scene.objects
            if o.type == "MESH" and o.get("tripo_asset_id") == rec["id"]
        )
        assert bounds(restored) == box

    # The ordinary placement button also retains coordinate correction during playback.
    ctx.scene.frame_set(1)
    plain = io.place(ctx, lib, rec["id"])
    body = next(o for o in plain if o.type == "MESH")
    start = body.matrix_world.translation.copy()
    ctx.scene.frame_set(41)
    assert (body.matrix_world.translation - start - Vector((4, 0, 0))).length < 0.01
    ctx.scene.frame_set(1)

    bpy.ops.mesh.primitive_cube_add(size=2, location=(-2, 0, 0))
    left = ctx.object
    bpy.ops.mesh.primitive_cube_add(size=2, location=(2, 0, 0))
    left.select_set(True)
    pair = io.snapshot(ctx, lib)
    siblings = io.place(ctx, lib, pair["id"], dest)
    assert len(siblings) == 2 and all(not o.parent for o in siblings)
    assert set(ctx.selected_objects) == set(siblings)
    center = (
        siblings[0].matrix_world.translation + siblings[1].matrix_world.translation
    ) / 2
    assert (center - pos - Vector((0, 0, 1))).length < 0.001
    assert ext.scene_parent() == pair["id"]

    multi = folder / "scenes.gltf"
    bpy.ops.export_scene.gltf(
        filepath=str(multi), use_selection=True, export_format="GLTF_SEPARATE"
    )
    doc = json.loads(multi.read_text())
    doc["scenes"].append({"nodes": [doc["scenes"][0]["nodes"].pop()]})
    multi.write_text(json.dumps(doc))
    record = io.add_local(ctx, lib, multi)
    parts = io.place(ctx, lib, record["id"], dest)
    assert len(parts) == 2 and record["triangles"] == pair["triangles"]
    preview = asset_drop.DropPreview()
    try:
        preview.prepare(multi, {}, ctx.scene)
        preview.worker.wait(timeout=30)
        preview.load()
        matrix = io.landing_matrix(preview.bounds, dest)
        predicted = [matrix @ Vector(point) for point in preview.data[0]]
        observed = [ob.matrix_world @ v.co for ob in parts for v in ob.data.vertices]
        assert all(
            abs(f(p[i] for p in predicted) - f(p[i] for p in observed)) < 1e-4
            for i in range(3)
            for f in (min, max)
        )
    finally:
        preview.clear()

    # Controls apply only to this copy, even after selecting one of several roots.
    duplicate = io.place(ctx, lib, pair["id"], dest)
    part = next(o for o in siblings if o.get("tripo_instance_owner"))
    bpy.ops.object.select_all(action="DESELECT")
    part.select_set(True)
    ctx.view_layer.objects.active = part
    with ctx.temp_override(area=view, region=region):
        controls.select_instance(ctx)
    assert set(ctx.selected_objects) == set(siblings)
    assert ctx.active_object == controls.instance_root(part)
    assert all(o not in ctx.selected_objects for o in duplicate)
    intermediate = bpy.data.objects.new("Intervening parent", None)
    ctx.collection.objects.link(intermediate)
    intermediate.parent = siblings[0]
    siblings[1].parent = intermediate
    assert controls.roots(siblings) == [siblings[0]]
    siblings[1].parent = None
    bpy.data.objects.remove(intermediate, do_unlink=True)

    # An asymmetric multipart model must just clear an oblique board.
    push = Vector((1, 1, 0)).normalized()
    corners = [Vector(p) for p in ((-3, 0, 1), (2, -4, 0), (3, 4, 1))]
    matrix = io.landing_matrix(
        corners, {**dest, "push": tuple(push), "clearance": 0.02}
    )
    assert abs(min(((matrix @ p) - pos).dot(push) for p in corners) - 0.02) < 1e-5

    original = set(bpy.data.user_map())
    selected, active = set(ctx.selected_objects), ctx.active_object
    real = io.import_file

    def partial(*args, **kwargs):
        bpy.ops.mesh.primitive_cube_add()
        bpy.data.collections.new("Interrupted import")
        raise ValueError("interrupted")

    io.import_file = partial
    try:
        try:
            io.place(ctx, lib, rec["id"], dest)
        except ValueError as err:
            assert str(err) == "interrupted"
        else:
            raise AssertionError("incomplete import succeeded")
        assert set(bpy.data.user_map()) == original
        assert set(ctx.selected_objects) == selected and ctx.active_object == active
    finally:
        io.import_file = real

    with ctx.temp_override(area=view, region=region):
        win = ctx.window.as_pointer()
        target = nexus.WebDragTarget(
            win,
            view.as_pointer(),
            "VIEW_3D",
            region.width / 2,
            region.height / 2,
            region_pointer=region.as_pointer(),
        )
        assert not asset_drop.target_region(replace(target, x=-1), win)
        assert not asset_drop.target_region(replace(target, over_web=True), win)
        assert not asset_drop.target_region(target, win + 1)
        assert asset_drop.target_region(target, win) == (ctx.window, view, region)
        # Background Blender has no native redo panel. Resolve in the real region,
        # then run its REGISTER/UNDO operator with the normal headless context.
        place_at = asset_drop.place_at

        def headless_place(uid, destination):
            with ctx.temp_override(area=None, region=None):
                place_at(uid, destination)

        for phase, release, expected in (
            ("dropped", target, 2),
            ("dropped", None, 0),
            ("dropped", replace(target, over_web=True), 0),
            ("cancelled", target, 0),
        ):
            session = SimpleNamespace(
                disposed=False,
                drag_state=lambda _: nexus.WebDragState("sample", phase, release),
                cancel_drag=lambda _: None,
            )
            drop = asset_drop.AssetDrop(session, "studio", win)
            drop.active = dict(drag="sample", uid=rec["id"], angle=0.0)
            count = len(ctx.scene.objects)
            with patch.object(asset_drop, "place_at", headless_place):
                assert drop.tick() is None and drop.tick() is None
            assert len(ctx.scene.objects) == count + expected, (phase, drop.message)
        path = folder / "colour.png"
        image = bpy.data.images.new("image drop fixture", width=4, height=2, alpha=True)
        image.pixels[:] = [1, 0, 0, 1, 0, 1, 0, 0] * 4
        image.filepath_raw, image.file_format = str(path), "PNG"
        image.save()
        for fmt, suffix, mime in (
            ("PNG", ".png", "image/png"),
            ("JPEG", ".jpg", "image/jpeg"),
            ("WEBP", ".webp", "image/webp"),
        ):
            uploaded = folder / "upload"
            image.filepath_raw, image.file_format = str(uploaded), fmt
            image.save()
            taken = SimpleNamespace(path=uploaded, mime=mime)
            scope = SimpleNamespace(resource=SimpleNamespace(take=lambda _: taken))
            result = ext.drop_image(
                {"resourceId": "fixture", "name": "参考图" + suffix}, scope
            )
            assert result["ok"], result
            item = lib.get(result["data"]["id"])
            assert item["name"] == "参考图" and item["shape"] == [4, 2]
            assert (
                lib.path(item).suffix == suffix
                and lib.path(item).read_bytes() == uploaded.read_bytes()
            )
        bpy.data.images.remove(image)
        record = io.add_local(ctx, lib, path)
        count = len(ctx.scene.objects)
        session = SimpleNamespace(
            disposed=False,
            cancel_drag=lambda _: None,
            drag_state=lambda _: nexus.WebDragState("board", "dropped", target),
        )
        drop = asset_drop.AssetDrop(session, "studio", win)
        drop.board = io.image_board.BoardPreview(lib.path(record))
        drop.active = dict(drag="board", uid=record["id"], angle=0.0, kind="image")
        with patch.object(asset_drop, "place_at", headless_place):
            drop.tick()
            drop.tick()
        assert len(ctx.scene.objects) == count + 1, drop.message
        obj = ctx.active_object
        assert (
            obj.get("tripo_image_board") and obj.get("tripo_asset_id") == record["id"]
        )
        assert obj.type == "MESH" and len(obj.data.polygons) == 1
        vertices = [v.co for v in obj.data.vertices]
        assert (vertices[1] - vertices[0]).length == 2 * (
            vertices[3] - vertices[0]
        ).length
        tex = obj.active_material.node_tree.nodes.active
        assert tex.type == "TEX_IMAGE" and tex.image.packed_file
        assert [tuple(uv.vector) for uv in obj.data.uv_layers.active.uv] == list(
            io.image_board.UVS
        )
        assert not drop.board and not drop.active

        # drop_image with name=None must fall back to "参考图" rather than "None".
        uploaded = folder / "unnamed.png"
        uploaded.write_bytes(path.read_bytes())
        taken = SimpleNamespace(path=uploaded, mime="image/png")
        scope = SimpleNamespace(resource=SimpleNamespace(take=lambda _: taken))
        unnamed = ext.drop_image({"resourceId": "fixture", "name": None}, scope)
        assert unnamed["ok"] and unnamed["data"]["name"] == "参考图", unnamed

        # Excluded-collection armature & hidden child meshes must not crash snapshot().
        excluded_col = bpy.data.collections.new("ExcludedRig")
        ctx.scene.collection.children.link(excluded_col)
        bpy.ops.object.select_all(action="DESELECT")
        bpy.ops.object.armature_add()
        hidden_arm = ctx.active_object
        excluded_col.objects.link(hidden_arm)
        for col in tuple(hidden_arm.users_collection):
            if col != excluded_col:
                col.objects.unlink(hidden_arm)
        ctx.view_layer.layer_collection.children[excluded_col.name].exclude = True
        bpy.ops.object.empty_add()
        parent_empty = ctx.active_object
        bpy.ops.mesh.primitive_cube_add(size=1)
        vis_mesh = ctx.active_object
        vis_mesh.parent = parent_empty
        mod = vis_mesh.modifiers.new("Arm", "ARMATURE")
        mod.object = hidden_arm
        bpy.ops.mesh.primitive_cube_add(size=1)
        hidden_child = ctx.active_object
        hidden_child.parent = parent_empty
        hidden_child.hide_set(True)
        bpy.ops.object.select_all(action="DESELECT")
        parent_empty.select_set(True)
        # Snapshot must also work when active_object is None while selection is non-empty.
        ctx.view_layer.objects.active = None
        isolated_snap = io.snapshot(ctx, lib)
        assert isolated_snap["triangles"] == 12, isolated_snap
        assert isolated_snap["name"] == parent_empty.name

        # NEXUS_TRIPO_OT_open.poll requires VIEW_3D.
        assert ext.NEXUS_TRIPO_OT_open.poll(ctx) is True
        assert (
            ext.NEXUS_TRIPO_OT_open.poll(SimpleNamespace(area=None)) is False
        )
        assert (
            ext.NEXUS_TRIPO_OT_open.poll(
                SimpleNamespace(area=SimpleNamespace(type="TEXT_EDITOR"))
            )
            is False
        )

        # NEXUS_TRIPO_OT_pick resets filter_glob and validates images_only suffix.
        bpy.utils.register_class(ext.NEXUS_TRIPO_OT_pick)
        try:
            pick_prop = bpy.ops.nexus_tripo.pick.get_rna_type().properties[
                "filter_glob"
            ]
            assert pick_prop.is_skip_save
            try:
                bpy.ops.nexus_tripo.pick(
                    "EXEC_DEFAULT",
                    filepath=str(glb),
                    request_id="req-img",
                    images_only=True,
                )
            except RuntimeError as err:
                assert "PNG" in str(err), str(err)
            else:
                raise AssertionError("images_only pick must reject .glb")
            assert "PNG" in ext._picker.get("error", "")
            # Invoke filter_glob reset: images_only -> all media.
            fake_op = SimpleNamespace(
                models_only=False,
                images_only=True,
                filter_glob="",
            )
            with patch.object(ext.ImportHelper, "invoke", return_value={"RUNNING_MODAL"}):
                ext.NEXUS_TRIPO_OT_pick.invoke(fake_op, ctx, None)
                assert fake_op.filter_glob == "*.png;*.jpg;*.jpeg;*.webp"
                fake_op.images_only = False
                ext.NEXUS_TRIPO_OT_pick.invoke(fake_op, ctx, None)
                assert fake_op.filter_glob == ext._ALL_MEDIA_GLOB
        finally:
            bpy.utils.unregister_class(ext.NEXUS_TRIPO_OT_pick)
    bpy.ops.ed.undo()
    assert len(ctx.scene.objects) == count
    bpy.ops.ed.redo()
    assert (
        ctx.active_object.get("tripo_image_board")
        and len(ctx.scene.objects) == count + 1
    )
    bpy.utils.unregister_class(ext.NEXUS_TRIPO_OT_place)
    ext._library = None
    print(
        "TRIPO_DROP_OK animated GLB/FBX, placement, undo/redo, rollback, release target and single import"
    )
