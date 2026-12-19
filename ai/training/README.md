# ai/training — TGN 最小复现集

从零训练天工（TGN）所需的全部 Python 代码 + 20 张盘的游戏真源拓扑。
不依赖 Godot：规则、特征、自对弈、训练、导出都是纯 Python（numpy / torch）。

## 文件

| 文件 | 作用 |
|---|---|
| `run_tilego.py` | **总入口**：`train` / `eval` / `transfer` 三个子命令 + 全部 CLI 参数 |
| `tg_core.py` | 规则引擎（`Topo` 图结构 / `Pos` 局面：气、提子、superko、面积分）与 `load_boards()` |
| `tg_fast.py` | 规则 + 特征内核的 numpy（可选 numba 加速）向量化版本 |
| `tg_feat.py` | 特征定义：`FEATS`（28 维/砖）与 `GLOBALS`（7 维/盘） |
| `tg_net.py` | 网络：`TGN`（5 层 LocalBlock + 1 层 GlobalBlock + policy/value/ownership 三头） |
| `tg_selfplay.py` / `tg_mcts.py` | 自对弈与 PUCT 搜索（Dirichlet 噪声、温度、眼位掩码） |
| `tg_train.py` | `Trainer`：缓冲区、损失（CE + MSE + ownership + 眼位辅助）、优化器、存盘 |
| `tg_arena.py` / `tg_baselines.py` / `tg_prior.py` | 对战评测、基线对手、先验工具 |
| `_ld_geom.py` | 死活几何（眼位辅助头 / 掩码用），纯 Python |
| `_export_tgn_onnx.py` | 把 ckpt 导成 `ai/tgn.onnx`（动态拓扑）并与 PyTorch 对拍（误差 > 1e-3 报错） |
| `_export_tgn_for_gd.py` | 把 ckpt 导成 `ai/tgn_weights.bin` + `.json`（GDScript 前向用） |
| `dump_boards.gd` / `.tscn` | 从游戏真源导出盘拓扑 JSON 的无头探针（`boards/` 由它生成） |
| `boards/dump_*.json` | 20 张盘（penrose / cube / kite / snow / hepta / nona × 大中小）的邻接/几何，训练读这里 |

## 安装

```bash
pip install -r requirements.txt      # torch(CPU 即可) + numpy + onnx + onnxruntime（numba 可选，装了 tg_fast 自动加速）
```

## 快速验证（CPU，约 1 分钟）

```bash
cd ai/training
python run_tilego.py train --board penrose_m --games 4 --sims 8 --gens 1 --positions 500 --batch 32 --device cpu --out out_smoke
```

会在 `out_smoke/` 产出 `model.pt`、`metrics.json`，并打印每代的自对弈局数、均手数、`top1` 与三项损失。

## 正式训练（AlphaZero 式）

```bash
python run_tilego.py train --board penrose_m --games 64 --sims 512 --lr 2e-4 --komi 8 \
  --val-target margin --w-own 0.3 --w-eye 0.5 --eye-target --eye-guard \
  --out out --verbose
```

长跑用 `--resume out/model.pt` 续训；跨作业断点用 `--replay <pkl>` / `--replay-out`；
常用旋钮都在 `run_tilego.py` 的 `base_parser()`：`--dim`(96) `--local-layers`(5) `--global-layers`(1)
`--heads`(4) `--batch`(128) `--epochs`(2) `--buffer`(8) `--dir-alpha`(0.3) `--dir-eps`(0.25)
`--temp-plies`(20) `--komi-range` `--open-plies` `--anchor` 等。

评测与迁移：

```bash
python run_tilego.py eval     --board penrose_m --ckpt out/model.pt --pairs 8 --sims 128
python run_tilego.py transfer --ckpt out/model.pt --boards penrose_l,cube_m,snow_m
```

## 导出回游戏

```bash
python _export_tgn_onnx.py  <ckpt.pt>    # → ai/tgn.onnx，并把 PyTorch 与 ONNX 逐输出对拍（写 ai/training/onnx_check.json）
python _export_tgn_for_gd.py <ckpt.pt>   # → ai/tgn_weights.bin + ai/tgn_weights.json（GDScript 回退前向）
```

**两份都要重新导出**：原生后端用 `tgn.onnx`，无原生扩展时游戏回退到 `tgn_weights.bin`。

## 重新生成盘拓扑（换盘型 / 换尺寸档时）

```bash
# 在仓库根执行（Godot 4.8，无头）
godot --headless --path . res://ai/training/dump_boards.tscn -- --outdir=ai/training/boards
```

它离屏实例化 `res://game/game.tscn`，只调 `_apply_board_size()` + `generate_board()` 读邻接表 ——
盘面几何的真源永远是游戏生成器，不在 Python 里重算。

## 已知口味

- `tg_core.load_boards()` 只读本目录下 `boards/dump_*.json`；删了就没有盘可训。
- 训练用固定 `komi=8`（由 gen39 在 K=0/4/8/12 各 64 局标定出的五五开点）。
- 外部对局混训 / 历史弱代 replay 实测掉点（见根 README「死路」），默认配置里没有它们。
