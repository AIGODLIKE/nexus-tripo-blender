<h1 align="center">Nexus Tripo</h1>

<p align="center">Generate, post-process, and drag-drop Tripo 3D models directly inside the Blender 3D Viewport.</p>

<p align="center">
  <sub>Blender 5.0+ &nbsp;·&nbsp; macOS (Apple Silicon) / Windows x64 &nbsp;·&nbsp; GPL-3.0</sub>
</p>

<p align="center">
  <a href="../README.md">简体中文</a> &nbsp;·&nbsp;
  <a href="使用.md">Usage &amp; Billing (中文)</a> &nbsp;·&nbsp;
  <a href="开发.md">Development &amp; Source</a> &nbsp;·&nbsp;
  <a href="../NOTICE.md">Licensing</a> &nbsp;·&nbsp;
  <a href="https://github.com/AIGODLIKE/nexus-tripo-blender/issues">Issues</a>
</p>

**Nexus Tripo** is an independent, open-source Blender 5+ extension built on [Nexus UI Web](https://github.com/AIGODLIKE/NexusUIWeb). It floats a transparent Tripo workbench around the Blender 3D Viewport while keeping the central 3D scene fully interactive, connecting directly to the official Tripo OpenAPI v3.

> Note: The workbench UI is currently in Simplified Chinese.

## What You Can Do

- **Image & Text to 3D**: Generate 3D models from a single image, multiple views, or text prompts, with built-in image creation, reference editing, and 4-view tools supporting drag-and-drop images.
- **Cloud Post-Processing for Scene Models**: Send your selected Blender mesh straight to Tripo for part segmentation, completion, retopology, Smart UV, texturing, rigging, and animation retargeting.
- **Direct 3D Viewport Placement**: Drag generated models or images from the asset grid right into the 3D Viewport with live preview and wheel rotation, then resize, lift, or rotate them with bounding-box handles.
- **Local Library & Billing Safeguards**: Assets stay persisted locally across `.blend` projects with one-step undo, and interrupted jobs recover by task ID to avoid accidental duplicate charges.

## Quick Start

1. Download **`nexus_tripo-<version>.zip`** from [GitHub Releases](https://github.com/AIGODLIKE/nexus-tripo-blender/releases) (do not use GitHub's automatic source archive).
2. In Blender 5.0+, go to **Edit → Preferences → Get Extensions → Install from Disk…**, select the ZIP, and enable **Nexus Tripo**.
3. Click the Tripo icon in the top-right 3D Viewport header. On first launch, follow the prompt to install the shared Nexus UI Web runtime if it is not installed yet.
4. Click **连接 API** at the bottom dock and enter your own Tripo OpenAPI key.

> For detailed credential storage, data handling, and platform verification records, see [Usage &amp; Billing](使用.md). To build or test from source, see [Development &amp; Source](开发.md).

## Notes & Licensing

- **Free software, bring your own API key**: No shared account or free credits are included. Obtain an OpenAPI key from [Tripo Developers (Global)](https://developers.tripo3d.ai/) or [China Mainland](https://developers.tripo3d.com/) (Tripo Studio web credits cannot be used for OpenAPI).
- **Independent community project**: Not an official Tripo or Blender product. All trademarks and brand assets belong to their respective owners.
- **License**: Combined distribution under **GNU GPL 3.0 (`GPL-3.0-only`)**; embedded Nexus UI Web retains **Apache-2.0**. See [LICENSE](../LICENSE), [NOTICE.md](../NOTICE.md), [CONTRIBUTING.md](../CONTRIBUTING.md), and [SECURITY.md](../SECURITY.md).
