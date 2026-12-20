// SPDX-FileCopyrightText: 2026 ACGGIT
// SPDX-FileCopyrightText: 2026 sunkanwei
// SPDX-License-Identifier: GPL-3.0-only
"use strict";

const choices = document.getElementById("choices");
let choiceOwner = null;

function closeChoices() {
  if (!choiceOwner) return;
  choiceOwner.setAttribute("aria-expanded", "false");
  choiceOwner.removeAttribute("aria-activedescendant");
  choices.hidePopover();
  choiceOwner = null;
}

function choiceContent(option) {
  if (!option.glyph && !option.symbol)
    return [document.createTextNode(option.label)];
  const thumb = el("span", { class: "thumb" });
  if (option.symbol) {
    thumb.classList.add("image-model-symbol");
    thumb.textContent = option.symbol;
  } else thumb.append(icon(option.glyph, 18));
  const copy = el("span", { class: "model-copy" });
  copy.append(el("b", {}, option.label));
  if (option.note) copy.append(el("small", {}, option.note));
  return [thumb, copy];
}

function choiceButton(id, label, options, value) {
  const trigger = el("button", { type: "button", id, value });
  const modelMenu = options.some((option) => option.glyph || option.symbol);
  trigger.className = modelMenu ? "model-card" : "choice-button";
  trigger.setAttribute("role", "combobox");
  trigger.setAttribute("aria-controls", choices.id);
  trigger.setAttribute("aria-expanded", "false");
  function display(option) {
    trigger.value = option.value;
    trigger.setAttribute("aria-label", label + "，" + option.label);
    trigger.replaceChildren(...choiceContent(option), icon("chevron", 12));
  }
  display(options.find((option) => option.value === value) || options[0]);
  let cursor;
  function highlight(index) {
    cursor = Math.max(0, Math.min(index, options.length - 1));
    const row = choices.children[cursor];
    choices.querySelector(".navigating")?.classList.remove("navigating");
    row.classList.add("navigating");
    trigger.setAttribute("aria-activedescendant", row.id);
    if (row.offsetTop < choices.scrollTop) choices.scrollTop = row.offsetTop;
    const bottom = row.offsetTop + row.offsetHeight;
    if (bottom > choices.scrollTop + choices.clientHeight)
      choices.scrollTop = bottom - choices.clientHeight;
  }
  function choose(option) {
    closeChoices();
    if (option.value === trigger.value) return;
    display(option);
    trigger.dispatchEvent(new Event("input", { bubbles: true }));
    document.getElementById(id)?.focus({ preventScroll: true });
  }
  function open() {
    closeChoices();
    choiceOwner = trigger;
    trigger.focus({ preventScroll: true });
    trigger.setAttribute("aria-expanded", "true");
    choices.setAttribute("aria-label", label);
    choices.classList.toggle("model-menu", modelMenu);
    choices.replaceChildren();
    for (const [i, option] of options.entries()) {
      const row = el("div", { id: "choice-option-" + i });
      row.setAttribute("role", "option");
      row.setAttribute("aria-selected", String(option.value === trigger.value));
      row.append(...choiceContent(option));
      row.onclick = () => choose(option);
      choices.append(row);
    }
    const anchor = trigger.getBoundingClientRect();
    const panel = trigger.closest("#inspector, .panel").getBoundingClientRect();
    const above = Math.max(0, anchor.top - panel.top - 6);
    const below = Math.max(0, panel.bottom - anchor.bottom - 6);
    const iconMenu = trigger.classList.contains("source-hint");
    const width = iconMenu ? Math.min(224, panel.width - 12) : anchor.width;
    choices.style.width = width + "px";
    choices.style.maxHeight = "";
    choices.showPopover();
    const height = choices.offsetHeight;
    const up = modelMenu
      ? above >= height || above > below
      : below < height && above > below;
    choices.style.maxHeight = (up ? above : below) + "px";
    choices.style.left =
      (iconMenu
        ? Math.max(panel.left + 4, anchor.right - width)
        : anchor.left) + "px";
    choices.style.top =
      (up ? anchor.top - choices.offsetHeight - 4 : anchor.bottom + 4) + "px";
    highlight(options.findIndex((option) => option.value === trigger.value));
  }
  trigger.onclick = () => (choiceOwner === trigger ? closeChoices() : open());
  trigger.onkeydown = (event) => {
    const opened = choiceOwner === trigger;
    if (opened && event.key === "Tab") {
      closeChoices();
      return;
    }
    if (!opened && ["ArrowUp", "ArrowDown"].includes(event.key)) open();
    else if (!opened) return;
    else if (event.key === "Escape") closeChoices();
    else if (["Enter", " "].includes(event.key)) choose(options[cursor]);
    else if (event.key === "ArrowDown") highlight(cursor + 1);
    else if (event.key === "ArrowUp") highlight(cursor - 1);
    else if (event.key === "Home") highlight(0);
    else if (event.key === "End") highlight(options.length - 1);
    else return;
    event.preventDefault();
    event.stopPropagation();
  };
  return trigger;
}

choices.addEventListener("mousedown", (event) => event.preventDefault());
function dismissOutside(event) {
  if (
    choiceOwner &&
    !choiceOwner.contains(event.target) &&
    !choices.contains(event.target)
  )
    closeChoices();
}
document.addEventListener("pointerdown", dismissOutside, true);
document.addEventListener("focusin", dismissOutside);
document.addEventListener(
  "scroll",
  (event) => {
    if (choiceOwner && !choices.contains(event.target)) closeChoices();
  },
  true,
);
window.addEventListener("blur", closeChoices);
window.addEventListener("resize", closeChoices);
