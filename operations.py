# SPDX-FileCopyrightText: 2026 ACGGIT
# SPDX-FileCopyrightText: 2026 sunkanwei
# SPDX-License-Identifier: GPL-3.0-only
"""Tripo v3 operation contracts used by both the form and the worker."""

from __future__ import annotations

from datetime import date

H = "v3.1-20260211"
H30 = "v3.0-20250812"
H25 = "v2.5-20250123"
LEGACY_END = date(2026, 12, 1)
GEOMETRIC_SPLIT = "v1.0-20250506"
P = "P2-20260801"
VIEWS = ("front", "left", "back", "right")


def choice(key, label, *pairs):
    return dict(
        key=key, label=label, kind="select", options=dict(pairs), default=pairs[0][0]
    )


def field(key, label, kind, default=None, **limits):
    return dict(key=key, label=label, kind=kind, default=default, **limits)


MODEL = choice(
    "model",
    "AI 模型",
    (H, "H3.1 – 最高质量"),
    (H30, "H3.0 – 快速且均衡"),
    (H25, "H2.5 – 经典版本"),
    (P, "P2 – 智能网格"),
)
IMAGE_MODEL = choice(
    "model",
    "图像模型",
    ("seedream_v5", "Seedream 5"),
    ("seedream_v4", "Seedream 4"),
    ("banana", "Nano Banana"),
    ("banana2", "Nano Banana 2"),
    ("banana_pro", "Nano Banana Pro"),
    ("chat_image_2", "GPT Image 2"),
    ("chat_image_2.5_flare", "GPT Image 2.5 · 速度"),
    ("chat_image_2.5_sunburst", "GPT Image 2.5 · 精修"),
)
PROMPT = field("prompt", "描述", "text", "", required=True)


def image_fields(*, reference):
    models = IMAGE_MODEL["options"].copy()
    if reference:
        del models["seedream_v4"]
    return [
        {**PROMPT, "maxLength": 10000},
        choice("model", "生成模型", *models.items()),
        choice(
            "ratio",
            "图片比例",
            *((r, r) for r in ("1:1", "16:9", "9:16", "4:3", "3:4")),
        ),
        field("four_k", "4K 分辨率", "bool", False),
        choice(
            "quality", "图像质量", ("low", "标准"), ("medium", "中等"), ("high", "高")
        ),
        choice("output_format", "首选图片格式", ("png", "PNG"), ("jpeg", "JPEG")),
        choice(
            "template",
            "创作模板",
            ("", "自由创作"),
            ("t_pose", "T 姿势"),
            ("character_completion", "角色补全"),
            ("figure", "全身人物"),
            ("variants", "设计变体"),
            ("3d_enhance", "3D 增强")
            if reference
            else ("asset_extraction", "提取主体"),
        ),
    ]


TEXTURE_SEED = field(
    "texture_seed", "纹理随机种子（可选）", "int", None, min=0, max=2147483647
)
ALIGNMENT = choice(
    "texture_alignment",
    "纹理对齐",
    ("original_image", "优先参考图"),
    ("geometry", "优先几何"),
)
PART_NAMES = field("parts", "部件名称（逗号分隔，留空为全部）", "text", "")
GEOMETRY = [
    MODEL,
    field("texture", "生成贴图", "bool", True),
    field("pbr", "PBR 材质", "bool", True),
    field("delight", "去光处理", "bool", False),
    choice(
        "texture_quality",
        "贴图精度",
        ("standard", "标准"),
        ("fast", "快速"),
        ("detailed", "高清"),
        ("extreme", "8K"),
    ),
    field("quad", "四边面网格", "bool", False),
    field("face_limit", "目标面数（留空为自动）", "int", None, min=1, max=2000000),
    field("generate_parts", "分部件生成", "bool", False),
    field("auto_size", "按真实尺寸生成", "bool", False),
    choice("geometry_quality", "几何精度", ("standard", "标准"), ("detailed", "超清")),
    field("smart_low_poly", "智能低模", "bool", False),
    field("model_seed", "模型随机种子（可选）", "int", None, min=0, max=2147483647),
    TEXTURE_SEED,
    field("export_uv", "生成 UV", "bool", True),
]
GRANULARITY = choice(
    "granularity",
    "拆分精细度",
    ("medium", "标准"),
    ("coarse", "粗略"),
    ("fine", "精细"),
)
RIGS = choice(
    "rig_type",
    "骨骼类型",
    ("biped", "人形"),
    ("quadruped", "四足"),
    ("avian", "鸟类"),
    ("hexapod", "六足"),
    ("octopod", "八足"),
    ("serpentine", "蛇形"),
    ("aquatic", "水生"),
    ("others", "其他骨架"),
)
ANIMATION = choice(
    "animation",
    "动作",
    ("preset:walk", "行走"),
    ("preset:idle", "待机"),
    ("preset:run", "奔跑"),
    ("preset:jump", "跳跃"),
    ("preset:dive", "潜水"),
    ("preset:climb", "攀爬"),
    ("preset:slash", "挥砍"),
    ("preset:shoot", "射击"),
    ("preset:hurt", "受击"),
    ("preset:fall", "倒下"),
    ("preset:turn", "转身"),
    ("preset:quadruped:walk", "四足行走"),
    ("preset:hexapod:walk", "六足行走"),
    ("preset:octopod:walk", "八足行走"),
    ("preset:serpentine:march", "蛇形前进"),
    ("preset:aquatic:march", "水生前进"),
)


