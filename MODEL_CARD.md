# 模型卡 · TGN（Tile Graph Net / 天工）

> 本仓库的核心产物。游戏（Godot 工程 `game/`）是它的参考实现与演示。

## 基本信息

| 项 | 值 |
|---|---|
| 名称 | TGN（Tile Graph Net），中文名「天工」 |
| 版本 | gen 41（内部代号 **P4b**） |
| 任务 | 平面镶嵌图上的围棋（图围棋）：**策略**（每点落子 + 停一手）、**价值**（当前行棋方胜率 / 目差）、**归属**（每点终局归属） |
| 模型文件 | `ai/tgn.onnx`（1,945,364 B，动态拓扑，ONNX opset 17）<br>`ai/tgn_weights.bin`（1,885,944 B，89 个张量 / 471,486 个 float32）+ `ai/tgn_weights.json`（索引与超参） |
| 参数量 | 471,486（约 0.47 M） |
| 训练框架 / 推理 | PyTorch（训练）→ ONNX Runtime 1.20.1 CPU（原生推理，2~4 ms/次）；无 ONNX 时可回退纯 GDScript 前向（约 2~3 s/次） |
| 训练数据 | **纯自对弈**，零人类棋谱、零人类特征工程网络 |
| 覆盖盘型 | 训练与选代都只在 13×13 档彭罗斯盘 `penrose_m`（n=170 格）上；ONNX 拓扑输入是动态的（按 n 传入），170 / 360 点的盘都能跑，但**只在 170 点上验证过棋力** |
| 授权 | MIT（与仓库代码一致） |
| SHA-256 | `tgn.onnx` `58fc3e3f85467ef31e0ed29bf9e1b5b5d93d98834d474c48c7e8aa1818dd4ba9`<br>`tgn_weights.bin` `0a015dfc11d8014f5fd9b7335a9df1fc5d5a6a2dd4b62b312baa2b9ea8396d23` |

## 为什么是图网络

瓷砖围棋的棋盘是一张**非周期密铺的对偶图**：节点 = 一块瓷砖，边 = 共享边，**度在 2~6 之间浮动**
（`penrose_m` 的度谱 = 2:20，3:10，4:140）。没有可平移的"行 / 列"，普通卷积的固定邻域模板会静默出错。

所以 TGN 不学任何位置嵌入（没有"第几行第几列"的 embedding），位置与形状全部走**结构量**：
到边距离、径向、面积、跳数分箱偏置、2 跳邻域占比等。同一套权重因而可以**直接吃别的盘型**（另一张 n 不同、
度谱不同的图），只要把邻接与跳数矩阵换掉。

## 输入

**每砖 28 维**（`ai/training/tg_feat.py::FEATS`）：

| 组 | 特征 |
|---|---|
| 占位 / 气 | `own`, `opp`, `empty`, `own_libs`, `own_size`, `own_atari`, `opp_libs`, `opp_size`, `opp_atari` |
| 落子后果（按当前行棋方） | `mv_libs`, `mv_caps`, `mv_self_atari`, `mv_connect`, `mv_ko`, `mv_legal` |
| 图结构 | `d_own`, `d_opp`（到最近己 / 对方子的跳数）, `deg`, `rim`, `d_rim`, `radial`, `area` |
| 势场 | `phi16`, `phi64`（两套尺度的 φ 场）, `r1_own`, `r1_opp`, `r2_own`, `r2_opp`（1 / 2 跳邻域占比） |

**全盘 7 维**（`GLOBALS`）：`ply`, `empty_frac`, `stone_diff`, `komi`, `side`, `own_atari_cnt`, `opp_atari_cnt`。

**拓扑**（三个非特征输入）：`adj`（n×deg_max 邻接表）、`nb`（邻接掩码）、`dist`（n×n 跳数分箱矩阵，13 档）。

特征全部由 `ai/training/tg_feat.py`（Python，训练侧）与 `ai/gd/tgn_feat_gd.gd`（GDScript，游戏侧）**同源两实现**，
并靠黄金局面逐项对拍（见下「对拍」）。

## 结构

```
x (n×28), g (7)  ──►  Linear 96  +  g 广播相加
                        │
                 5 × LocalBlock   （邻域注意力：只在共享边的邻居上做 softmax，4 头，FFN 192，GELU + LayerNorm）
                        │
                 1 × GlobalBlock  （全图注意力：13 档跳数分箱的 Graphormer 式偏置，2 头）
                        │
                  LayerNorm(d=96)
                  ┌─────┼──────────────┐
               policy   value          ownership
          (逐点 + 停手)  (tanh 胜率)     (逐点归属)
```

