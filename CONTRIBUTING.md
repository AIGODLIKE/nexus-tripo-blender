# 参与维护

请先通过本仓库 Issues 描述具体问题或拟改进的行为。反馈中包含操作系统、Blender 版本、最小复现步骤与预期结果，切勿在公开讨论或截图中附带 API 密钥、系统凭据、私人模型或本机路径。扩展本身、Nexus UI Web 框架及 Tripo 官方服务的问题请分别提交至对应项目。

改动请围绕清晰、单一的目标，保留上游许可证、版权和来源声明。向本项目提交的原创代码与素材按 `GPL-3.0-only` 许可；贡献者须确认自身有权提交该内容。不要将真实 API 密钥、用户资产库、第三方闭源网页截图、无授权字体/图片或本机缓存加入仓库。

提交变更前请按 [开发与源码](docs/开发.md) 运行必要的离线测试与 `tools/check_release.py` 检查；新增或调整运行文件时同步更新 `blender_manifest.toml`。请勿将未在目标平台实机验证过的内容标注为已通过。

Please open an issue first to discuss significant changes, include OS, Blender version, and minimal reproduction steps, and never share credentials or private assets. Keep upstream license and attribution notices intact. Original contributions are licensed under `GPL-3.0-only` and must be material you have the right to submit. Run `tools/test_release.py`, `tools/check_release.py`, `tests/check_drop.cjs`, and relevant Blender checks before opening a pull request, and keep `blender_manifest.toml` in sync with runtime files.
