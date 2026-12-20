// SPDX-FileCopyrightText: 2026 ACGGIT
// SPDX-FileCopyrightText: 2026 sunkanwei
// SPDX-License-Identifier: GPL-3.0-only
"use strict";

const inspector = document.getElementById("inspector");
let inspectorOwner = null;
const profiles = new Map();

function modelProfile(model) {
  if (!profiles.has(model)) {
    const defaults = model.startsWith("P")
      ? { quad: true, texture: false, face_limit: 5000 }
      : {};
    let stored;
    try {
      stored = JSON.parse(localStorage.getItem("tripo.settings." + model));
    } catch {
      /* The embedded page can also run without local storage. */
    }
    profiles.set(model, { ...defaults, ...stored });
  }
  return profiles.get(model);
}

function storeSettings(model, patch) {
  const profile = Object.assign(modelProfile(model), patch);
  try {
    localStorage.setItem("tripo.settings." + model, JSON.stringify(profile));
  } catch {
    /* Keep session settings when persistent storage is unavailable. */
  }
}

function closeInspector() {
  if (!inspectorOwner) return;
  if (choiceOwner && inspector.contains(choiceOwner)) closeChoices();
  inspectorOwner.setAttribute("aria-expanded", "false");
  inspectorOwner = null;
  inspector.hidden = true;
  inspector.replaceChildren();
}

function positionInspector() {
  if (!inspectorOwner) return;
  if (!inspectorOwner.isConnected) {
    closeInspector();
    return;
  }
  const anchor = inspectorOwner.getBoundingClientRect();
  const left = document.getElementById("left").getBoundingClientRect();
  const width = Math.min(288, innerWidth - 16);
  inspector.style.width = width + "px";
  inspector.style.left =
    Math.max(8, Math.min(innerWidth - width - 8, left.right + 10)) + "px";
  inspector.style.top =
    Math.max(
      6,
      Math.min(innerHeight - inspector.offsetHeight - 6, anchor.top - 16),
    ) + "px";
}

function showInspector(anchor, title, fill) {
  const alreadyOpen = inspectorOwner === anchor;
  closeChoices();
  closeInspector();
  if (alreadyOpen) return;
  inspectorOwner = anchor;
  anchor.setAttribute("aria-expanded", "true");
  inspector.setAttribute("aria-label", title);
  inspector.hidden = false;
  const header = el("div", { class: "inspector-title" });
  const x = button(
    "×",
    () => {
      closeInspector();
      anchor.focus();
    },
    "dismiss",
  );
  x.setAttribute("aria-label", "关闭" + title);
  header.append(el("b", {}, title), x);
  inspector.append(header);
  fill(inspector);
  positionInspector();
  inspector.focus({ preventScroll: true });
}
document.addEventListener(
  "pointerdown",
  (event) => {
    if (
      inspectorOwner &&
      !inspector.contains(event.target) &&
      !inspectorOwner.contains(event.target) &&
      !choices.contains(event.target)
    )
      closeInspector();
  },
  true,
);
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && inspectorOwner && !choiceOwner) {
    const anchor = inspectorOwner;
    closeInspector();
    anchor.focus({ preventScroll: true });
    event.preventDefault();
  }
});
window.addEventListener("resize", positionInspector);
document
  .getElementById("form-scroll")
  .addEventListener("scroll", positionInspector);

function toggleSetting(label, checked, onChange) {
  const row = el("label", { class: "option-row" });
  const input = el("input", { type: "checkbox", checked });
  input.addEventListener("change", () => onChange(input.checked));
  row.append(el("span", {}, label), input);
  return row;
}

function optionChips(label, items, selected, select) {
  const box = el("div", { class: "option-chips" });
  box.setAttribute("role", "group");
  box.setAttribute("aria-label", label);
  for (const [value, name] of items) {
    const b = button(name, () => select(value));
    b.setAttribute("aria-pressed", String(value === selected));
    box.append(b);
  }
  return box;
}

function faceBounds(v) {
  if (v.model.startsWith("P")) return [48, v.quad ? 25000 : 50000];
  if (v.smart_low_poly) return [500, v.quad ? 10000 : 20000];
  if (v.quad) return [1, 150000];
  if (v.geometry_quality === "detailed") return [1, 2000000];
  if (v.model.startsWith("v2.5")) return [1, 500000];
  return [1, v.model.startsWith("v3.0") ? 1000000 : 1500000];
}