- **LocalBlock**：边上的注意力（`h_i` 对 `h_j (j∈N(i))` 打分，加边特征 / 位置不依赖），管气、连接、切断、打吃这类局部关系。
- **GlobalBlock**：对所有点做注意力，key 里加 `dist_bin(i,j)` 的可学习偏置（13 个分箱），管全盘势力。
- **三个输出头**：
  - `logits`（n+1 维）：n 个落点的策略 logit + 第 n 位的停一手（pass）；
  - `value`（1 维，`tanh`）：当前行棋方的胜负（后期平局归零、用 `tanh(目差/20)` 回归）；
  - `own`（n 维）：每块瓷砖的终局归属（逐点稠密监督）。
- 网络结构定义：`ai/training/tg_net.py`（PyTorch） / `ai/gd/tgn_net.gd`（GDScript 前向） / `ai/native/src/tgn_backend.cpp`（ONNX Runtime 推理）。

## 训练方法

**AlphaZero 式自对弈循环，从随机权重起步**（详见根 README 的「天工（TGN）是怎么训出来的」）。

| 项 | 取值 |
|---|---|
| 自对弈 | PUCT，每手 `sims=512`（gen 41），根节点 Dirichlet 噪声 α=0.3、ε=0.25，前 20 手带温度 |
| 贴目 | 固定 `komi=8`（由 gen39 在 K=0/4/8/12 各 64 局标定出的五五开点，K=8 黑率 50.0%） |
| 训练样本 | 最近 `buffer=8` 代局面，每代 64 局 × 约 13,000 局面（gen 41 均值 204 手/局） |
| 损失 | `CE(π) + MSE(z) + 0.3·MSE(ownership) + 0.5·eye_aux`（第 37 代起加眼位辅助头） |
| 优化器 | AdamW，lr 2e-4（后期），每代 2 epoch，batch 128，device CPU |
| 选代 | 每代与固定参照、前一代做成对换色评测（240 局 / 对），不进则退回旧权重 |
| 谱系 | gen 0 → gen 40（共 41 代，见 `ai/tgn_weights.json` 的 `meta.hist`） |

**关键训练发现（README 里展开）**：`top1`（策略 argmax 与 512-sim 搜索访问分布的一致率）从 gen0 的 0.21 升到 gen40 的 0.977；
策略损失 3.36 → 0.19；价值损失 0.75 → 0.077。弱代 replay / 外部对局混训均掉点，replay 只保留强代。

## 评测

- **gen 41 对前代**（240 局/对，同种子，双方 eye_mask）：对 gen39 胜率 **56.25%**，对 gen42 **54.17%**（标准误约 3.2 pp）。
- **贴目标定基线**（gen39，单前向 + PUCT 128 sims，64 局/贴目）：K=0 → 黑率 6.2%；K=4 → 54.7%（56 和）；K=8 → **50.0%**；K=12 → 95.3%。
- **推理耗时**：原生 ONNX 前向 2~4 ms/次（8 线程，实测 logits/value/own 与 PyTorch 最大绝对误差 < 5e-6）；特征构造约 3 ms；
  纯 GDScript 前向约 2~3 s/次。
- 游戏里每手只做**一次前向**（不再搜索）：策略头 argmax + 停手门 + 眼位掩码（跳过四邻皆己色的单点眼）。

## 对拍（移植正确性）

- `ai/gd/tgn_net.gd`（GDScript）与 `ai/native`（ONNX Runtime）都必须与 PyTorch 输出一致：
  6 个固定黄金局面（`tgn_golden.json`），特征误差 ≤ 1e-4，`logits / value / own` 误差 ≤ 1e-3。
- 拓扑/特征双实现：`ai/training/tg_feat.py`（Python）↔ `ai/gd/tgn_feat_gd.gd`（GDScript）逐项比对。

## 已知限制

1. **棋力**：业余级，不是段位强度；训练只覆盖 `penrose_m` 170 格。换更大盘（`penrose_l` 360 格）模型能跑
   但不保证强 —— 它只在 170 点的对局分布上学过。
2. **不打搜索**：游戏内推理只做单次前向；512 sims 的 PUCT 搜索只存在于训练/评测管线（`ai/training/`）。
3. **贴目敏感**：价值头是在固定 komi=8 下训的；其它贴目下 value 的绝对值没有校准过。
4. **规则口径**：按 `rules_kernel.gd` 的图围棋规则（四邻=共享边、无眼位强制、位置 superko、面积分 + 提子数），
   与任何桌面围棋变体规则不可直接互换。
5. **模型文件两套并存**：`tgn.onnx`（原生后端）与 `tgn_weights.bin`（GDScript 回退）为同一代权重（gen 41）的两种导出格式；
   若只改其中一份，回退路径会偏旧 —— 改模型时两份一起重新导出（`ai/training/_export_tgn_onnx.py` 与 `_export_tgn_for_gd.py`）。

## 引用与联系

如果这个模型对你的研究有用，请引用本仓库：

```
Tilingo-TGN / TGN (Tile Graph Net) — https://github.com/Xiran-D/Tilingo-TGN
```

问题与改进方向见 README「🎯 来做这个 AI 吧」以及「训练死路」清单（那些结论请别再花算力重做）。
