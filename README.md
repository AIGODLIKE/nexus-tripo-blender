<h1 align="center">Nexus Tripo</h1>

<p align="center">在 Blender 3D 视口里直接用 Tripo 生成、编辑并拖放 3D 模型。</p>

<p align="center">
  <sub>Blender 5.0+ &nbsp;·&nbsp; macOS（Apple 芯片） / Windows x64 &nbsp;·&nbsp; GPL-3.0</sub>
</p>

<p align="center">
  <a href="docs/English.md">English</a> &nbsp;·&nbsp;
  <a href="docs/使用.md">使用与计费说明</a> &nbsp;·&nbsp;
  <a href="docs/开发.md">开发与源码</a> &nbsp;·&nbsp;
  <a href="NOTICE.md">许可声明</a> &nbsp;·&nbsp;
  <a href="https://github.com/AIGODLIKE/nexus-tripo-blender/issues">问题反馈</a>
</p>

**Nexus Tripo** 是一个基于 [Nexus UI Web](https://github.com/AIGODLIKE/NexusUIWeb) 打造的开源 Blender 独立扩展。它以透明悬浮工作台覆盖在 3D 视图四周、保留中间场景完全可操作，让你不用离开 Blender，就能直连 Tripo 官方 API 完成从生图建模到拖回场景的全流程创作。

## 能帮你做什么

- **图生 / 文生 3D 模型**：支持单图、多视图与文字描述生成 3D 模型，并内置生图、参考图改图与四视图工具，图片可直接拖入工作台使用。
- **场景模型一键回传后处理**：直接把 Blender 里正在编辑的模型发往云端，进行部件拆分、补全、重拓扑、智能 UV、重做贴图、骨骼绑定与动画迁移。
- **像摆积木一样直接拖入场景**：生成好的模型和图片可直接从资产栏拖进 3D 视图，实时预览位置和朝向，放进场景后还能用包围盒手柄直接拉伸、升降和旋转。
- **本机资产库与防重复扣费**：生成的资产跨工程自动保留在本机，支持一步撤销，意外中断重启后优先恢复原任务，尽量避免误触重复扣费。

## 快速开始

1. 前往 [GitHub Releases](https://github.com/AIGODLIKE/nexus-tripo-blender/releases) 下载最新版本的 **`nexus_tripo-<版本>.zip`**（请勿使用 GitHub 自动生成的源码压缩包）。
2. 打开 Blender 5.0+，进入 **编辑 → 偏好设置 → 获取扩展**，点击右上角菜单选择 **从磁盘安装…**，选中 ZIP 并启用 **Nexus Tripo**。
3. 点击 3D 视图右上角顶栏的 Tripo 图标打开工作台；若首次使用提示缺少共享浏览器运行组件，按界面引导一键安装即可。
4. 点击工作台底部 **连接 API**，填入你自己的 Tripo OpenAPI 密钥即可开始使用。

> 详细安装、API 积分与数据流向、已验证平台范围见 [使用与计费说明](docs/使用.md)；从源码构建与测试见 [开发与源码](docs/开发.md)。

## 使用须知与开源协议

- **软件免费，云端费用自理**：本扩展免费开源，不提供共享账号或免费额度，需自备 [Tripo 国际站](https://developers.tripo3d.ai/) 或 [中国大陆站](https://developers.tripo3d.com/) 的 OpenAPI 密钥（网页端会员积分不能用于 API）。
- **独立开源项目**：本项目并非 Tripo 或 Blender 官方产品，相关品牌名称与图标归各自权利人所有。
- **开源许可**：组合分发采用 **GNU GPL 3.0（`GPL-3.0-only`）**，内嵌的 Nexus UI Web 框架保留 **Apache-2.0** 许可，详见 [LICENSE](LICENSE)、[NOTICE.md](NOTICE.md)、[CONTRIBUTING.md](CONTRIBUTING.md) 与 [SECURITY.md](SECURITY.md)。