function faceControl(
  v,
  change,
  [min, max] = faceBounds(v),
  { optional = true } = {},
) {
  const block = el("div", { class: "face-control" });
  const bounds = el("div", { class: "range-bounds" });
  // Studio starts its slider at 500. The numeric input accepts the full API range.
  const sliderMin = Math.max(min, 500);
  bounds.append(el("span", {}, sliderMin), el("span", {}, max));
  const fallback = Math.max(sliderMin, Math.min(max, 5000));
  const slider = el("input", {
    type: "range",
    min: sliderMin,
    max,
    step: 1,
    value: v.face_limit ?? fallback,
  });
  const number = el("input", {
    type: "number",
    min,
    max,
    step: 1,
    value: v.face_limit ?? (optional ? "" : fallback),
    placeholder: optional ? "自动" : String(min) + "–" + String(max),
  });
  if (!optional) number.required = true;
  number.setAttribute("aria-label", "目标面数");
  slider.setAttribute("aria-label", "调整面数");
  slider.oninput = () => {
    number.value = slider.value;
  };
  slider.onchange = () => change(Number(slider.value));
  number.oninput = () => {
    if (number.value) slider.value = number.value;
    if (!optional && number.value === "") return;
    change(
      number.validity.badInput
        ? -1
        : number.value === ""
          ? null
          : Number(number.value),
    );
  };
  if (!optional) {
    number.onchange = () => {
      if (number.value === "") {
        number.value = slider.value;
        change(Number(slider.value));
      }
    };
  }
  const track = el("div");
  track.append(bounds, slider);
  block.append(track, number);
  return block;
}

