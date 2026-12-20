// SPDX-FileCopyrightText: 2026 ACGGIT
// SPDX-FileCopyrightText: 2026 sunkanwei
// SPDX-License-Identifier: GPL-3.0-only
"use strict";

// Both panel switches remain reachable when their panels are hidden.
const compactView = window.matchMedia("(max-width: 640px)");
function setPanel(side, show) {
  if (side === "left" && !show) {
    closeChoices();
    closeInspector();
  }
  const panel = document.getElementById(side);
  const toggle = document.getElementById("toggle-" + side);
  panel.hidden = !show;
  const label =
    (show ? "收起" : "展开") + (side === "left" ? "创作区" : "资产区");
  toggle.setAttribute("aria-expanded", String(show));
  toggle.setAttribute("aria-label", label);
  toggle.title = label;
}
function openPanel(side) {
  if (compactView.matches) setPanel(side === "left" ? "right" : "left", false);
  setPanel(side, true);
}
for (const side of ["left", "right"]) {
  const toggle = document.getElementById("toggle-" + side);
  toggle.append(icon(side, 16));
  toggle.onclick = () => {
    if (document.getElementById(side).hidden) openPanel(side);
    else setPanel(side, false);
  };
}
if (compactView.matches) setPanel("right", false);
compactView.addEventListener("change", ({ matches }) => {
  if (matches && !document.getElementById("left").hidden)
    setPanel("right", false);
});
