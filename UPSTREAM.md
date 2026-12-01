# 开源来源

研发管理论坛使用 NodeBB v4.16.9。上游在 2026 年 11 月 20 日发布了该版本，提交为 `9df08d2c0987fdce6047992e4274cb2cbfd1948d`。[官方发布说明](https://github.com/NodeBB/NodeBB/releases/tag/v4.16.9) · [固定提交](https://github.com/NodeBB/NodeBB/tree/9df08d2c0987fdce6047992e4274cb2cbfd1948d)

`./forum setup` 优先读取源码包中的 `vendor/nodebb-4.16.9.tar.gz`，也支持从官方仓库下载。校验 SHA-256 后，脚本将归档解压到 `upstream/`。上游代码及其 GPL-3.0 许可证保留在该目录。定制插件、运行脚本和运维工具均位于其外部。[官方源码归档](https://codeload.github.com/NodeBB/NodeBB/tar.gz/refs/tags/v4.16.9) · [上游许可证](https://github.com/NodeBB/NodeBB/blob/v4.16.9/LICENSE)

| 输入 | SHA-256 |
| --- | --- |
| 官方源码压缩包 | `36c25ec06fadd195a8d1cb4d2fd84e623d465914f269099e76af0dc5e9e83db2` |
| 本项目的 `dependencies.lock.json` | `ade2c82be5d90bcccb85519cc41c54d88348e8896e4028eca1c7eda8325c89c9` |
