// SPDX-FileCopyrightText: 2026 ACGGIT
// SPDX-FileCopyrightText: 2026 sunkanwei
// SPDX-License-Identifier: GPL-3.0-only
"use strict";
const $ = (id) => document.getElementById(id);
const GROUPS = [
  "图片",
  "模型",
  "部件拆分",
  "重拓扑",
  "智能 UV",
  "纹理生成",
  "绑定",
];
const VIEW = { front: "前", left: "左侧", right: "右侧", back: "后" };
const KIND = {
  model: "模型",
  image: "图片",
  views: "多视图",
  report: "检查结果",
  task: "任务",
};
const STATUS = {
  ready: "已保存",
  checking: "绑定检查中",
  preparing: "准备素材",
  sending: "正在提交",
  queued: "排队中",
  running: "处理中",
  downloading: "正在保存",
  paused: "接收中断",
  upload_paused: "准备素材中断",
  unknown: "提交待核对",
  failed: "失败",
};
const TITLES = {
  模型: "生成模型",
  图片: "生成图片",
  部件拆分: "智能拆分",
  绑定: "3D 绑定",
};
const OP_TITLES = {
  complete: "部件补全",
  animate: "动画",
  views: "生成多视图",
  editviews: "编辑多视图",
};
const TASK_INPUTS = {
  segment_task: ["segment", "smartmodel", "smartimage"],
  rig_task: ["rig"],
  views_task: ["views"],
};
const FIRST_OP = {
  图片: "draw",
  模型: "image3d",
  部件拆分: "segment",
  重拓扑: "retopo",
  "智能 UV": "uv",
  纹理生成: "texture",
  绑定: "rig",
};
function el(tag, attrs = {}, content) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") n.className = v;
    else if (k === "on") n.addEventListener("click", v);
    else n[k] = v;
  }
  if (content !== undefined) n.textContent = content;
  return n;
}
function button(label, on, cls = "") {
  return el("button", { class: cls, on }, label);
}
const ui = window.acquireNexusWebUI();
async function call(cmd, more = {}) {
  const r = await ui.action.call("plugin.nexus_tripo.studio", { cmd, ...more });
  if (!r.ok) throw Error(r.error || "操作失败");
  return r.data;
}
async function readBridge(read) {
  for (let attempt = 0; ; attempt++) {
    try {
      return await read();
    } catch (error) {
      if (error.code !== "rate_limited" || attempt >= 2) throw error;
      await new Promise((resolve) => setTimeout(resolve, 1100));
    }
  }
}
function notice(value = "") {
  $("notice").textContent = value;
}
function act(fn) {
  return async () => {
    try {
      notice();
      await fn();
    } catch (e) {
      notice(e.message || String(e));
    }
  };
}
let ops = {},
  code = "image3d",
  values = {},
  records = [],
  selected = "",
  filter = "all",
  tab = "assets",
  managing = false;
let activeModel;
let lastHighModel;
let modelInput = { main: "", scene: false };
let imageReference = "";
let imageDrop = null;
let automaticSplit = false;
let current = {},
  latest = null,
  sceneMode = false,
  sources = {},
  pending = null,
  busy = false,
  syncInFlight = null,
  syncPending = false;
const IMAGE_SHARED_KEYS = [
  "prompt",
  "model",
  "ratio",
  "four_k",
  "quality",
  "output_format",
  "template",
  "_imageExtra",
];
let price = null,
  quoteVersion = 0,
  quoteIssue = "";