def animation_presets(rig):
    return [
        preset
        for preset in ANIMATION["options"]
        if not rig
        or (preset.split(":")[1] if preset.count(":") == 2 else "biped") == rig
    ]


def op(group, label, path, source, fields=(), cost=None):
    return dict(
        group=group,
        label=label,
        path=path,
        source=source,
        fields=list(fields),
        cost=cost,
    )


OPS = {
    "image3d": op(
        "模型",
        "图片生成模型",
        "/generation/image-to-model",
        "image",
        [*GEOMETRY, field("enable_image_autofix", "AI补全&3D增强", "bool", False)],
    ),
    "text3d": op(
        "模型",
        "文字生成模型",
        "/generation/text-to-model",
        "none",
        [PROMPT, field("negative_prompt", "排除的内容（可选）", "text", ""), *GEOMETRY],
    ),
    "views3d": op(
        "模型", "多视图生成模型", "/generation/multiview-to-model", "views", GEOMETRY
    ),
    "draw": op(
        "图片",
        "文字生成图片",
        "/generation/text-to-image",
        "none",
        image_fields(reference=False),
    ),
    "edit": op(
        "图片",
        "编辑图片",
        "/generation/image-to-image",
        "image",
        image_fields(reference=True),
    ),
    "views": op(
        "图片", "生成多视图", "/generation/image-to-multiview", "image", cost=10
    ),
    "editviews": op(
        "图片",
        "编辑多视图",
        "/generation/edit-multiview",
        "views_task",
        [
            choice("view", "编辑视角", *zip(VIEWS, ("正面", "左侧", "背面", "右侧"))),
            PROMPT,
        ],
        5,
    ),
    "segment": op(
        "部件拆分",
        "拆分模型",
        "/mesh/segment",
        "model",
        [
            choice(
                "model",
                "拆分方式",
                (GEOMETRIC_SPLIT, "几何拆分"),
                ("v2.0-20260430", "语义拆分"),
            ),
            choice(
                "segmentation_granularity",
                "语义拆分粒度",
                ("balanced", "均衡"),
                ("simple", "简略"),
                ("detailed", "详细"),
            ),
            field("split_by_connectivity", "按连通区域拆分", "bool", True),
        ],
        40,
    ),
    "smartmodel": op(
        "部件拆分",
        "智能拆分模型",
        "/mesh/smartsegment",
        "model",
        [GRANULARITY, field("hint", "部件提示（可选）", "text", "")],
        55,
    ),
    "smartimage": op(
        "部件拆分",
        "从图片智能拆分",
        "/mesh/smartsegment",
        "image",
        [GRANULARITY, field("hint", "部件提示（可选）", "text", "")],
        85,
    ),
    "complete": op(
        "部件拆分",
        "部件补全",
        "/mesh/complete",
        "segment_task",
        [
            choice(
                "completion_mode",
                "补全方式",
                ("ai_completion", "AI 补全"),
                ("quick_cap", "快速封口"),
            ),
            PART_NAMES,
        ],
    ),
    "retopo": op(
        "重拓扑",
        "重拓扑",
        "/mesh/decimate",
        "model",
        [
            choice(
                "model",
                "重拓扑算法",
                ("v3.0", "新一代重拓扑"),
                ("v2.0", "智能低模"),
                ("v1.0", "基础减面"),
            ),
            field("face_limit", "目标面数", "int", 5000, min=1, max=2000000),
            field("quad", "四边面网格", "bool", False),
            field("smart_uv", "同时展开 UV", "bool", False),
            field("bake", "烘焙贴图", "bool", True),
            PART_NAMES,
        ],
    ),
    "uv": op(
        "智能 UV",
        "智能 UV",
        "/mesh/uv",
        "model",
        [field("bake", "保留贴图和骨骼映射", "bool", True)],
        20,
    ),
    "texture": op(
        "纹理生成",
        "生成纹理",
        "/models/texture",
        "model",
        [
            field("description", "自定义你的贴图风格", "text", ""),
            field("delight", "去光处理", "bool", False),
            choice(
                "texture_quality",
                "贴图精度",
                ("standard", "标准"),
                ("fast", "快速"),
                ("detailed", "高清"),
                ("extreme", "8K"),
            ),
            GEOMETRY[2],
            ALIGNMENT,
            TEXTURE_SEED,
            PART_NAMES,
            field("bake", "烘焙材质", "bool", True),
        ],
    ),
    "check": op("绑定", "绑定检查", "/animations/rig-check", "model", cost=0),
    "rig": op(
        "绑定",
        "骨骼绑定",
        "/animations/rig",
        "model",
        [
            RIGS,
            choice(
                "spec",
                "人形骨骼规范",
                ("tripo", "Tripo"),
                ("mixamo", "Mixamo"),
                ("actorcore", "ActorCore"),
                ("unity", "Unity"),
                ("unreal", "Unreal"),
                ("vrm", "VRM"),
            ),
        ],
        25,
    ),
    "animate": op(
        "绑定",
        "应用动画",
        "/animations/retarget",
        "rig_task",
        [ANIMATION, field("animate_in_place", "原地播放", "bool", False)],
        10,
    ),
}
TASK_SOURCES = {
    "segment_task": {"segment", "smartmodel", "smartimage"},
    "views_task": {"views"},
    "rig_task": {"rig"},
}


