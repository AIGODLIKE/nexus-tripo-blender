# 许可与版权说明

Nexus Tripo 将 Blender 集成代码、本地网页工作台界面以及内嵌的 Nexus UI Web 框架组合为独立的 Blender 扩展。组合分发版本按 **GNU GPL 3.0（`GPL-3.0-only`）** 许可，完整文本见根目录 [LICENSE](LICENSE)。这不改变各独立组件原有的版权归属与授权边界。

## 组件范围

| 内容 | 来源与版权 | 许可 |
| --- | --- | --- |
| Blender 集成、网页前端、测试与发布工具 | Copyright (C) 2026 ACGGIT, sunkanwei；基于 ACGGIT 的 Nexus UI Web 插件模板改编 | `GPL-3.0-only` |
| 视口包围盒手柄与拉伸计算（`drop_controls.py`、`handle_layout.py`、`handle_paint.py`） | Copyright (C) 2026 Tripo；2026 年 11 月改编自 Tripo InfHeartOS 1.0.10（视口手柄与交互工具），后续修改由 ACGGIT、sunkanwei 维护 | `GPL-3.0-only` |
| 内嵌 Nexus UI Web 0.2.15（`nexus_web/`） | Copyright (C) 2026 ACGGIT | `Apache-2.0`；详见 [nexus_web/LICENSE](nexus_web/LICENSE)、[nexus_web/NOTICE.md](nexus_web/NOTICE.md) 与 [nexus_web/THIRD_PARTY_LICENSES.md](nexus_web/THIRD_PARTY_LICENSES.md) |
| Windows 符号解析器第三方组件 | Zydis/Zycore、Zig、MinGW-w64、musl/FreeBSD/LLVM 等原权利人 | 详见 [Windows 解析器声明](nexus_web/native/symbols/blender_pdb_resolver/THIRD_PARTY_LICENSES.md)；组合分发的 GPL 3.0 全文位于本仓库根目录 [LICENSE](LICENSE) |
| 原创模板缩略图与矢量图标（`web/image-templates.png`、`web/icons.js`） | Copyright (C) 2026 ACGGIT, sunkanwei（本扩展原创 Blender 渲染图与内联 SVG 矢量路径） | `GPL-3.0-only` |

保留上游 ACGGIT 的插件模板署名（原模板以 `GPL-3.0-or-later` 提供；本组合扩展因包含 `GPL-3.0-only` 组件而整体以 `GPL-3.0-only` 分发）。

## 品牌素材与商标边界

- 顶栏图标 `web/tripo.png` 用于标识 Tripo 服务入口，取自 Tripo 官方 Blender Bridge 1.1.0（`assets/bridge_ui/brand-symbol.png`，源自 Tripo 设计系统）。**该图标属于 Tripo 品牌资产，版权与商标权归原权利人所有，不包含在 GPL-3.0 开源代码许可范围内**，不得将其视为品牌或商标再授权。
- Nexus Tripo 是独立的开源 Blender 扩展，并非 Tripo、Blender、Google、OpenAI 或字节跳动的官方产品，不声称获得任何官方背书、认证或支持承诺。
- Tripo、Tripo Studio、Blender、Nexus UI Web、Nano Banana、Seedream、GPT Image 及其他产品与模型名称、标志和商标均归各自权利人所有。ACGGIT 维护上游 Nexus UI Web 框架，但不自动承担衍生扩展的维护责任。

## 对应源码与原生构建证明

- 本扩展的 Python 代码、测试脚本、发布门禁及 `web/` 网页前端（纯手写未压缩 HTML/CSS/JS，无前端构建步骤）均直接以最佳可编辑形式存放在本仓库：`https://github.com/AIGODLIKE/nexus-tripo-blender`。
- `nexus_web/` 目录是 Nexus UI Web 0.2.15 的扩展安装子集，包含已编译的 macOS arm64 桥接库（`libnexus_web_bridge_macos_arm64.dylib`）、Windows x64 桥接库（`nexus_web_bridge_windows_x64.dll`）与 Windows 符号解析器（`blender_symbol_extractor.exe`）。
- 与该内嵌子集精确对应的完整上游框架源码（含原生桥接与符号解析器源码、构建脚本、锁定工具链及 CEF 版本配置）公开位于：
  - `https://github.com/AIGODLIKE/NexusUIWeb/tree/48901e917adfebe8b97394791d8c17c77280a096`（Nexus UI Web `0.2.15`）
- 两个平台原生桥接的 `bridge.build-proof.json` 中如实保留了原始编译时的版本与基线提交记录（`framework_version: "0.2.12"`，提交前基线 `49c2e006fa66472f6d4f84899f97d3ccc7a26d94`，对应原生改动落于 `https://github.com/AIGODLIKE/NexusUIWeb/tree/ffbf1b5a4beecc4d66e66e8f2d009db8465f0379` 的 `0.2.13`）。因 `0.2.13` 至 `0.2.15` 期间两个平台的原生输入摘要未发生变化（macOS arm64 `native_inputs_sha256` 为 `c29a285c1aacaa352ec9f74acd08d1d68d01bafd84416e3d41ffbb4fe07cbc5d`，Windows x64 为 `bde7c030fe6b9834804d1382063695f198fdd29e8dbba138ef9c03ada2508069`），上游沿用了原已验证的编译产物并保留真实构建证明。重建说明见 [开发与源码](docs/开发.md)。
- 首次使用时通过框架内置入口按需下载的独立浏览器运行组件（含 CEF 与 Chromium）由 Nexus UI Web 单独分发，不打包在本扩展 ZIP 中，分别适用运行组件包内附带的许可证、第三方声明与对应源码要求。

## English Summary

Nexus Tripo is an independent Blender add-on built on Nexus UI Web 0.2.15. The combined distribution is licensed under **GNU GPL 3.0 (`GPL-3.0-only`)**; see the root [LICENSE](LICENSE). Upstream ACGGIT template attribution (`Copyright (C) 2026 ACGGIT`) and component-level notices remain in force.

- Blender integration, web UI, tests, and tooling: `Copyright (C) 2026 ACGGIT, sunkanwei` (`GPL-3.0-only`).
- Bounding-box handles and stretch math (`drop_controls.py`, `handle_layout.py`, `handle_paint.py`): adapted November 2026 from Tripo InfHeartOS 1.0.10 (`Copyright (C) 2026 Tripo`, `GPL-3.0-only`).
- Embedded Nexus UI Web 0.2.15 (`nexus_web/`): `Copyright (C) 2026 ACGGIT` (`Apache-2.0`; preserve `nexus_web/LICENSE`, `nexus_web/NOTICE.md`, `nexus_web/THIRD_PARTY_LICENSES.md`, and the Windows resolver notices).
- Matching complete upstream framework source for the embedded native bridges and Windows resolver is published at `https://github.com/AIGODLIKE/NexusUIWeb/tree/48901e917adfebe8b97394791d8c17c77280a096`. Both `bridge.build-proof.json` files truthfully retain the pre-commit build base (`framework_version: "0.2.12"`, base `49c2e006fa66472f6d4f84899f97d3ccc7a26d94` prior to committing `ffbf1b5a4beecc4d66e66e8f2d009db8465f0379` for `0.2.13`), because native bridge inputs remained identical from `0.2.13` through `0.2.15`. Standalone CEF/Chromium runtime packages are distributed separately under their own package notices.
- `web/tripo.png` is a Tripo brand asset taken from Tripo Blender Bridge 1.1.0 to identify the Tripo entry point; it belongs to its owner and is **not** licensed under GPL-3.0. All trademarks belong to their respective owners, and no official affiliation or endorsement is claimed.