const thumbs = new Map();
let thumbnailQueue = Promise.resolve();
function item(id) {
  return records.find((a) => a.id === id);
}
function ready(kind) {
  return records.filter(
    (a) => a.kind === kind && a.status === "ready" && !a.archived,
  );
}
function imageComposer(op) {
  return op === "draw" || op === "edit";
}
function usable(a) {
  return a?.status === "ready" && !a.archived;
}
function canUseTask(op, a) {
  return (
    usable(a) && !!a.task && a.current_account !== false &&
    (op !== "animate" || Boolean(a.animations?.length)) &&
    (op !== "complete" || a.can_complete !== false) &&
    TASK_INPUTS[ops[op].source]?.includes(a.operation)
  );
}
function hasModel() {
  return sceneMode
    ? Boolean(current.scene)
    : usable(item(sources.main)) && item(sources.main).kind === "model";
}
function splitOperation(a) {
  return automaticSplit || (a?.model_format && a.model_format !== "GLB")
    ? "segment"
    : "smartmodel";
}
function needsModel() {
  return ops[code].source === "model" && !hasModel();
}
function waitingForSource() {
  if (TASK_INPUTS[ops[code].source])
    return !canUseTask(code, item(sources.main));
  if (code === "smartimage" || code === "views")
    return !usable(item(sources.main));
  return needsModel();
}
function formValues() {
  const saved = values[code] || {};
  const geometry = ops[code].group === "模型";
  const model =
    activeModel || ops.image3d.fields.find((f) => f.key === "model").default;
  const shared = geometry ? modelProfile(model) : {};
  const result = Object.fromEntries(
    ops[code].fields.map((f) => [
      f.key,
      geometry && f.key === "model"
        ? model
        : Object.hasOwn(shared, f.key)
          ? shared[f.key]
          : Object.hasOwn(saved, f.key)
            ? saved[f.key]
            : f.default,
    ]),
  );
  if (code === "animate") {
    const allowed = item(sources.main)?.animations;
    if (allowed?.length && !allowed.includes(result.animation))
      result.animation = allowed[0];
  }
  return result;
}
async function preview(asset, n) {
  if (
    !asset ||
    !(
      asset.slots.includes("preview") ||
      asset.kind === "image" ||
      asset.kind === "views"
    )
  )
    return;
  let entry = thumbs.get(asset.id);
  if (!entry || entry.expires <= Date.now()) {
    entry = { expires: Infinity, waiting: new Set() };
    entry.promise = thumbnailQueue.then(async () => {
      const visible = [...entry.waiting].some((node) => node.isConnected);
      delete entry.waiting;
      if (!visible) {
        thumbs.delete(asset.id);
        return null;
      }
      const ref = await readBridge(() => call("preview", { id: asset.id }));
      if (!ref) return null;
      const ticket = await readBridge(() => ui.resource.url(ref));
      entry.expires = ticket.expiresAtUnix * 1000;
      return ticket.url;
    });
    thumbnailQueue = entry.promise.catch(() => {});
    thumbs.set(asset.id, entry);
  }
  entry.waiting?.add(n);
  function unavailable() {
    if (thumbs.get(asset.id) === entry) thumbs.delete(asset.id);
    if (n.isConnected) n.append(el("small", {}, "预览暂不可用"));
  }
  try {
    const url = await entry.promise;
    if (url && n.isConnected) {
      const im = el("img", { src: url, alt: asset.name, draggable: false });
      im.addEventListener("error", unavailable, { once: true });
      n.prepend(im);
    }
  } catch {
    unavailable();
  }
}
function switchOp(to, input) {
  if (!ops[to]) return;
  const previousCode = code;
  const imageExtra = $("settings")?.querySelector?.(".image-extra");
  imageDrop = null;
  if (typeof closeInspector === "function") closeInspector();
  values[previousCode] ??= {};
  if (imageExtra && imageComposer(previousCode))
    values[previousCode]._imageExtra = imageExtra.open;
  values[previousCode]._sources = { ...sources };
  code = to;
  values[code] ??= {};
  if (
    imageComposer(previousCode) &&
    imageComposer(code) &&
    previousCode !== code
  ) {
    for (const key of IMAGE_SHARED_KEYS) {
      if (Object.hasOwn(values[previousCode], key))
        values[code][key] = values[previousCode][key];
    }
  }
  sources = { ...(input || values[code]._sources) };
  sceneMode = false;
  if (ops[code].source === "model") {
    if (input) modelInput = { main: input.main || "", scene: false };
    sources.main = modelInput.main;
    sceneMode = modelInput.scene;
  }
  notice();
  if (imageComposer(code)) {
    const changed = [];
    for (const key of ["model", "template"]) {
      const f = ops[code].fields.find((field) => field.key === key);
      const previous = values[code][key];
      if (f && previous && !Object.hasOwn(f.options, previous)) {
        values[code][key] = f.default;
        changed.push(f.label + "已切换为「" + f.options[f.default] + "」");
      }
    }
    if (!["banana2", "banana_pro"].includes(values[code].model))
      values[code].four_k = false;
    if (changed.length) notice(changed.join("，") + "。");
    imageReference = code === "edit" ? sources.main || "" : "";
    sources = imageReference ? { main: imageReference } : {};
  }
  renderForm();
  renderNav();
  if (tab === "props") properties();
  $("form-scroll").scrollTop = 0;
}
function renderNav() {
  const nav = $("rail");
  nav.replaceChildren();
  for (const group of GROUPS) {
    const active = ops[code].group === group;
    const b = button(
      "",
      () => {
        if (group === "图片" && usable(item(imageReference)))
          switchOp("edit", { main: imageReference });
        else if (group === "部件拆分")
          switchOp(splitOperation(item(modelInput.main)));
        else switchOp(FIRST_OP[group]);
        if (
          needsModel() &&
          !compactView.matches &&
          !$("right").hidden &&
          tab !== "assets"
        )
          showTab("assets");
      },
      active ? "chosen" : "",
    );
    b.setAttribute("aria-pressed", String(active));
    b.append(icon(group, 16), el("span", {}, group));
    if (
      group === "图片" &&
      ops.draw?.fields.find((f) => f.key === "model")?.options?.[
        "chat_image_2.5_flare"
      ]
    )
      b.append(el("small", { class: "model-tag" }, "GPT Image 2.5"));
    nav.append(b);
  }
  $("title-icon").replaceChildren(icon(ops[code].group, 17));
  $("editor-title").textContent =
    OP_TITLES[code] || TITLES[ops[code].group] || ops[code].group;
}
function renderForm() {
  closeChoices();
  const spec = ops[code],
    v = formValues(),
    family = $("family"),
    modes = $("modes");
  const geometry = spec.group === "模型";
  const modelField = spec.fields.find((f) => f.key === "model");
  const highPrecision = geometry && !v.model.startsWith("P");
  const changeModel = (key) => {
    closeInspector();
    activeModel = key;
    if (!key.startsWith("P")) lastHighModel = key;
    renderForm();
  };
  family.hidden = !geometry;
  family.replaceChildren();
  modes.replaceChildren();
  $("composer").classList.toggle("model-composer", geometry);
  let modelOptions;
  if (geometry) {
    modelOptions = Object.entries(modelField.options).sort(([a], [b]) =>
      b.localeCompare(a),
    );
    const smart = modelOptions.find(([key]) => key.startsWith("P"))[0];
    const high = modelOptions.some(([key]) => key === lastHighModel)
      ? lastHighModel
      : modelField.default;
    for (const [key, label, chosen] of [
      [high, "高精度模型", highPrecision],
      [smart, "智能网格", !highPrecision],
    ]) {
      const b = button(
        label,
        () => {
          if (!chosen) changeModel(key);
        },
        chosen ? "chosen" : "",
      );
      if (key.startsWith("P")) b.append(icon("bolt", 12));
      b.setAttribute("aria-pressed", String(chosen));
      family.append(b);
    }
    for (const [op, glyph, label] of [
      ["image3d", "图片", "图片生成模型"],
      ["views3d", "cube", "多视图生成模型"],
      ["text3d", "pen", "文字生成模型"],
    ]) {
      const chosen = code === op;
      const b = button("", () => switchOp(op), chosen ? "chosen" : "");
      b.title = label;
      b.setAttribute("aria-label", label);
      b.setAttribute("aria-pressed", String(chosen));
      b.append(icon(glyph, 15));
      modes.append(b);
    }
  }
  const composer = imageComposer(code);
  $("left").classList.toggle("image-page", composer);
  $("composer").classList.toggle("image-composer", composer);
  $("image-prompt").replaceChildren();
  $("image-cost").hidden = !composer;
  if (composer)
    imagePrompt(
      v,
      spec.fields.find((f) => f.key === "prompt").maxLength || 1024,
    );
  $("source").replaceChildren();
  renderSource();
  const holder = $("settings");
  const imageExtra = holder.querySelector?.(".image-extra");
  if (imageExtra && imageComposer(code))
    values[code]._imageExtra = imageExtra.open;
  holder.replaceChildren();
  const waiting = waitingForSource();
  $("submit").hidden = waiting;
  if (waiting) {
    refreshQuote();
    return;
  }
  if (geometry) {
    renderModelSettings(holder, v, modelOptions, changeModel);
  }
  if (composer) {
    imageSettings(holder, spec.fields, v);
    refreshQuote();
    return;
  }
  let fields = spec.fields;
  if (code === "retopo") {
    fields = ["quad", "model", "face_limit", "smart_uv", "bake", "parts"].map(
      (key) => spec.fields.find((f) => f.key === key),
    );
  }
  if (code === "segment" || code === "smartmodel") {
    const format = item(sources.main)?.model_format;
    if (sceneMode || !format || format === "GLB")
      holder.append(
        optionChips(
          "拆分模式",
          [
            [false, "自定义"],
            [true, "自动"],
          ],
          code === "segment",
          (automatic) => {
            automaticSplit = automatic;
            switchOp(automatic ? "segment" : "smartmodel");
          },
        ),
      );
    if (code === "smartmodel")
      fields = ["hint", "granularity"].map((key) =>
        spec.fields.find((f) => f.key === key),
      );
    else
      fields = [
        "segmentation_granularity",
        "model",
        "split_by_connectivity",
      ].map((key) => spec.fields.find((f) => f.key === key));
  }
  for (const f of geometry ? [] : fields) {
    if (code === "animate" && f.key === "animation") {
      const options = Object.fromEntries(
        item(sources.main).animations.map((key) => [key, f.options[key]]),
      );
      holder.append(fieldControl({ ...f, options }, v));
      continue;
    }
    if (
      code === "segment" &&
      v.model === "v1.0-20250506" &&
      ["segmentation_granularity", "split_by_connectivity"].includes(f.key)
    )
      continue;
    if (code === "smartmodel" && f.key === "hint") {
      holder.append(fieldControl({ ...f, label: "按部件（可选）" }, v));
      continue;
    }
    if (code === "segment" && f.key === "segmentation_granularity") {
      holder.append(
        el("h2", {}, "拆分精度"),
        optionChips(
          "拆分精度",
          [
            ["simple", "粗略"],
            ["balanced", "标准"],
            ["detailed", "精细"],
          ],
          v[f.key],
          (value) => {
            values.segment[f.key] = value;
            renderForm();
          },
        ),
      );
      continue;
    }
    if (code === "rig" && v.rig_type !== "biped" && f.key === "spec") continue;
    if (code === "rig" && f.key === "rig_type") {
      const human = v.rig_type === "biped";
      holder.append(
        el("h2", {}, "绑定类型"),
        optionChips(
          "绑定类型",
          [
            [true, "人形"],
            [false, "其他"],
          ],
          human,
          (biped) => {
            values.rig.rig_type = biped
              ? "biped"
              : values.rig._other || "quadruped";
            renderForm();
          },
        ),
      );
      if (!human) {
        const { biped, ...others } = f.options;
        holder.append(
          fieldControl({ ...f, options: others }, v, (type) => {
            values.rig._other = values.rig.rig_type = type;
            refreshQuote();
          }),
        );
      }
      continue;
    }
    if (code === "rig" && f.key === "spec") {
      holder.append(fieldControl({ ...f, label: "骨骼预设" }, v));
      continue;
    }
    if (
      code === "retopo" &&
      ((v.model !== "v3.0" && f.key === "smart_uv") ||
        (v.model === "v1.0" && ["bake", "parts"].includes(f.key)))
    )
      continue;
    if (code === "retopo" && f.key === "quad") {
      holder.append(
        el("h2", {}, "拓扑"),
        optionChips(
          "拓扑",
          [
            [true, "□  四边面"],
            [false, "△  三角面"],
          ],
          v.quad,
          (quad) => {
            values[code].quad = quad;
            clampRetopoFaceLimit();
            renderForm();
          },
        ),
      );
      continue;
    }
    if (code === "retopo" && f.key === "face_limit") {
      const bounds = retopoFaceBounds(v);
      holder.append(
        el("h2", {}, "面数控制"),
        faceControl(
          v,
          (face_limit) => {
            values[code].face_limit = face_limit;
            refreshQuote();
          },
          bounds,
          { optional: false },
        ),
      );
      continue;
    }
    if (code === "texture" && f.key === "texture_quality") {
      holder.append(
        el("h2", {}, "纹理分辨率"),
        optionChips(
          "纹理分辨率",
          [
            ["fast", "快速"],
            ["standard", "2K"],
            ["detailed", "4K"],
            ["extreme", "8K"],
          ],
          v.texture_quality,
          (texture_quality) => {
            values[code].texture_quality = texture_quality;
            renderForm();
          },
        ),
      );
      continue;
    }
    holder.append(fieldControl(f, v));
    if (code === "texture" && f.key === "description") {
      holder.append(
        assetSelect(
          ready("image"),
          sources.guide,
          (id) => {
            sources.guide = id;
          },
          "选择纹理参考图（可选）",
        ),
        button(
          "加入参考图片",
          act(() => pick("guide", true)),
        ),
      );
    }
  }
  if (code === "rig") {
    holder.append(
      button(
        "仅检查能否绑定（免费）",
        act(() => submitOperation("check")),
        "context-action",
      ),
    );
  }
  const input = sceneMode ? null : item(sources.main);
  if (
    spec.group === "部件拆分" &&
    spec.source === "model" &&
    canUseTask("complete", input)
  )
    holder.append(resultAction("部件补全", "complete", input));
  if (code === "rig" && canUseTask("animate", input))
    holder.append(resultAction("动画", "animate", input));
  refreshQuote();
}
function fieldControl(f, v, change) {
  const line = el("label", {
    class: "field" + (f.kind === "bool" ? " switch" : ""),
  });
  line.append(el("span", {}, f.label));
  let input;
  if (f.kind === "select") {
    input = choiceButton(
      "field-" + f.key,
      f.label,
      Object.entries(f.options).map(([value, label]) => ({ value, label })),
      v[f.key],
    );
  } else if (f.kind === "bool") {
    input = el("input", { type: "checkbox", checked: v[f.key] });
  } else if (f.kind === "int") {
    input = el("input", {
      type: "number",
      min: f.min,
      max: f.max,
      value: v[f.key] ?? "",
      placeholder: "自动",
    });
  } else {
    input = el("textarea", {
      value: v[f.key] || "",
      maxLength: 1024,
      placeholder:
        f.key === "description"
          ? "例如：磨砂陶瓷，细微的蓝色纹理"
          : "填写创作描述…",
    });
  }
  input.addEventListener("input", () => {
    const value =
      f.kind === "bool"
        ? input.checked
        : f.kind === "int"
          ? input.value
            ? Number(input.value)
            : null
          : input.value;
    if (change) {
      change(value);
      return;
    }
    values[code][f.key] = value;
    if (code === "retopo" && f.key === "model") clampRetopoFaceLimit();
    if (
      (["segment", "retopo"].includes(code) && f.key === "model") ||
      (code === "rig" && f.key === "rig_type")
    )
      renderForm();
    else refreshQuote();
  });
  line.append(input);
  return line;
}
function assetSelect(rows, val, change, placeholder, slot = placeholder) {
  const s = choiceButton(
    "asset-" + slot,
    placeholder,
    [
      { value: "", label: placeholder },
      ...rows.map((a) => ({ value: a.id, label: a.name })),
    ],
    val || "",
  );
  s.addEventListener("input", () => {
    change(s.value);
    renderForm();
  });
  return s;
}
function chooseModel(id, scene = false) {
  modelInput = { main: id, scene };
  sources.main = id;
  sceneMode = scene;
  if (code === "segment" || code === "smartmodel") {
    switchOp(splitOperation(item(id)));
    return;
  }
  notice();
  renderForm();
}
function resultAction(label, op, a) {
  return button(
    label,
    () => {
      switchOp(op, { main: a.id });
      openPanel("left");
    },
    "context-action",
  );
}
function retopoFaceBounds(v) {
  return v.model === "v1.0"
    ? [1, v.quad ? 150000 : 2000000]
    : [500, v.quad ? 10000 : 20000];
}
function clampRetopoFaceLimit() {
  const v = formValues();
  const [lo, hi] = retopoFaceBounds(v);
  const raw = v.face_limit;
  values.retopo ??= {};
  values.retopo.face_limit =
    typeof raw === "number" && Number.isFinite(raw)
      ? Math.max(lo, Math.min(hi, raw))
      : Math.max(lo, Math.min(hi, 5000));
}
async function pick(slot, images, models = false) {
  const request = crypto.randomUUID();
  if ((code === "image3d" || imageComposer(code)) && slot === "main" && imageDrop) {
    imageDrop = null;
    refreshQuote();
  }
  pending = { request, slot, code };
  try {
    await call("pick", { request, images, models });
  } catch (e) {
    pending = null;
    throw e;
  }
}
function renderSource() {
  const panel = $("source"),
    mode = ops[code].source;
  if (code === "text3d" && panel.querySelector?.(".field")) return;
  const owner = typeof choiceOwner !== "undefined" ? choiceOwner : null;
  if (owner && panel.contains(owner)) closeChoices();
  panel.replaceChildren();
  if (imageComposer(code)) {
    imageReferenceTools(panel);
    return;
  }
  if (mode === "none") {
    if (code === "text3d")
      panel.append(
        fieldControl(
          ops[code].fields.find((f) => f.key === "prompt"),
          formValues(),
        ),
      );
    return;
  }
  const b = el("div", { class: "source-box" });
  panel.append(b);
  const set = (id, slot = "main") => {
    if ((code === "image3d" || imageComposer(code)) && slot === "main")
      imageDrop = null;
    sources[slot] = id;
  };
  if (mode === "image") {
    const a = item(sources.main);
    const isModelInput = code === "image3d";
    if (a && isModelInput) {
      const image = el("div", { class: "selected-image" });
      preview(a, image);
      const remove = button(
        "",
        () => {
          imageDrop = null;
          delete sources.main;
          renderForm();
        },
        "remove-image",
      );
      remove.title = "移除输入图片";
      remove.setAttribute("aria-label", remove.title);
      remove.append(icon("trash", 16));
      image.append(remove);
      const actions = el("div", { class: "image-actions" });
      const edit = button("", () => switchOp("edit", { main: a.id }));
      edit.title = "编辑图片";
      edit.setAttribute("aria-label", edit.title);
      edit.append(icon("pen", 14));
      actions.append(
        edit,
        button("生成多视图", () => switchOp("views", { main: a.id })),
      );
      b.append(image, actions);
    } else {
      const tile = button(
        "",
        act(() => pick("main", true)),
        "input-tile",
      );
      tile.title = a ? "替换输入图片" : "选择本机图片";
      tile.append(
        icon("upload", 18),
        el("strong", {}, a ? a.name : "上传"),
        el("small", {}, "JPG,PNG,WEBP 图片大小 ≤ 20MB"),
      );
      if (a) preview(a, tile);
      b.append(tile);
      if (isModelInput) {
        const fromLibrary = assetSelect(
          ready("image"),
          "",
          (id) => set(id),
          "从资产库选择图片",
        );
        fromLibrary.className = "source-hint";
        fromLibrary.title = "从资产库选择图片";
        fromLibrary.setAttribute("aria-label", fromLibrary.title);
        fromLibrary.replaceChildren(icon("archive", 12));
        fromLibrary.disabled = !ready("image").length;
        const gen = button(
          "生成专业3D图像",
          () => switchOp("draw"),
          "reference-action",
        );
        gen.append(icon("chevron", 10));
        b.append(fromLibrary, gen);
      } else {
        b.append(
          assetSelect(
            ready("image"),
            sources.main,
            (id) => set(id),
            "选择已有图片",
          ),
        );
      }
    }
  } else if (mode === "model") {
    b.classList.add("model-source");
    const choose = button("右侧资产", () => showTab("assets"), "asset-link");
    if (!hasModel()) {
      const instruction = el("p", { class: "model-instruction" });
      instruction.append("从", choose, "中选择一个模型，或上传自己的模型。");
      const local = button(
        "上传 3D 模型",
        act(() => pick("main", false, true)),
        "model-upload",
      );
      b.append(icon(ops[code].group, 32), instruction, local);
      if (code === "uv")
        b.append(el("small", {}, "三角面 ≤ 80,000 / 四边面 ≤ 40,000"));
      if (sceneMode) b.append(el("p", {}, "请在 Blender 中选中要处理的模型。"));
      else
        b.append(
          button(
            "使用当前场景模型",
            () => chooseModel("", true),
            "context-action",
          ),
        );
      return;
    }
    const source = el("div", { class: "model-input" });
    const clear = button("×", () => chooseModel(""), "dismiss");
    clear.title = "移除输入模型";
    clear.setAttribute("aria-label", clear.title);
    source.append(
      icon("cube", 16),
      el("b", {}, sceneMode ? current.scene : item(sources.main).name),
      clear,
    );
    b.append(source);
    if (sceneMode)
      b.append(
        button(
          "将当前版本保存到资产库",
          act(async () => {
            selected = await call("snapshot");
            await sync();
            showTab("props");
          }),
          "context-action",
        ),
      );
  } else if (mode === "views") {
    b.append(
      assetSelect(
        ready("views"),
        sources.main,
        (id) => {
          sources = id ? { main: id } : {};
        },
        "使用四个视角的图片",
      ),
    );
    const views = item(sources.main);
    if (canUseTask("editviews", views))
      b.append(resultAction("编辑多视图", "editviews", views));
    if (!sources.main) {
      const grid = el("div", { class: "view-grid" });
      b.append(grid);
      for (const [slot, label] of Object.entries(VIEW)) {
        const wrap = el("div", { class: "view-slot" });
        const tile = button(
          label,
          act(() => pick(slot, true)),
          "view-tile",
        );
        if (sources[slot]) preview(item(sources[slot]), tile);
        wrap.append(tile);
        wrap.append(
          assetSelect(
            ready("image"),
            sources[slot],
            (id) => set(id, slot),
            "选择图片",
            slot,
          ),
        );
        grid.append(wrap);
      }
    }
  } else {
    b.append(
      assetSelect(
        records.filter((a) => canUseTask(code, a)),
        sources.main,
        (id) => set(id),
        "选择前一步的结果",
      ),
    );
  }
}
async function refreshQuote() {
  const n = ++quoteVersion;
  const submit = $("submit");
  submit.disabled = true;
  if (submit.hidden) {
    if ($("notice").textContent === quoteIssue) notice();
    quoteIssue = "";
    return;
  }
  const action =
    {
      draw: "生成图片",
      edit: "生成图片",
      segment: "开始拆分",
      smartmodel: "开始拆分",
      uv: "展开 UV",
      rig: "自动绑定",
    }[code] || (ops[code].group === "模型" ? "生成" : ops[code].label);
  if (submit.dataset.operation !== code) {
    submit.dataset.operation = code;
    submit.replaceChildren(el("span", {}, action));
    submit.setAttribute("aria-label", action);
    submit.title = "";
    $("image-cost").replaceChildren();
  }
  const mode = ops[code].source;
  const input = item(sources.main);
  const v = formValues();
  const composer = imageComposer(code);
  const missingText =
    !(code === "edit" && v.template) &&
    ops[code].fields.some((f) => f.required && !v[f.key]?.trim());
  const missingInput =
    (mode === "image" && !usable(input)) ||
    (mode === "views" &&
      (sources.main
        ? !usable(input)
        : !usable(item(sources.front)) ||
          !["left", "right", "back"].some((k) => usable(item(sources[k]))))) ||
    (TASK_INPUTS[mode] && !canUseTask(code, input)) ||
    (code === "texture" &&
      !v.description.trim() &&
      !usable(item(sources.guide)));
  let issue = "";
  try {
    const value =
      missingText && !composer
        ? undefined
        : await readBridge(() => call("quote", { op: code, values: v }));
    if (n !== quoteVersion) return;
    price = value;
  } catch (e) {
    if (n !== quoteVersion) return;
    price = undefined;
    issue = e.message || "请检查生成设置。";
  }
  if (issue || $("notice").textContent === quoteIssue) notice(issue);
  quoteIssue = issue;
  submit.disabled =
    busy || Boolean(imageDrop) || price === undefined || missingText || Boolean(missingInput);
  $("image-cost").replaceChildren();
  submit.replaceChildren(el("span", {}, action));
  if (typeof price === "number") {
    const coin = el("span", { class: "coin" });
    coin.append(icon("bolt", 10));
    const fee = composer ? $("image-cost") : submit;
    fee.append(coin, el("span", {}, price === 0 ? "免费" : String(price)));
    submit.title = "预计使用 " + price + " API 积分";
    submit.setAttribute("aria-label", action + "，" + submit.title);
  } else {
    submit.title = issue || "以官方计价为准";
    submit.setAttribute("aria-label", action);
  }
}
function showTab(next) {
  openPanel("right");
  tab = next;
  $("assets-tab").classList.toggle("active", tab === "assets");
  $("props-tab").classList.toggle("active", tab === "props");
  $("asset-view").hidden = tab !== "assets";
  $("properties").hidden = tab !== "props";
  if (tab === "props") properties();
}
function operationForAsset(a) {
  if (!usable(a)) return null;
  const spec = ops[code];
  if (spec.group === "部件拆分" && a.kind === "image") return "smartimage";
  if (spec.group === "图片" && a.kind === "image")
    return code === "views" ? "views" : "edit";
  if (a.kind === "model" && spec.group === "部件拆分")
    return canUseTask("complete", a) && code === "complete"
      ? "complete"
      : splitOperation(a);
  if (a.kind === "model" && spec.group === "绑定")
    return code === "animate" && canUseTask("animate", a) ? "animate" : "rig";
  if (canUseTask(code, a)) return code;
  return spec.source === a.kind ? code : null;
}
function selectCard(a) {
  selected = a.id;
  if (managing) {
    cards();
    showTab("props");
    return;
  }
  if (usable(a) && a.kind === "model")
    modelInput = { main: a.id, scene: false };
  const op = operationForAsset(a);
  if (op)
    switchOp(op, {
      ...(op === "texture" && code === op ? sources : {}),
      main: a.id,
    });
  cards();
  if (!op) showTab("props");
  else if (compactView.matches) openPanel("left");
}
const cardList = $("cards");
let cardPress = null, suppressPointer = null, refreshAfterPress = false;

