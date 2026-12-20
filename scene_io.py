# SPDX-FileCopyrightText: 2026 ACGGIT
# SPDX-FileCopyrightText: 2026 sunkanwei
# SPDX-License-Identifier: GPL-3.0-only
"""Blender main-thread scene exchange. Snapshot selected geometry without touching the source mesh."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

from .model_file import glb_info
from . import image_board


def _import_fbx(path):
    # Blender's importer writes the FBX rate into the scene and uses its integer
    # fps for key times. Keep the project's rate and the clip's duration in seconds.
    scene = bpy.context.scene
    render = scene.render
    fps, base = render.fps, render.fps_base
    actions = set(bpy.data.actions)
    offset = 1.0
    try:
        result = bpy.ops.import_scene.fbx(
            filepath=str(path), use_image_search=False, anim_offset=offset
        )
        ratio = fps / base / render.fps
    finally:
        render.fps, render.fps_base = fps, base
    if abs(ratio - 1.0) > 1e-7:
        for action in set(bpy.data.actions) - actions:
            for layer in action.layers:
                for strip in layer.strips:
                    for bag in strip.channelbags:
                        for curve in bag.fcurves:
                            # The FBX importer writes linear keyframes.
                            points = curve.keyframe_points
                            coords = np.empty(2 * len(points), dtype=np.float32)
                            points.foreach_get("co", coords)
                            coords[::2] = (coords[::2] - offset) * ratio + offset
                            points.foreach_set("co", coords)
                            curve.update()
        scene.frame_set(scene.frame_current, subframe=scene.frame_subframe)
    return result


def import_file(path, *, for_drop=False):
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".glb":
        glb_info(path)
    if ext in {".glb", ".gltf"}:
        # An asset placement must not overwrite scene properties or treat the
        # importer's synthetic bone-display mesh as part of the model.
        options = {"import_scene_as_collection": False} if for_drop else {}
        result = bpy.ops.import_scene.gltf(
            filepath=str(path),
            import_pack_images=True,
            disable_bone_shape=True,
            import_scene_extras=False,
            **options,
        )
    elif ext == ".fbx":
        result = _import_fbx(path)
    elif ext == ".obj":
        result = bpy.ops.wm.obj_import(filepath=str(path))
    elif ext == ".stl":
        result = bpy.ops.wm.stl_import(filepath=str(path))
    else:
        raise ValueError("不支持该模型格式。")
    if "FINISHED" not in result:
        raise ValueError("Blender 未能读入该模型。")


@contextmanager
def selection(context):
    layer = context.view_layer
    original = list(context.selected_objects)
    active = layer.objects.active
    mode = active.mode if active else "OBJECT"
    if mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    try:
        yield
    finally:
        for obj in list(context.selected_objects):
            obj.select_set(False)
        for obj in original:
            obj.select_set(True)
        layer.objects.active = active
        if mode != "OBJECT" and active:
            bpy.ops.object.mode_set(mode=mode)


def _view_selectable(obj, layer, layer_objects, viewport):
    return obj in layer_objects and obj.visible_get(
        view_layer=layer, viewport=viewport
    )


def selected_parts(objects, context=None):
    context = context or bpy.context
    layer = context.view_layer
    layer_objects = set(layer.objects)
    viewport = (
        context.space_data
        if isinstance(context.space_data, bpy.types.SpaceView3D)
        else None
    )
    parts = {
        obj
        for obj in objects
        if _view_selectable(obj, layer, layer_objects, viewport)
    }
    for obj in list(parts):
        if obj.type in {"EMPTY", "ARMATURE"}:
            parts.update(
                child
                for child in obj.children_recursive
                if child.type in {"MESH", "ARMATURE", "EMPTY"}
                and _view_selectable(child, layer, layer_objects, viewport)
            )
    meshes = [part for part in parts if part.type == "MESH"]
    if not meshes:
        raise ValueError("请在三维场景中选中要处理的网格模型。")
    for mesh in meshes:
        arm = mesh.find_armature()
        if arm and _view_selectable(arm, layer, layer_objects, viewport):
            parts.add(arm)
        if mesh.data.shape_keys and any(
            m.show_viewport and m.type != "ARMATURE" for m in mesh.modifiers
        ):
            raise ValueError(
                "该对象同时有形态键和可见修改器，无法可靠保留两者。请先在副本上确定要提交的形状。"
            )
        if mesh.instance_type != "NONE":
            raise ValueError("含对象实例的模型请先在副本中将所需实例转换为网格。")
    return {part for part in parts if part.type in {"MESH", "ARMATURE", "EMPTY"}}


def export_selected(context, path):
    objects = list(context.selected_objects)
    active = context.view_layer.objects.active
    parts = selected_parts(objects, context)
    mesh_objects = [obj for obj in parts if obj.type == "MESH"]
    with selection(context):
        for obj in context.selected_objects:
            obj.select_set(False)
        for obj in parts:
            obj.select_set(True)
        context.view_layer.objects.active = (
            active if active in parts else mesh_objects[0]
        )
        has_shapes = any(obj.data.shape_keys for obj in mesh_objects)
        if has_shapes and any(
            m.show_viewport and m.type != "ARMATURE"
            for o in mesh_objects
            for m in o.modifiers
        ):
            raise ValueError("所选模型的形态键与修改器无法一起无损导出。")
        result = bpy.ops.export_scene.gltf(
            filepath=str(path),
            export_format="GLB",
            use_selection=True,
            export_apply=not has_shapes,
            export_yup=True,
            use_active_scene=True,
            export_gn_mesh=True,
            export_animations=any(obj.animation_data for obj in parts),
        )
        if "FINISHED" not in result:
            raise ValueError("当前选择无法导出。")
    count = glb_info(path)
    if path.stat().st_size > 150 * 1024 * 1024:
        raise ValueError("导出的模型超过 Tripo 的 150 MB 上限。")
    return count


def snapshot(context, library, parent=None):
    if not context.selected_objects:
        raise ValueError("请先在三维视图选中模型。")
    active = context.view_layer.objects.active
    name = (
        active.name
        if active in context.selected_objects
        else context.selected_objects[0].name
    )
    with TemporaryDirectory(prefix="tripo-scene-") as tmp:
        path = Path(tmp) / "scene.glb"
        count = export_selected(context, path)
        return library.add(
            path, "model", name=name, triangles=count, origin="scene", parent=parent
        )


def _turn_root_motion(obj, linear, other_clips):
    """glTF and FBX import XYZ location curves together for each root/clip."""
    anim = obj.animation_data
    clips = {(anim.action, anim.action_slot), *other_clips}
    clips.update(
        (strip.action, strip.action_slot)
        for track in anim.nla_tracks
        for strip in track.strips
    )
    for action, slot in clips:
        if action is None or slot is None:
            continue
        for layer in action.layers:
            for strip in layer.strips:
                bag = strip.channelbag(slot)
                if not bag:
                    continue
                curves = [bag.fcurves.find("location", index=i) for i in range(3)]
                if not any(curves):
                    continue
                if (
                    not all(curves)
                    or len({len(c.keyframe_points) for c in curves}) != 1
                ):
                    raise ValueError("模型根动画的位置曲线不完整，无法按落点方向放置。")
                for keys in zip(*(curve.keyframe_points for curve in curves)):
                    coords = [
                        linear @ Vector([getattr(k, attr).y for k in keys])
                        for attr in ("co", "handle_left", "handle_right")
                    ]
                    for axis, key in enumerate(keys):
                        # Capture tangents before moving the point. Imported curves share sampling times.
                        key.co.y = coords[0][axis]
                        key.handle_left.y = coords[1][axis]
                        key.handle_right.y = coords[2][axis]
                for curve in curves:
                    curve.update()


def _transform_root(obj, matrix, rotation, scale, other_clips):
    if not obj.animation_data:
        obj.matrix_world = matrix @ obj.matrix_world
        return
    # Static delta channels compose with the animated rotation and scale on every frame.
    linear = matrix.to_3x3()
    if abs(rotation.angle) > 1e-7 or abs(scale - 1) > 1e-7:
        _turn_root_motion(obj, linear, other_clips)
        obj.location = linear @ obj.location
        if obj.rotation_mode == "QUATERNION":
            obj.delta_rotation_quaternion = rotation @ obj.delta_rotation_quaternion
        else:
            obj.delta_rotation_euler = (
                rotation @ obj.delta_rotation_euler.to_quaternion()
            ).to_euler()
        obj.delta_scale *= scale
    obj.delta_location = linear @ obj.delta_location + matrix.translation


def import_correction(item):
    scale, (tx, ty, tz) = item.get("transform", [1, [0, 0, 0]])
    return Matrix.Scale(1 / scale, 4) @ Matrix.Translation(Vector((-tx, tz, -ty)))


def mesh_corners(mesh, world):
    return [world @ Vector(corner) for corner in mesh.bound_box]


def bounds(points):
    return tuple(
        Vector(op(p[i] for p in points) for i in range(3)) for op in (min, max)
    )


def bounds_center(points, bottom=False):
    low, high = bounds(points)
    center = (low + high) * 0.5
    if bottom:
        center.z = low.z
    return center


def landing_matrix(points, dest):
    rotation = Quaternion(dest["rotation"])
    anchor = rotation @ bounds_center(points, bottom=True)
    offset = Vector(dest["position"]) - anchor
    if dest.get("push") or dest.get("ground"):
        turned = [rotation @ p for p in points]
        if dest.get("push"):
            push = Vector(dest["push"])
            back = min(p.dot(push) for p in turned)
            offset += push * (anchor.dot(push) - back + dest["clearance"])
        if dest.get("ground"):
            offset.z += max(0, -min(p.z for p in turned) - offset.z)
    return Matrix.Translation(offset) @ rotation.to_matrix().to_4x4()


def _fbx_takes(added, before):
    # Additional FBX takes have no owner. The importer names them Object|Stack[|Layer].
    clips = {}
    by_name = {obj.name: obj for obj in added}
    for action in bpy.data.actions:
        if action in before or not action.use_fake_user or action.users != 1:
            continue
        owner_name = action.name
        while "|" in owner_name:
            owner_name = owner_name.rsplit("|", 1)[0]
            if owner_name in by_name:
                if action.slots:
                    clips.setdefault(by_name[owner_name], []).append(
                        (action, action.slots[0])
                    )
                break
    return clips


def import_parts(context, path, before, collection=None):
    scene, layer = context.scene, context.view_layer
    import_file(path, for_drop=collection is not None)
    added = [obj for obj in bpy.data.objects if obj not in before]
    if not any(obj.type == "MESH" for obj in added):
        raise ValueError("导入结果没有网格。")
    if collection is None:
        return added
    # Imported glTF scenes can have distinct dependency graphs. Evaluate all parts
    # together in the destination collection, both in the preview worker and on release.
    if context.window.scene != scene:
        context.window.scene = scene
        context.window.view_layer = layer
    view = context.space_data
    for obj in added:
        if collection not in obj.users_collection:
            collection.objects.link(obj)
        for other in tuple(obj.users_collection):
            if other != collection:
                other.objects.unlink(obj)
        if isinstance(view, bpy.types.SpaceView3D) and view.local_view:
            obj.local_view_set(view, True)
    extra = {s for s in bpy.data.scenes if s not in before and not s.objects}
    extra.update(
        c for c in bpy.data.collections if c not in before and not c.all_objects
    )
    if extra:
        bpy.data.batch_remove(extra)
    context.view_layer.update()
    return added


def _drop_transform(context, added, correction, dest, resolve_position):
    depsgraph = context.evaluated_depsgraph_get()
    points = []
    for obj in added:
        if obj.type == "MESH":
            mesh = obj.evaluated_get(depsgraph)
            points.extend(mesh_corners(mesh, correction @ mesh.matrix_world))
    if resolve_position:
        dest["position"] = list(resolve_position(context, points, added))
    return landing_matrix(points, dest) @ correction


def place(context, library, uid, destination=None, *, resolve_position=None):
    item = library.get(uid)
    allowed = {"model", "image"} if destination is not None else {"model"}
    if item["kind"] not in allowed or item["status"] != "ready":
        raise ValueError("请选择已保存的可放置资产。")
    path = library.path(item)
    if context.mode != "OBJECT":
        raise ValueError("请先回到物体模式，再放入模型。")
    scene, layer = context.scene, context.view_layer
    collection = None
    if destination is not None:
        collection = next(
            (
                c
                for c in (scene.collection, *scene.collection.children_recursive)
                if c.session_uid == destination["collection"]
            ),
            None,
        )
        if (
            scene.session_uid != destination["scene"]
            or not scene.is_editable
            or not collection
            or not collection.is_editable
        ):
            raise ValueError("原放置场景或集合已失效。")
    before = set(bpy.data.user_map())
    selected, active = tuple(context.selected_objects), layer.objects.active
    try:
        if item["kind"] == "image":
            return image_board.place(context, collection, path, item, destination)
        added = import_parts(context, path, before, collection)
        members = set(added)
        roots = [o for o in added if o.parent not in members]
        correction = import_correction(item)
        # Blender remaps ID references when duplicating a complete multipart model.
        leader = min(roots, key=lambda o: o.type not in {"MESH", "ARMATURE"})
        leader["tripo_instance_root"] = True
        for obj in added:
            obj["tripo_asset_id"] = uid
            if obj != leader:
                obj["tripo_instance_owner"] = leader
        matrix = correction
        rotation = Quaternion()
        if destination is not None:
            matrix = _drop_transform(
                context, added, correction, destination, resolve_position
            )
            rotation = Quaternion(destination["rotation"])
        other_clips = _fbx_takes(added, before) if path.suffix.lower() == ".fbx" else {}
        for obj in roots:
            _transform_root(
                obj, matrix, rotation, correction.to_scale().x, other_clips.get(obj, ())
            )
        context.view_layer.update()
        if destination is not None:
            for obj in tuple(context.selected_objects):
                obj.select_set(False)
            for obj in added:
                obj.select_set(True)
            context.view_layer.objects.active = leader
    except Exception:
        if context.window.scene != scene:
            context.window.scene = scene
        if context.window.view_layer != layer:
            context.window.view_layer = layer
        created = set(bpy.data.user_map()) - before
        if created:
            bpy.data.batch_remove(created)
        for obj in tuple(context.selected_objects):
            obj.select_set(False)
        for obj in selected:
            obj.select_set(True)
        layer.objects.active = active
        raise
    return added


def add_image(library, path, *, name=None):
    path = Path(path)
    if not 0 < path.stat().st_size <= 20 * 1024**2:
        raise ValueError("图片须小于等于 20 MB。")
    image = bpy.data.images.load(str(path), check_existing=False)
    try:
        shape = list(image.size)
        if min(shape) <= 0:
            raise ValueError("无法解码图片。")
        image_format = image.file_format
    finally:
        bpy.data.images.remove(image)
    return library.add(path, "image", name=name, image_format=image_format, shape=shape)


@contextmanager
def imported_model(context, path):
    before = set(bpy.data.user_map())
    scene = bpy.data.scenes.new("Nexus Tripo 文件导入")
    window = context.window
    original_scene, original_layer = window.scene, window.view_layer
    try:
        window.scene = scene
        yield import_parts(context, path, before, scene.collection)
    finally:
        window.scene = original_scene
        window.view_layer = original_layer
        generated = set(bpy.data.user_map()) - before
        if generated:
            bpy.data.batch_remove(generated)


def model_triangles(path):
    if path.suffix.lower() == ".glb":
        return glb_info(path)
    with imported_model(bpy.context, path) as objects:
        return sum(
            len(obj.data.loops) - 2 * len(obj.data.polygons)
            for obj in objects
            if obj.type == "MESH"
        )


def add_local(context, library, path):
    path = Path(path)
    ext = path.suffix.lower()
    if not path.is_file():
        raise ValueError("所选文件不存在。")
    if ext in {".jpg", ".jpeg", ".png", ".webp"}:
        return add_image(library, path)
    if ext not in {".glb", ".fbx", ".gltf", ".obj", ".stl"}:
        raise ValueError("请选择 PNG、JPEG、WebP、GLB、glTF、FBX、OBJ 或 STL。")
    if not 0 < path.stat().st_size <= 150 * 1024**2:
        raise ValueError("模型须大于零且不超过 150 MB。")
    if ext == ".glb":
        return library.add(path, "model", triangles=glb_info(path))
    with imported_model(context, path) as added:
        for obj in added:
            obj.select_set(True)
        context.view_layer.objects.active = next(o for o in added if o.type == "MESH")
        with TemporaryDirectory(prefix="tripo-local-") as tmp:
            out = Path(tmp) / "asset.glb"
            count = export_selected(context, out)
            return library.add(out, "model", name=path.stem, triangles=count)
