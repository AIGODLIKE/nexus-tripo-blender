// SPDX-FileCopyrightText: 2026 ACGGIT
// SPDX-FileCopyrightText: 2026 sunkanwei
// SPDX-License-Identifier: GPL-3.0-only
"use strict";

// Local vector artwork uses the surrounding control's active and inactive colors.
const glyphs = {
  模型: [
    "M9 4.1c1 5.5 2 6.6 7 7.7-5 1.2-6 2.4-7 8-1.1-5.6-2.1-6.8-7-8 4.9-1.1 5.9-2.2 7-7.7Zm9-3c.6 3.1 1.2 3.7 4.1 4.4-2.9.7-3.5 1.4-4.1 4.5-.7-3.1-1.3-3.8-4.2-4.5 2.9-.7 3.5-1.3 4.2-4.4Z",
  ],
  图片: [
    "M4 4h11v2H4v12l4.7-5.7 3.6 3.6 3.4-4.1 4.3 4.8V11h2v7.4c0 1.5-1.1 2.6-2.6 2.6H4a2 2 0 0 1-2-2V6c0-1.2.8-2 2-2Zm4 3.8a1.8 1.8 0 1 0 .01 3.6A1.8 1.8 0 0 0 8 7.8ZM19 1l1.1 3.1 3 1.2-3 1.1L19 9.5l-1.2-3.1-3-1.1 3-1.2L19 1Z",
  ],
  部件拆分: [
    "M12 2 22 6.7 12 11 2 6.7 12 2ZM2.5 10l8 3.7v8.6l-8-4V10Zm11 3.7 8-3.7v8.3l-8 4v-8.6Z",
  ],
  重拓扑: [
    "",
    "m12 2 9 5v10l-9 5-9-5V7Zm0 0v6m9-1-5 3m5 7-5-3m-4 8v-7m-9 2 5-3M3 7l5 3m0 0 4-2 4 2v4l-4 2-4-2z",
  ],
  "智能 UV": [
    "",
    "M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Zm0 4h12v11",
  ],
  纹理生成: [
    "M3 3h4L3 7V3Zm8 0h4L3 15v-4l8-8Zm8 0h2v2L5 21H3v-2L19 3Zm2 8v4l-6 6h-4l10-10Zm0 8v2h-2l2-2Z",
  ],
  绑定: [
    "M13.7 2a2.4 2.4 0 1 0 0 4.8 2.4 2.4 0 0 0 0-4.8Z",
    "m4 7 5.3 2.8 3.9-2.6 5.8 2L22 7m-9.5 2.2-2.2 6.3L5 21m6.2-8 3.9 3.4 3.5 4.4",
  ],
  upload: [
    "M6 5h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V7c0-1.1.9-2 2-2Zm0 13 4.3-5.4 3 3 2.9-3.6L20 17V7H6v11ZM2 16H.7V4C.7 2.4 1.7 1.5 3.2 1.5H17V3H3v13Z",
  ],
  cube: [
    "",
    "m12 2 9 4.9v10.2L12 22l-9-4.9V6.9L12 2Zm0 10 9-5.1M12 12 3 6.9M12 12v10",
  ],
  trash: ["", "M4 6h16M9 6V3h6v3M6 8l1 13h10l1-13M10 10v8m4-8v8"],
  pen: [
    "m3 16-.7 5.7L8 21l10-10-5-5L3 16Zm11.5-11.5 5 5L22 7a1.8 1.8 0 0 0 0-2.5l-2.5-2.4a1.8 1.8 0 0 0-2.5 0l-2.5 2.4Z",
  ],
  flame: [
    "M13.1 1.8c1.2 5-2.3 6.2-.6 9.4 1.5-.6 2.4-2 2.3-4.3 3.7 3 5.4 5.6 4.8 9.1-.6 3.9-3.8 6.3-7.8 6.3-4.9 0-8.5-3.2-8.1-7.8.2-2.6 1.5-4.6 3.3-6.7-.3 2.1.1 3.3 1.2 4.1C7.8 7.5 12.3 5.7 13.1 1.8Z",
  ],
  bolt: ["M10 2h10l-5.7 8h4.4L7 23l2.5-9H5L10 2Z"],
  thumb: [
    "M2 10h4v11H2zm6-.4 4-4.7c.9-1.3.6-2.7.5-3.8 3.5.1 4.1 3.1 3.2 6.6H21c1.2 0 1.8.9 1.5 2.3l-1.7 8.6c-.3 1.4-1.2 2.3-2.7 2.3H8V9.6ZM20 1l.8 1.8 1.7.7-1.7.8L20 6l-.8-1.7-1.7-.8 1.7-.7Z",
  ],
  nodes: [
    "M12 1a4.6 4.6 0 1 0 0 9.2A4.6 4.6 0 0 0 12 1ZM5 13.5a4.6 4.6 0 1 0 0 9.2 4.6 4.6 0 0 0 0-9.2Zm14 0a4.6 4.6 0 1 0 0 9.2 4.6 4.6 0 0 0 0-9.2Z",
    "m10.2 8.6-4.1 6.8m7.7-6.8 4.1 6.8M8 18h8",
  ],
  grid: ["M3 3h7v7H3zm11 0h7v7h-7zM3 14h7v7H3zm11 0h7v7h-7z"],
  star: [
    "",
    "m12 2 2.9 6.2 6.8 1-4.9 4.9 1.2 6.8-6-3.1-6 3.1 1.2-6.8-4.9-4.9 6.8-1z",
  ],
  archive: ["", "M2.5 4h19v5h-19ZM5 9v12h14V9m-9 4h4"],
  left: ["M5 5h5v14H5z", "M3 3h18v18H3z"],
  right: ["M14 5h5v14h-5z", "M3 3h18v18H3z"],
  chevron: ["", "m9 5 7 7-7 7"],
  bulb: [
    "M12 2a7 7 0 0 0-5.2 11.7c1 1.2 1.6 2.3 1.8 4.1h6.8c.2-1.8.8-2.9 1.8-4.1A7 7 0 0 0 12 2ZM9 19h6v1.5l-2 1.5h-2l-2-1.5V19Z",
  ],
  layers: ["", "m12 3 9 5-9 5-9-5 9-5Zm-9 10 9 5 9-5M3 17l9 5 9-5"],
};
function icon(name, size = 18) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("width", size);
  svg.setAttribute("height", size);
  svg.setAttribute("aria-hidden", "true");
  const [fill, stroke] = glyphs[name];
  for (const [d, outline] of [
    [fill, false],
    [stroke, true],
  ]) {
    if (!d) continue;
    const p = document.createElementNS(ns, "path");
    p.setAttribute("d", d);
    p.setAttribute("fill", outline ? "none" : "currentColor");
    if (outline) {
      p.setAttribute("stroke", "currentColor");
      p.setAttribute("stroke-width", "1.8");
      p.setAttribute("stroke-linejoin", "round");
      p.setAttribute("stroke-linecap", "round");
    }
    svg.append(p);
  }
  return svg;
}