let warmTimer;
cardList.addEventListener("pointerover", (event) => {
  const tile = event.target.closest("[data-drag-asset][data-kind=model]");
  if (!tile || event.pointerType !== "mouse" || tile.contains(event.relatedTarget)) return;
  clearTimeout(warmTimer);
  warmTimer = setTimeout(() => {
    if (!cardPress && !managing && tile.isConnected && tile.matches(":hover"))
      call("drag_prepare", { id: tile.dataset.dragAsset }).catch(() => {});
  }, 180);
});
cardList.addEventListener("pointerleave", () => clearTimeout(warmTimer));

function releaseCard(event) {
  if (!cardPress || (event.pointerId != null && event.pointerId !== cardPress.pointer)) return;
  cardPress = null;
  if (refreshAfterPress) {
    refreshAfterPress = false;
    setTimeout(cards, 0);
  }
}
cardList.addEventListener("pointerdown", (event) => {
  if (!event.isPrimary || event.button !== 0 || event.pointerType !== "mouse") return;
  suppressPointer = null;
  const tile = event.target.closest("[data-drag-asset]");
  if (tile && !managing) {
    tile.setPointerCapture(event.pointerId);
    cardPress = { id: tile.dataset.dragAsset, pointer: event.pointerId, x: event.clientX, y: event.clientY, moved: false };
  }
});
window.addEventListener("pointermove", async (event) => {
  const press = cardPress;
  if (!press || event.pointerId !== press.pointer) return;
  if (!(event.buttons & 1)) return releaseCard(event);
  if (press.moved || Math.hypot(event.clientX - press.x, event.clientY - press.y) < 5) return;
  press.moved = true;
  suppressPointer = press.pointer;
  $("drag-notice").textContent = "";
  try {
    const token = await call("drag_arm", { id: press.id });
    if (cardPress === press) await call("drag_begin", { token });
    else await call("drag_abandon", { token });
  } catch (error) {
    if (cardPress === press) $("drag-notice").textContent = error.message;
  }
});
for (const event of ["pointerup", "pointercancel", "lostpointercapture"])
  window.addEventListener(event, releaseCard, true);
