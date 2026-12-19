# ai/ — 天工（TGN）模型包

这个目录就是这个仓库的主角：**为任意平面镶嵌图设计的围棋神经网络**，以及它的推理、原生加速、训练管线。
根目录的 Godot 工程（`game/` + `project.godot`）是它的参考实现与演示程序。

模型卡（输入 / 结构 / 训练配方 / 评测 / 限制）：[../MODEL_CARD.md](../MODEL_CARD.md)

## 目录

| 路径 | 内容 |
|---|---|
| `tgn.onnx` | 部署权重（ONNX，1.9 MB，动态拓扑：`x,g,adj,nb,dist → logits,value,own`） |
| `tgn_weights.bin` + `tgn_weights.json` | 同一份权重的 float32 拼接 + 索引（89 张量 / 471,486 参数），给纯 GDScript 前向用 |
| `value_weights.json` + `value_golden.json` | 早期价值网络（`nn_value.gd`）的权重与对拍样本，保留兼容用 |
| `taunts.json` | AI 台词库（游戏侧用） |
| `infer/infer_demo.py` | **最小推理示例**：只需 Python + onnxruntime，不碰 Godot |
| `gd/` | 游戏内推理实现（GDScript）：`tgn_net.gd`（前向 + 原生后端调度）、`tgn_feat_gd.gd`（特征）、`ai_engine_tgn.gd`（走子策略）、`ai_engine.gd` / `ai_engine_liushui.gd`（传统启发式引擎）、`nn_value.gd`（旧价值网） |
| `native/` | C++ GDExtension（ONNX Runtime 1.20.1 CPU 推理，2~4 ms/次）—— 源码、CMake 工程、预编译 DLL、重建说明都在里面 |
| `training/` | 训练最小复现集：AlphaZero 式自对弈 + 训练循环 + 特征/规则 numpy 内核 + 导出脚本 + 20 张盘的拓扑 JSON |

## 一分钟跑推理

```bash
pip install numpy onnxruntime
python ai/infer/infer_demo.py                       # penrose_m 空盘：打印 value 与 policy top-k
python ai/infer/infer_demo.py --moves 3,12,95 --board penrose_l --topk 8
```

`infer_demo.py` 直接读 `ai/tgn.onnx`，特征/拓扑复用 `ai/training/`；
一次前向的输入是每砖 28 维特征 + 全盘 7 维 + 三个拓扑矩阵（见 MODEL_CARD.md「输入」）。

## 游戏内怎么用它

```
game/game.gd   ──(天工档)──►  ai/gd/ai_engine_tgn.gd  (TGNAI)
                                     │
                                     ▼
                              ai/gd/tgn_net.gd  (TGNNet.forward)
                                 ├─ 有 native 扩展且 ai/tgn.onnx 在 → ONNX Runtime 2~4 ms
                                 └─ 否则 → 纯 GDScript 前向（ai/tgn_weights.bin，2~3 s，自动回退）
                                     │
                              ai/gd/tgn_feat_gd.gd  (特征构造，与 training/tg_feat.py 同源)
```

每手只做**一次前向**：策略头 argmax + 停手门（空盘 ≤ max(4, 8%·n)）+ 眼位掩码；不做搜索。

## 重新训练 / 导出

见 [`training/README.md`](training/README.md) 与 [`native/README.md`](native/README.md)。
两个导出脚本会把产物写回本目录（`tgn.onnx`、`tgn_weights.bin/.json`），改模型时**两份一起重新导出**。

## 第三方许可

- ONNX Runtime 1.20.1 — MIT（随包 DLL 在 `native/bin/`）
- 权重与训练脚本均为本仓库自产 — MIT