def active_spec(code):
    spec = OPS[code]
    if date.today() < LEGACY_END or (spec["group"] != "模型" and code != "segment"):
        return spec
    retired = GEOMETRIC_SPLIT if code == "segment" else H25
    fields = list(spec["fields"])
    model = next(i for i, f in enumerate(fields) if f["key"] == "model")
    options = {k: v for k, v in fields[model]["options"].items() if k != retired}
    fields[model] = {
        **fields[model],
        "options": options,
        "default": next(iter(options)),
    }
    return {**spec, "fields": fields}


def parameters(code, values, *, for_quote=False):
    spec = active_spec(code)
    args = {}
    for item in spec["fields"]:
        key = item["key"]
        value = values.get(key, item["default"])
        if item["kind"] == "int":
            if value in ("", None) and item["default"] is None:
                continue
            if type(value) is not int or not item["min"] <= value <= item["max"]:
                raise ValueError(f"请检查{item['label']}。")
        elif item["kind"] == "select":
            if value not in item["options"]:
                if key == "model" and value in (H25, GEOMETRIC_SPLIT):
                    raise ValueError(
                        "所选旧型号已停止服务，请重开工作台并选择可用型号。"
                    )
                raise ValueError(f"请选择有效的{item['label']}。")
        elif item["kind"] == "bool":
            if type(value) is not bool:
                raise ValueError("无效的开关设置。")
        else:
            limit = item.get("maxLength", 1024)
            if not isinstance(value, str) or len(value) > limit:
                raise ValueError(f"描述限 {limit} 个字符。")
            value = value.strip()
            if item.get("required") and not value:
                if (
                    key == "prompt"
                    and code in {"draw", "edit"}
                    and (for_quote or (code == "edit" and values.get("template")))
                ):
                    continue
                raise ValueError(f"请填写{item['label']}。")
        args[key] = value

    if code in {"draw", "edit"}:
        model = args["model"]
        ratio = args.pop("ratio")
        four_k = args.pop("four_k")
        if four_k and model not in {"banana2", "banana_pro"}:
            raise ValueError("4K 分辨率适用于 Nano Banana 2 和 Nano Banana Pro。")
        if model == "banana":
            args["size"] = {
                "1:1": "1024x1024",
                "16:9": "1344x768",
                "9:16": "768x1344",
                "4:3": "1184x864",
                "3:4": "864x1184",
            }[ratio]
        elif model in {"banana2", "banana_pro"}:
            args["size"] = "4K" if four_k else "2K"
            args["aspect_ratio"] = ratio
        elif ratio != "1:1":
            wide, tall = (2816, 1584) if model.startswith("seedream") else (2048, 1152)
            landscape = (2432, 1824) if model.startswith("seedream") else (2048, 1536)
            width, height = {
                "16:9": (wide, tall),
                "9:16": (tall, wide),
                "4:3": landscape,
                "3:4": landscape[::-1],
            }[ratio]
            args["size"] = f"{width}x{height}"
        if not model.startswith("chat_image"):
            args.pop("quality")
        if not args["template"]:
            args.pop("template")
    if code in {"image3d", "text3d", "views3d"}:
        model = args["model"]
        if model == H25:
            for key in (
                "texture_quality",
                "geometry_quality",
                "auto_size",
                "quad",
                "smart_low_poly",
                "generate_parts",
            ):
                args.pop(key)
        quad = args.get("quad", False)
        parts = args.pop("generate_parts", False)
        low_poly = args.pop("smart_low_poly", False)
        if model == P:
            args.pop("geometry_quality")
        elif low_poly:
            args["smart_low_poly"] = True
        if parts and (model not in {H, H30} or args["texture"] or quad or low_poly):
            raise ValueError(
                "分部件生成仅适用于高精度模型，请关闭贴图、智能低模及四边面。"
            )
        if parts:
            args["generate_parts"] = True
        if not args.get("enable_image_autofix"):
            args.pop("enable_image_autofix", None)
        if not args["texture"] or model == H25 or not args["delight"]:
            args.pop("delight")
        if not args["texture"]:
            args.update(pbr=False)
            args.pop("texture_quality", None)
            args.pop("texture_seed", None)
        elif args.get("texture_quality") == "fast" or args.get("delight"):
            args["texture_version"] = "v3.5-20260815"
            args.setdefault("delight", False)
        if args.get("negative_prompt") == "":
            args.pop("negative_prompt")
        faces = args.get("face_limit")
        if faces:
            lo, hi = 1, {H: 1500000, H30: 1000000, H25: 500000, P: 50000}[model]
            if model == P:
                lo = 48
            if quad:
                hi = 25000 if model == P else 150000
            if args.get("geometry_quality") == "detailed" and not quad:
                hi = 2000000
            if args.get("smart_low_poly"):
                lo, hi = 500, (10000 if quad else 20000)
            if not lo <= faces <= hi:
                raise ValueError(f"当前模式的面数范围为 {lo} 至 {hi}。")
    if code == "texture":
        description = args.pop("description")
        if description:
            args["texture_prompt"] = {"text": description}
        if args["texture_quality"] == "fast" or args["delight"]:
            args["model"] = "v3.5-20260815"
    elif code == "retopo":
        legacy = args["model"] == "v1.0"
        lo = 1 if legacy else 500
        hi = (
            (150000 if args["quad"] else 2000000)
            if legacy
            else (10000 if args["quad"] else 20000)
        )
        if not lo <= args["face_limit"] <= hi:
            raise ValueError(f"此重拓扑设置的面数范围为 {lo} 至 {hi}。")
        if args["model"] != "v3.0":
            args.pop("smart_uv")
        if args["model"] == "v1.0":
            args.pop("parts")
            args.pop("bake")
    elif code in {"smartmodel", "smartimage"}:
        if not args["hint"]:
            args.pop("hint")
        args["seg_type"] = "model" if code == "smartmodel" else "image"
        if code == "smartmodel":
            args["transform"] = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
    elif code == "segment" and args["model"] == "v1.0-20250506":
        args.pop("segmentation_granularity")
        args.pop("split_by_connectivity")
    if "parts" in args:
        parts = [
            part.strip()
            for part in args.pop("parts").replace("，", ",").split(",")
            if part.strip()
        ]
        if parts:
            args["part_names"] = parts
    elif code == "editviews":
        args = {"prompts": [{"view": args["view"], "prompt": args["prompt"]}]}
    elif code == "rig":
        args["model"] = (
            "v3.0-20260909"
            if args["rig_type"] in {"biped", "others"}
            else "v2.5-20260210"
        )
        if args["rig_type"] != "biped":
            args.pop("spec")
        args["out_format"] = "glb"
    return args


def estimate(code, args):
    if code in {"image3d", "text3d", "views3d"}:
        base = 100 if args["model"] == P else (10 if code == "text3d" else 20)
        return (
            base
            + 10 * args["texture"]
            + 5 * (args["model"] != P and args.get("quad", False))
            + 20 * bool(args.get("generate_parts"))
            + 20 * (args.get("geometry_quality") == "detailed")
            + 10 * bool(args.get("smart_low_poly"))
            + {"detailed": 10, "extreme": 20}.get(args.get("texture_quality"), 0)
        )
    if code in {"draw", "edit"}:
        if args["model"] == "banana" or args["model"].startswith("seedream"):
            return 5
        if args.get("quality") == "high":
            return 25
        base = 15 if args["model"] == "banana_pro" else 10
        return base + (5 if args.get("size") == "4K" else 0)
    if code == "texture":
        return {"standard": 10, "fast": 10, "detailed": 20, "extreme": 30}[
            args["texture_quality"]
        ]
    if code == "complete":
        return 50 if args["completion_mode"] == "ai_completion" else 30
    if code == "retopo":
        if args["model"] != "v3.0":
            return 30 if args["model"] == "v2.0" else 10
        return 40 if args["quad"] else 35
    return OPS[code]["cost"]