window.addEventListener("blur", releaseCard);
cardList.addEventListener("click", (event) => {
  if (event.detail && suppressPointer !== null &&
      (event.pointerId == null || event.pointerId === suppressPointer)) {
    event.stopImmediatePropagation();
    event.preventDefault();
    suppressPointer = null;
  }
}, true);

function cards() {
  // Keep the capture target alive through release, including an in-flight native handoff.
  if (cardPress) {
    refreshAfterPress = true;
    return;
  }
  const root = $("cards");
  root.replaceChildren();
  if (filter === "all") {
    const add = button(
      "",
      act(() => pick(null, false)),
      "asset-tile add",
    );
    add.append(el("b", {}, "＋"), el("span", {}, "加入本机素材"));
    root.append(add);
    if (managing) {
      const snap = button(
        "",
        act(async () => {
          selected = await call("snapshot");
          await sync();
          showTab("props");
        }),
        "asset-tile add",
      );
      snap.append(icon("模型"), el("span", {}, "加入场景选择"));
      root.append(snap);
    }
  }
  for (const a of records.filter((a) =>
    filter === "archive"
      ? a.archived
      : !a.archived && (filter !== "star" || a.favorite),
  )) {
    const b = button(
      "",
      () => selectCard(a),
      "asset-tile" + (a.id === selected ? " selected" : ""),
    );
    b.title = a.name;
    if (!managing && ["model", "image"].includes(a.kind) && a.status === "ready") {
      b.dataset.dragAsset = a.id;
      b.dataset.kind = a.kind;
      b.title += " · 拖入三维视图";
    }
    if (
      !(a.slots.includes("preview") || a.kind === "image" || a.kind === "views")
    )
      b.append(
        icon(
          a.kind === "model" ? "模型" : a.kind === "report" ? "绑定" : "重拓扑",
          26,
        ),
      );
    b.append(el("span", {}, a.name));
    if (a.status !== "ready")
      b.append(el("small", {}, STATUS[a.status] || a.status));
    root.append(b);
    preview(a, b);
  }
  if (!root.children.length)
    root.append(
      el(
        "p",
        { class: "empty" },
        filter === "star" ? "还没有收藏的资产" : "还没有归档的资产",
      ),
    );
}
function properties() {
  const root = $("properties");
  root.replaceChildren();
  const a = item(selected);
  if (!a) {
    root.append(el("p", { class: "empty" }, "选择一项资产查看属性。"));
    return;
  }
  root.append(el("h2", {}, a.name));
  const pic = el("div", { class: "large-preview" });
  root.append(pic);
  preview(a, pic);
  function row(k, v) {
    const line = el("div", { class: "property" });
    line.append(el("span", {}, k), el("b", {}, String(v)));
    root.append(line);
  }
  row("类型", KIND[a.kind]);
  row(
    "状态",
    (STATUS[a.status] || a.status) +
      (a.status === "running" && Number.isFinite(a.progress)
        ? " " + a.progress + "%"
        : ""),
  );
  if (a.operation) row("操作", ops[a.operation].label);
  if (a.created)
    row("创建时间", new Date(a.created * 1000).toLocaleString("zh-CN"));
  if (a.shape?.length === 2) row("图片尺寸", a.shape.join(" × "));
  if (a.image_format) row("保存格式", a.image_format);
  if (a.args?.model) {
    const model = ops[a.operation]?.fields.find(
      (field) => field.key === "model",
    );
    row("使用模型", model?.options?.[a.args.model] || a.args.model);
  }
  if (a.args?.face_limit) row("目标面数", a.args.face_limit.toLocaleString());
  if (a.task) row("云端任务编号", a.task);
  if (a.estimate != null) row("预计用量", a.estimate + " 积分");
  if (a.parent && item(a.parent)) row("来源版本", item(a.parent).name);
  if (a.triangles) row("三角面", a.triangles.toLocaleString());
  if (a.actual != null) row("实际消耗", a.actual + " 积分");
  if (a.riggable !== undefined)
    row("绑定检查", a.riggable ? "可绑定 · " + a.rig_type : "暂不适合绑定");
  if (a.operation === "rig" && a.status === "ready" && !a.animations?.length)
    row("动画", "暂无匹配的预设动作，可将骨骼放入场景继续编辑。");
  for (const message of [a.message, a.alignment, a.placement_note])
    if (message) root.append(el("p", { class: "message" }, message));
  const buttons = el("div", { class: "prop-actions" });
  root.append(buttons);
  function add(label, fn, cls = "") {
    buttons.append(button(label, act(fn), cls));
  }
  if (a.kind === "model" && a.status === "ready")
    add("放入场景", () => call("place", { id: a.id }), "primary");
  if (usable(a)) {
    const next = operationForAsset(a);
    if (next && (sources.main !== a.id || code !== next || sceneMode))
      buttons.append(resultAction("用于当前创作", next, a));
    if (a.kind === "image") {
      for (const [op, label] of [
        ["image3d", "图片生成模型"],
        ["views", "生成多视图"],
        ["smartimage", "从图片智能拆分"],
      ])
        if (op !== next) buttons.append(resultAction(label, op, a));
    }
    if (a.kind === "views" && next !== "views3d")
      buttons.append(resultAction("多视图生成模型", "views3d", a));
    for (const [op, label] of [
      ["complete", "部件补全"],
      ["animate", "动画"],
      ["editviews", "编辑多视图"],
    ])
      if (op !== next && canUseTask(op, a))
        buttons.append(resultAction(label, op, a));
    if (a.kind === "model" && !next)
      buttons.append(resultAction("生成纹理", "texture", a));
  }
  if (a.status === "paused" && (a.task || a.precheck))
    add("继续接收原任务", async () => {
      await call("resume", { id: a.id });
      await sync();
    });
  if (a.status === "upload_paused")
    add("重新准备素材并提交", async () => {
      await call("resume", { id: a.id });
      await sync();
    });
  if (a.status === "unknown") {
    const input = el("input", {
      type: "text",
      placeholder: a.sending_stage === "precheck" ? "粘贴原免费预检的回执编号" : "粘贴原创建回执中核实的编号",
    });
    buttons.append(input);
    add(a.sending_stage === "precheck" ? "关联原预检并继续绑定" : "关联原任务并接收", async () => {
      const task = input.value.trim();
      if (!task) throw Error("请输入原任务编号。");
      await call("recover", { id: a.id, task });
      await sync();
    });
  }
  add(a.favorite ? "取消收藏" : "收藏", async () => {
    await call("manage", { id: a.id, action: "favorite" });
    await sync();
  });
  if (managing) {
    const input = el("input", { type: "text", value: a.name, maxLength: 100 });
    buttons.append(input);
    add("保存名称", async () => {
      await call("manage", { id: a.id, action: "name", name: input.value });
      await sync();
    });
    add(a.archived ? "移出归档" : "归档", async () => {
      await call("manage", { id: a.id, action: "archived" });
      await sync();
      showTab("assets");
    });
  }
  const versions = records.filter(
    (x) => x.parent === a.id || x.id === a.parent,
  );
  if (versions.length) {
    root.append(el("h3", {}, "关联版本"));
    for (const v of versions) root.append(button(v.name, () => selectCard(v)));
  }
}
function editingProperties() {
  const active = document.activeElement;
  return Boolean(
    active &&
      $("properties")?.contains?.(active) &&
      ["INPUT", "TEXTAREA"].includes(active.tagName),
  );
}
function selectedPropsSignature() {
  const a = item(selected);
  if (!a) return "";
  const linked = records
    .filter((x) => x.parent === a.id || x.id === a.parent)
    .map((x) => [x.id, x.name]);
  return JSON.stringify([a, linked]);
}
function sourceSignature() {
  return JSON.stringify([
    sceneMode ? current.scene || "" : "",
    sources,
    records
      .filter((a) => !a.archived && a.status === "ready")
      .map((a) => [
        a.id,
        a.name,
        a.kind,
        a.operation || "",
        a.can_complete ?? true,
        a.animations?.length || 0,
        a.current_account ?? true,
      ]),
  ]);
}
function applyState(s) {
  const wasWaiting = waitingForSource();
  const sceneChanged = sceneMode && current.scene !== s.scene;
  const prevPropsSig = s.assets !== null && tab === "props" ? selectedPropsSignature() : "";
  const prevSourceSig = s.assets !== null ? sourceSignature() : "";
  const owner = typeof choiceOwner !== "undefined" ? choiceOwner : null;
  const sourceMenuOpen = Boolean(owner && $("source")?.contains?.(owner));
  if (s.dragNotice?.[1] && s.dragNotice[0] !== current.dragNotice?.[0])
    $("drag-notice").textContent = s.dragNotice[1];
  current = s;
  if (s.assets !== null) {
    latest = s.assetVersion;
    records = s.assets;
    cards();
    if (
      tab === "props" &&
      !editingProperties() &&
      selectedPropsSignature() !== prevPropsSig
    )
      properties();
  }
  if (wasWaiting !== waitingForSource()) renderForm();
  else {
    if (
      !sourceMenuOpen &&
      (sceneChanged || (s.assets !== null && sourceSignature() !== prevSourceSig))
    )
      renderSource();
    if (s.assets !== null) refreshQuote();
  }
  $("connect").lastElementChild.textContent = !s.online
    ? "联网已关闭"
    : s.balance != null
      ? "已连接"
      : s.keyed || s.connectionError
        ? "检查连接"
        : "连接 API";
  $("connect").firstElementChild.classList.toggle(
    "on",
    s.balance != null && s.online,
  );
  $("connect").title =
    s.connectionError ||
    (s.balance != null
      ? "API 余额 " + s.balance + " 积分 · 点击管理连接"
      : "管理本机保存的 Tripo API 密钥");
  const p = s.picker;
  if (pending && p.request === pending.request && !p.pending) {
    const use = pending;
    pending = null;
    if (p.error) notice(p.error);
    if (p.asset) {
      if (use.slot) {
        values[use.code]._sources ??= {};
        values[use.code]._sources[use.slot] = p.asset;
      }
      selected = p.asset;
      if (use.slot && use.code === code) {
        if (imageComposer(code)) switchOp("edit", { main: p.asset });
        else if (use.slot === "main" && ops[code].source === "model")
          chooseModel(p.asset);
        else {
          if (use.code === "image3d" && use.slot === "main") imageDrop = null;
          sources[use.slot] = p.asset;
          renderForm();
        }
      } else if (!use.slot && item(p.asset)) {
        selectCard(item(p.asset));
      }
      cards();
      if (tab === "props") properties();
    }
  }
}
async function runSyncOnce() {
  const s = await readBridge(() => call("state", { version: latest }));
  if (s.assets !== null) {
    while (s.assets.length < s.assetCount) {
      const page = await readBridge(() =>
        call("assets", { version: s.assetVersion, offset: s.assets.length }),
      );
      if (!page?.length) return;
      s.assets.push(...page);
    }
  }
  applyState(s);
}
async function sync() {
  if (syncInFlight) {
    syncPending = true;
    try {
      await syncInFlight;
    } catch {
      /* Still run the follow-up sync requested by this caller. */
    }
    if (!syncInFlight && syncPending) return sync();
    return syncInFlight;
  }
  syncPending = false;
  const task = runSyncOnce();
  syncInFlight = task;
  try {
    await task;
  } finally {
    if (syncInFlight === task) syncInFlight = null;
  }
  if (syncPending) return sync();
}
function imageInputAt(point) {
  if (!point || (code !== "image3d" && !imageComposer(code))) return false;
  const target = imageComposer(code) ? $("composer") || $("source") : $("source");
  const hit = document.elementFromPoint(point.x, point.y);
  return Boolean(hit && target?.contains(hit));
}
async function receiveImageDrop(event) {
  const files = event.files;
  const ids = files.map((file) => file.itemId);
  let failure;
  try {
    if (event.source !== "drop" || !imageInputAt(event.clientPoint)) return;
    imageDrop = event;
    $("submit").disabled = true;
    if (files.length !== 1 || event.rejected?.length)
      throw Error("请拖入一张不超过 20 MB 的 PNG、JPEG 或 WebP 图片。");
    const file = files[0];
    const buffer = await ui.resource.arrayBuffer(file.resourceRef);
    if (imageDrop !== event) return;
    const result = await ui.action.callWithResource(
      "plugin.nexus_tripo.drop_image",
      { resource: buffer, mime: file.mime, params: { name: file.name } },
    );
    if (!result.ok) throw Error(result.error || "图片导入失败。");
    if (imageDrop !== event) return;
    if (!item(result.data.id)) records.unshift(result.data);
    if (imageComposer(code)) {
      imageDrop = null;
      switchOp("edit", { main: result.data.id });
      cards();
      return;
    }
    sources.main = result.data.id;
  } catch (error) {
    failure = error.message || "图片导入失败。";
    if (imageDrop === event) notice(failure);
  } finally {
    if (imageDrop === event) {
      imageDrop = null;
      renderForm();
    }
    if (ids.length) {
      await ui.resource.reportImport([{
        importId: event.importId,
        traceId: event.importId,
        itemIds: ids,
        receipt: failure ? "failed" : "released",
        ok: !failure,
        message: failure,
      }]);
    }
  }
}