function renderModelSettings(holder, v, modelOptions, changeModel) {
  const smart = v.model.startsWith("P");
  const classic = v.model.startsWith("v2.5");
  const title = smart ? "拓扑" : "几何与纹理";
  const group = el("div", { class: "extra-options" });
  const fields = ops[code].fields;
  const field = (key) => fields.find((f) => f.key === key);
  const options = button(
    title,
    (event) => openSettings(event.currentTarget),
    "settings-entry",
  );
  options.append(icon("chevron", 12));
  options.setAttribute("aria-expanded", "false");
  options.setAttribute("aria-controls", "inspector");
  const settingsOwner = inspectorOwner?.id;
  options.id = "model-settings";
  const custom = button(
    "自定义面数",
    (event) => openSettings(event.currentTarget),
    "custom-faces",
  );
  custom.id = "custom-faces";
  custom.append(icon("chevron", 11));
  custom.setAttribute("aria-expanded", "false");
  custom.setAttribute("aria-controls", "inspector");

  function change(patch, redraw = true) {
    const next = { ...formValues(), ...patch };
    if (next.face_limit != null && !("face_limit" in patch)) {
      const [lo, hi] = faceBounds(next);
      patch.face_limit = Math.max(lo, Math.min(hi, next.face_limit));
    }
    storeSettings(v.model, patch);
    if (redraw) renderForm();
    else refreshQuote();
  }

  function openSettings(anchor) {
    showInspector(anchor, title, (panel) => {
      const current = formValues();
      function textureToggle(on) {
        change(
          on ? { texture: true, generate_parts: false } : { texture: false },
        );
      }
      const textureControls = el("div");
      textureControls.append(
        toggleSetting("纹理生成", current.texture, textureToggle),
      );
      if (current.texture) {
        if (!classic) {
          textureControls.append(
            el("h3", {}, "纹理质量"),
            optionChips(
              "纹理质量",
              [
                ["standard", "2K"],
                ["detailed", "4K"],
                ["extreme", "8K"],
              ],
              current.texture_quality,
              (value) => change({ texture_quality: value }),
            ),
          );
          textureControls.append(
            toggleSetting("去光处理", current.delight, (on) =>
              change({ delight: on }),
            ),
          );
        }
        textureControls.append(
          toggleSetting("PBR", current.pbr, (on) => change({ pbr: on })),
        );
      }
      if (!smart) {
        if (!classic)
          panel.append(
            toggleSetting(
              "超清几何精度",
              current.geometry_quality === "detailed",
              (on) =>
                change({ geometry_quality: on ? "detailed" : "standard" }),
            ),
          );
        if (field("enable_image_autofix"))
          panel.append(
            toggleSetting("AI补全&3D增强", current.enable_image_autofix, (on) =>
              change({ enable_image_autofix: on }),
            ),
          );
        panel.append(textureControls);
      }
      if (!classic) {
        panel.append(
          el("h3", {}, "拓扑"),
          optionChips(
            "拓扑",
            [
              [true, "□  四边面"],
              [false, "△  三角面"],
            ],
            current.quad,
            (quad) => change(quad ? { quad, generate_parts: false } : { quad }),
          ),
        );
      }
      panel.append(
        el("h3", {}, "面数控制"),
        faceControl(current, (face_limit) => change({ face_limit }, false)),
      );
      const more = el("details", {
        class: "more-settings",
        open: Boolean(values[code]._more),
      });
      more.append(el("summary", {}, "更多 API 设置"));
      more.ontoggle = () => {
        if (more.isConnected) {
          values[code]._more = more.open;
          positionInspector();
        }
      };
      if (smart) {
        more.append(textureControls);
        if (field("enable_image_autofix"))
          more.append(
            toggleSetting("AI补全&3D增强", current.enable_image_autofix, (on) =>
              change({ enable_image_autofix: on }),
            ),
          );
      }
      const keys = [
        "auto_size",
        "smart_low_poly",
        "texture_quality",
        "model_seed",
        "texture_seed",
        "export_uv",
        "negative_prompt",
      ];
      for (const key of keys) {
        if (
          !field(key) ||
          (classic &&
            ["auto_size", "smart_low_poly", "texture_quality"].includes(key)) ||
          (smart && key === "smart_low_poly") ||
          (!current.texture &&
            ["texture_quality", "texture_seed"].includes(key))
        )
          continue;
        const f = field(key);
        more.append(
          fieldControl(f, current, (value) => {
            if (key === "negative_prompt") {
              values[code][key] = value;
              refreshQuote();
            } else {
              const patch = { [key]: value };
              if (key === "smart_low_poly" && value)
                patch.generate_parts = false;
              change(
                patch,
                ["smart_low_poly", "texture_quality"].includes(key),
              );
            }
          }),
        );
      }
      panel.append(more);
    });
  }
  holder.append(el("h2", {}, "通用设置"), options);
  if (!smart && !classic) {
    group.append(
      toggleSetting("分部件生成", v.generate_parts, (on) =>
        change(
          on
            ? {
                generate_parts: true,
                texture: false,
                quad: false,
                smart_low_poly: false,
              }
            : { generate_parts: false },
        ),
      ),
    );
    group.append(
      toggleSetting(
        "8K 贴图",
        v.texture && v.texture_quality === "extreme",
        (on) =>
          change(
            on
              ? {
                  texture: true,
                  texture_quality: "extreme",
                  generate_parts: false,
                }
              : { texture_quality: "standard" },
          ),
      ),
    );
  }
  if (smart) group.append(custom);
  if (group.childElementCount) holder.append(el("h2", {}, "生成设置"), group);
  holder.append(el("h2", {}, "AI 模型"));
  if (smart) {
    holder.append(el("p", { class: "model-name" }, "P2.0"));
  } else {
    const details = {
      "v3.1": ["thumb", "预计等待更久"],
      "v3.0": ["nodes"],
      "v2.5": ["bolt"],
    };
    const versions = modelOptions
      .filter(([id]) => !id.startsWith("P"))
      .map(([id, label]) => {
        const [glyph, note] = details[id.split("-")[0]];
        return { value: id, label, glyph, note };
      });
    const card = choiceButton("model-version", "AI 模型", versions, v.model);
    card.oninput = () => changeModel(card.value);
    holder.append(card);
  }

  if (settingsOwner === options.id || settingsOwner === custom.id) {
    const scroll = inspector.scrollTop;
    openSettings(settingsOwner === options.id ? options : custom);
    inspector.scrollTop = scroll;
  }
}
