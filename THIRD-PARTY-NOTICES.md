# 第三方资产声明 / Third-Party Notices

本仓库的**代码**以 MIT 授权发布，全文见 [LICENSE](LICENSE)。
随包分发的第三方资产各自保留原授权，不计入上面的 MIT 条款。

The **source code** in this repository is released under the MIT license — see
[LICENSE](LICENSE). The third-party assets bundled below keep their own
licenses and are **not** covered by that MIT grant.

## 字体 / Fonts

- `game/art/font/LXGWWenKai-Light.subset.ttf`
- `game/art/font/LXGWWenKai-Regular.subset.ttf`
- `game/art/font/LXGWWenKai-Medium.subset.ttf`

  **霞鹜文楷 LXGW WenKai** — SIL Open Font License 1.1。
  授权全文见 `game/art/font/LXGWWenKai-OFL.txt`，来源与子集化说明见 `game/art/font/README.md`。

## 引擎 / Engine

- **Godot Engine** 4.8 — MIT License（https://godotengine.org）。
  导出包内嵌的引擎运行时不改变本仓库代码的授权。

## 天工原生后端 / TGN native backend

- **ONNX Runtime** 1.20.1 — MIT License（https://github.com/microsoft/onnxruntime）。
  以 `ai/native/bin/onnxruntime_tgn.dll`（重命名副本）与
  `onnxruntime_providers_shared.dll` 随包分发。
- `ai/native/bin/libtgn_native.*.dll` 为本仓库源码（`ai/native/src/`）的编译产物。

## 说明 / Note

游戏内置的**主题配色、棋盘几何、AI 权重（含 `ai/tgn_weights.*`、`ai/tgn.onnx`）、音乐合成**均由本仓库代码训练或在运行期生成，
不含外部美术或音频素材，因此不涉及额外授权。
Themes, board geometry, AI weights (`ai/tgn_weights.*`, `ai/tgn.onnx`) and music are all
trained or generated at runtime by the code in this repository; no external art or audio
assets are bundled.
