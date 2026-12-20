# SPDX-FileCopyrightText: 2026 ACGGIT
# SPDX-FileCopyrightText: 2026 sunkanwei
# SPDX-License-Identifier: GPL-3.0-only
"""Cooperate with a Studio the user has already opened in this viewport."""

import sys

import bpy


def _studio_package(context):
    for addon in context.preferences.addons:
        if (
            getattr(sys.modules.get(addon.module), "bl_info", {}).get("name")
            == "InfHeartOS"
        ):
            return addon.module
    return None


def visible_studio(context):
    package = _studio_package(context)
    module = sys.modules.get(f"{package}.src.studio.panels.app") if package else None
    studio = getattr(module, "AIStudio", None)
    app = studio.resolve_for_context(context) if studio else None
    if app and app.interface_visible and not app.is_closed() and not app.should_exit():
        return app
    return None


def studio_controls_visible(context):
    tool = context.workspace.tools.from_space_view3d_mode("OBJECT", create=False)
    if not tool or tool.idname not in {"bas.transform_pro", "bas.place_tool"}:
        return False
    # Ask the registered groups whether they own this selection in this view.
    for name in ("BAS_GZG_stretch", "BAS_GZG_board_stretch"):
        group = bpy.types.GizmoGroup.bl_rna_get_subclass_py(name)
        if group and group.poll(context):
            return True
    return False


def studio_blocks(app, event):
    return app and (
        app.asset_drag.payload is not None
        or app.overlay_manager.native_popup_active
        or app.prompt_drag.dragging
        or app.action_cards.owns_pointer
        or app.ui_surface_hit_test(event)
    )


def studio_landing(app, context, ray):
    if not app:
        return None
    module = sys.modules.get(
        f"{type(app).__module__.split('.src.studio.')[0]}.src.studio.gui.scene_drop_placement"
    )
    if not module:
        return None
    hit, point, normal, obj, fallback = ray
    return module.scene_drop_placement_from_ray(
        context, hit, point, normal, fallback, target=obj, media_kind="model"
    ), module.BOARD_CLEARANCE
