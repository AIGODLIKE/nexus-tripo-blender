// SPDX-FileCopyrightText: 2026 ACGGIT
// SPDX-FileCopyrightText: 2026 sunkanwei
// SPDX-License-Identifier: GPL-3.0-only
"use strict";

const featuredTemplates = ["t_pose", "character_completion", "figure"];

function imagePrompt(v, limit) {
  const input = el("textarea", {
    value: v.prompt,
    maxLength: limit,
    placeholder:
      "输入文本或参考图生成图片，也可以使用下方为 3D 工作流准备的模板",
  });
  input.setAttribute("aria-label", "图片描述");
  const counter = el(
    "span",
    { class: "image-count" },
    input.value.length + "/" + input.maxLength,
  );
  input.addEventListener("input", () => {
    const wasEmpty = !(values[code].prompt || "").trim();
    values[code].prompt = input.value;
    counter.textContent = input.value.length + "/" + input.maxLength;
    if (wasEmpty !== !input.value.trim()) refreshQuote();
  });
  $("image-prompt").append(input, counter);
}

function imageReferenceTools(panel) {
  const a = item(sources.main);
  const upload = button(
    "",
    act(() => pick("main", true)),
    "image-add",
  );
  upload.title = a ? "替换参考图" : "添加参考图";
  upload.setAttribute("aria-label", upload.title);
  if (a) preview(a, upload);
  upload.append(icon("图片", 15));
  panel.append(upload);
  if (a) {
    const clear = button("×", () => switchOp("draw", {}), "image-remove");
    clear.title = "移除参考图";
    clear.setAttribute("aria-label", clear.title);
    panel.append(clear);
  } else {
    const browse = button("", () => showTab("assets"), "image-browse");
    browse.title = "从资产中选择参考图";
    browse.setAttribute("aria-label", browse.title);
    browse.append(icon("archive", 14));
    panel.append(browse);
  }
}

function imageSettings(holder, fields, v) {
  const field = (key) => fields.find((f) => f.key === key);
  const templates = field("template").options;
  function changeTemplate(key) {
    values[code].template = key === v.template ? "" : key;
    closeInspector();
    renderForm();
  }
  const grid = el("div", { class: "template-grid" });
  grid.setAttribute("role", "group");
  grid.setAttribute("aria-label", "创作模板");
  for (const [i, key] of featuredTemplates.entries()) {
    if (!templates[key]) continue;
    const b = button("", () => changeTemplate(key));
    const thumb = el("span", { class: "template-thumb" });
    thumb.style.backgroundPositionX = i * 50 + "%";
    b.append(thumb, el("span", {}, templates[key]));
    b.setAttribute("aria-pressed", String(v.template === key));
    grid.append(b);
  }
  const extraSelected = v.template && !featuredTemplates.includes(v.template);
  const more = button(
    extraSelected ? templates[v.template] : "更多模板",
    () => {
      showInspector(more, "更多模板", (panel) => {
        const options = el("div", { class: "template-options" });
        for (const [key, label] of Object.entries(templates)) {
          const opt = button(label, () => {
            changeTemplate(key);
            $("more-templates")?.focus();
          });
          opt.setAttribute("aria-pressed", String(v.template === key));
          options.append(opt);
        }
        panel.append(options);
      });
    },
  );
  more.id = "more-templates";
  more.append(icon("chevron", 10));
  more.setAttribute("aria-expanded", "false");
  more.setAttribute("aria-controls", "inspector");
  more.setAttribute("aria-label", "更多模板");
  if (extraSelected) more.classList.add("active-template");
  grid.append(more);
  holder.append(grid);

  const model = field("model");
  const title = el("h2", { class: "image-model-title" }, "生成模型");
  if (model.options["chat_image_2.5_flare"]) {
    const tag = el("small", { class: "image-model-tag" });
    tag.append(icon("flame", 10), "GPT Image 2.5");
    title.append(tag);
  }
  const options = Object.entries(model.options).map(([value, label]) => ({
    value,
    label,
    symbol: value.startsWith("banana")
      ? "🍌"
      : value.startsWith("seedream")
        ? "🌱"
        : "✦",
  }));
  const picker = choiceButton("image-model", "生成模型", options, v.model);
  picker.addEventListener("input", () => {
    values[code].model = picker.value;
    if (!["banana2", "banana_pro"].includes(picker.value))
      values[code].four_k = false;
    renderForm();
  });
  const ratio = field("ratio");
  holder.append(
    title,
    picker,
    el("h2", {}, ratio.label),
    optionChips(
      ratio.label,
      Object.entries(ratio.options),
      v.ratio,
      (value) => {
        values[code].ratio = value;
        renderForm();
      },
    ),
  );
  if (["banana2", "banana_pro"].includes(v.model))
    holder.append(fieldControl(field("four_k"), v));
  if (v.model.startsWith("chat_image"))
    holder.append(fieldControl(field("quality"), v));
  const extra = el("details", {
    class: "image-extra",
    open: !!values[code]._imageExtra,
  });
  extra.ontoggle = () => {
    if (extra.isConnected) values[code]._imageExtra = extra.open;
  };
  extra.append(
    el("summary", {}, "输出设置"),
    fieldControl(field("output_format"), v),
  );
  holder.append(extra);
}