async function submitOperation(op) {
  if (busy || ((op === "image3d" || imageComposer(op)) && imageDrop)) return;
  if (!current.keyed) {
    notice("请点击下方「连接 API」配置密钥。");
    return;
  }
  if (!current.online) {
    notice("请先允许 Blender 联网。");
    return;
  }
  busy = true;
  $("submit").disabled = true;
  try {
    selected = await call("submit", {
      op,
      values: op === "check" ? {} : formValues(),
      sources,
      opening: op === "image3d" ? [
        $("left").hidden ? 0 : $("left").getBoundingClientRect().right / innerWidth,
        $("right").hidden ? 1 : $("right").getBoundingClientRect().left / innerWidth,
      ] : undefined,
      scene: sceneMode,
      request: crypto.randomUUID(),
    });
    await sync();
    if (op !== "image3d" || !$("right").hidden) showTab("props");
    notice("任务已加入资产区。");
  } finally {
    busy = false;
    refreshQuote();
  }
}
$("submit").onclick = act(() => submitOperation(code));
$("connect").onclick = act(() => call("key"));
$("star").append(icon("star", 13));
$("assets-tab").prepend(icon("archive", 13));
$("props-tab").prepend(icon("layers", 13));
$("assets-tab").onclick = () => showTab("assets");
$("props-tab").onclick = () => showTab("props");
$("manage").onclick = () => {
  managing = !managing;
  $("manage").textContent = managing ? "完成" : "管理";
  cards();
};
for (const f of ["all", "star", "archive"])
  $(f).onclick = () => {
    filter = f;
    for (const k of ["all", "star", "archive"])
      $(k).classList.toggle("active", k === f);
    cards();
  };
$("all").append(icon("grid", 15));
$("archive").append(icon("archive", 15));
(async () => {
  try {
    const first = await readBridge(() => call("init"));
    ops = first.ops;
    ui.event.on("plugin.nexus_tripo.image_drop", (event) => {
      if (imageInputAt(event) && item(event.id)?.kind === "image") {
        imageDrop = null;
        if (imageComposer(code)) switchOp("edit", { main: event.id });
        else {
          sources.main = event.id;
          renderForm();
        }
      }
    }).catch((error) => notice(error.message));
    ui.externalFiles.onImport((event) =>
      receiveImageDrop(event).catch((error) => notice(error.message)),
    ).catch((error) => notice(error.message));
    values.draw = { model: "banana" };
    values.edit = { model: "banana" };
    values.segment = { model: "v2.0-20260430" };
    switchOp(code);
    window.setInterval(() => sync().catch((e) => notice(e.message)), 1400);
    await sync();
  } catch (e) {
    notice("工作台连接失败：" + e.message);
  }
})();
