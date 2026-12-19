# Tilingo-TGN · 天工（TGN）· 瓷砖围棋

中文 | [English](README.en.md)

**Tilingo** = *tiling* + *go*：在**非周期密铺**棋盘上下的围棋。没有角，没有边，每一格的邻居数都不一样。

仓库名 **Tilingo-TGN** = 游戏 Tilingo + 模型 TGN（天工）。

这个仓库的主角是 **天工（TGN，Tile Graph Net）** —— 一个为任意平面镶嵌图设计的围棋神经网络（约 0.47 M 参数），
AlphaZero 式纯自对弈从零训出，一次前向 2~4 ms 下一手。模型权重、推理示例、C++ 原生加速、训练管线都在本仓库；
根目录的 Godot 4.8 工程（`game/`）是它的参考实现与演示。MIT 开源。

![主菜单](docs/screenshot-menu.png)

![对局](docs/screenshot-board.png)

---

## 模型一览

| | |
|---|---|
| 名称 | 天工 / **TGN（Tile Graph Net）**，当前部署 gen 41（P4b） |
| 任务 | 密铺图上的围棋（图围棋）：**策略**（每点落子 + 停一手）、**价值**、**终局归属** 三头输出 |
| 输入 | 每砖 28 维特征 + 全盘 7 维 + 拓扑（邻接掩码、13 档跳数分箱）|
| 结构 | d=96、4 头、FFN 192：**5 层邻域图注意力 + 1 层跳数偏置全局注意力**；无位置嵌入，全走结构量 |
| 参数 / 体积 | 471,486（0.47 M）；`ai/tgn.onnx` 1.9 MB，`ai/tgn_weights.bin` 1.9 MB |
| 训练 | **纯自对弈**（PUCT，512 sims），零人类棋谱；从随机权重到 gen 41；损失 `CE(π) + MSE(z) + 0.3·MSE(own) + 眼位辅助` |
| 推理 | `ai/native/` C++ GDExtension + ONNX Runtime 1.20.1 CPU：**2~4 ms/次**；缺扩展时自动回退纯 GDScript（2~3 s/次）|
| 训练管线 | [`ai/training/`](ai/training/README.md)：14 个 Python 文件 + 20 张盘的拓扑 JSON |
| 模型卡 | [MODEL_CARD.md](MODEL_CARD.md)（结构 / 数据 / 配方 / 评测 / 限制全在那） |

## 快速上手

### 只用模型：最小推理（不需要 Godot）

```bash
pip install numpy onnxruntime
python ai/infer/infer_demo.py                        # penrose_m 空盘：value + policy top-5
python ai/infer/infer_demo.py --moves 3,12,95 --board penrose_l --topk 8
```

```
盘 penrose_m: n=170 手数=0 行棋方=黑 贴目=8.0
value = +0.668（当前行棋方视角）
policy top-5：
             顶点 26   p = 0.1994
             顶点 7    p = 0.1994
             ...
```

一次前向 = `x (1,n,28)` + `g (1,7)` + `adj (n,D)` + `nb (n,D)` + `dist (n,n)` → `logits (1,n+1)`、`value (1,)`、`own (1,n)`。
`n` 与 `D` 是动态的：同一份 `tgn.onnx` 能吃任意点数的密铺盘。

### 重新训练（CPU 可跑，约 1 分钟先冒烟）

```bash
cd ai/training
pip install -r requirements.txt
python run_tilego.py train --board penrose_m --games 4 --sims 8 --gens 1 --positions 500 --batch 32 --device cpu --out out_smoke
```

正式配方与导出命令见 [`ai/training/README.md`](ai/training/README.md)。

### 打一局

到 [Releases](../../releases) 下载 `Tilingo-windows-x64.zip`，解压，双击 `Tilingo.exe` 即可。Windows 10/11 64 位；
存档在 `%APPDATA%/Godot/app_userdata/瓷砖围棋/`。

---

## 天工（TGN）是怎么训出来的

**网络结构** —— PyTorch 训练，导出 ONNX / float32 两个版本：

- **节点 = 一块瓷砖，边 = 共享边**（度 2~6，没有可平移的网格）⇒ 主干是图注意力；不放任何
  "第几号砖 / 第几行"的可学习位置嵌入，位置信息全部走**结构量**（跳数偏置、到边距离、径向），
  所以同一套权重能直接吃别的盘型。
- `d=96`、4 头、FFN 192：**5 层邻域边注意力**（每个点只在自己的邻居上做 softmax，管气/连接/切断）
  + **1 层跳数偏置的全图注意力**（13 个跳数分箱的 Graphormer 式偏置，管全盘影响力）。
- **输入 = 每砖 28 维 + 全盘 7 维**。能精确算的量全部先算好当通道喂进去：气、块大小、打吃、
  落子后气数/提子数/自杀式打吃/连接/劫/合法掩码、到边距离、径向、面积比、两块 φ 场、邻域占比；
  全盘量是手数、空点比、子数差、贴目、行棋方、双方打吃数。网络不再重复造这些算子。
- **三个头**：policy（逐点 + 停手）、value（胜率；后期目标改为 `tanh(目差/20)`）、
  ownership（终局归属，逐格稠密监督，一局给 170 个标签）。

**训练** —— AlphaZero 式自对弈循环，**从随机权重起步、零人类棋谱、零人类特征**：

1. 当前网络 + PUCT（每手 `sims` 次模拟、根节点加 Dirichlet 噪声、前 20 手带温度）自对弈
   `games` 局：每手记局面、访问分布 π，终局记胜负 z、目差与归属；
2. 从最近 `buffer`（8）代的局面里均匀抽样、当场重算特征；损失
   `CE(π) + MSE(z) + 0.3·MSE(ownership)`（另有眼位辅助头 `w_eye=0.5`）；
   AdamW、每代 2 epoch、批 128；
3. 每代与固定参照和前一代做**成对换色**评测（240 局/对），不进则退回旧权重。

**训练谱系**（全部在 13×13 彭罗斯 `penrose_m`，170 格上）：

- 第 0~21 代：96 局/代 × 48 sims，lr 2e-3 —— `top1`（策略与搜索访问的一致率）0.21 → 0.80，
  22 代共 2112 局从随机权重起步，平均手数 210 → 179；
- 之后逐步加深搜索、缩小学习率；第 37 代起加眼位辅助头；
- 第 41 代（P4b，最终部署）：64 局/代 × 512 sims，lr 2e-4，**固定贴目 komi=8**（komi=0/4/8/12
  各 64 局标定出来的五五开点），价值头用目差回归；对前代 gen39 / gen42 的 240 局/对胜率
  56.25% / 54.17%（标准误约 3.2 个百分点，方向一致但不算压倒性）。

**导出与对拍**：

- `ai/tgn_weights.bin`（89 个张量、float32 小端，约 1.9MB）+ `ai/tgn_weights.json`（索引与超参）
  给纯 GDScript 前向（`ai/gd/tgn_net.gd`）用；`ai/tgn.onnx`（约 1.9MB，动态拓扑）给原生后端用。
- `ai/native/` 是 C++ GDExtension：用 ONNX Runtime 1.20.1 CPU 跑前向，**2~4 ms/次**
  （GDScript 前向约 2~3 秒/次）；扩展或模型缺失时自动退回 GDScript。
- 移植有对拍闸门（`_tgn_gate.gd`）：同一批 6 个黄金局面，特征误差 ≤1e-4、logits/value/own ≤1e-3，
  两边都过才算数。
- 游戏内每手只做**一次**前向：策略头 argmax + 停手门（空点 ≤ max(4, 8%·n)）+ 眼位掩码（跳过四邻皆己色的单点眼），
  不做搜索 —— 48 sims 的搜索版在 Python 侧测过，单前向版才是能实时下的量级。

### 天工训练里试过没用的（别再花算力）

- **天工的数据别乱掺。** 外部对局数据（"只取胜局"或全部胜负）训练 1 代都不如同预算纯自对弈；
  把历史弱代的 replay 累积进 buffer 会稀释强代分布（实测反而掉点）。**replay 只留强代。**
- **P4（128 局 × 128 sims）输给 P4b（64 局 × 512 sims）**：数据翻倍但 sims 减半 ⇒ 目标变浅，弃。
- **贴目必须固定在一个五五开点**（K=8）：K=0 / 12 时一方胜率极端失衡，价值头退化；宽范围随机化没带来收益。

---

## 🎯 来做这个 AI 吧

这是我把仓库开源出来、并且把重心放在模型上的**主要原因**。

TGN 的棋力目前是业余级，而且我很清楚它卡在哪 —— 该撞的墙我都撞过了，数据和结论都留在这个仓库里。你需要的东西全在：

| 你要的 | 在哪 |
|---|---|
| 模型本体 | `ai/tgn.onnx`、`ai/tgn_weights.bin/.json` |
| 模型卡 | [MODEL_CARD.md](MODEL_CARD.md) |
| 训练代码 | `ai/training/`（`run_tilego.py` 是总入口）|
| 训练特征 / 规则内核 | `ai/training/tg_feat.py`、`tg_core.py`、`tg_fast.py` |
| 网络定义 | `ai/training/tg_net.py` ↔ `ai/gd/tgn_net.gd`（GDScript 前向）↔ `ai/native/src/`（C++）|
| 游戏内走子策略 | `ai/gd/ai_engine_tgn.gd` |
| 原生加速 | `ai/native/`（C++ GDExtension + ONNX Runtime，源码与预编译 DLL 都在）|
| 传统启发式引擎 | `ai/gd/ai_engine.gd`（约 5500 行 MCTS + 启发式，所有旋钮是顶部 `@export`）、`ai/gd/ai_engine_liushui.gd` |
| 自弈 / A-B 仪器 | `game/game.gd` 里的 `--aispec` / `--aiprof` / `--aibud` |

### 五分钟上一次实验（传统引擎的调参仪器）

```bash
# 两个版本的引擎互下 16 局（自动换色配对），只差一个参数
godot --headless --path . -- --aispec=r16:pw100:a=count_prisoners=false:b=count_prisoners=true
```

`a=` 与 `b=` 各是一组"参数名=值"的覆盖（多组用 `,` 分隔），冒号分隔 token。跑完直接给胜率、目差、时间比。可复现（有种子）、可配对（同局换色），不用手工摆棋。

### 我先替你把死路标出来（传统启发式引擎）

以下是我实测过的结论，**别再花时间**：

- **算力已经饱和。** 时间预算 200ms → 400ms（多花 1.64× 时间），32 局换色打 **16:16**。加线程同理（53.1%，z=0.35）。
- **评估里"影响/势力"那一项是承重墙。** 关掉它胜率掉到 **15.6%**（单线程 80.6% / 生产口径 84.4%，两批独立种子一致）。别动它。
- **死子修正闸门、提子奖励、全盘扫描** 三样都试过，A/B 全是噪声（提子项合并 56 局 z=−0.27），默认值已是最优。
- **评估半径**（影响扩散距离）四个方向全试完：7 格最优，收窄或放大都只有害处。

真正剩下的只有一件事：**评估函数的"形状"** —— 不是算力、不是噪声、不是搜索宽度。

### 我会想看的方向

1. **把天工的搜索加回来。** 游戏里只做一次前向；512 sims 的 PUCT 搜索版还在 `ai/training/` 里，只是慢。把它做快/做轻是清楚的路。
2. **继续训练**：重点应放在对局强度、停手规则和数据质量上；换更大盘 / 别的盘型（动态拓扑 ONNX 已经能吃）。
3. **更好的终局评估 / 数子口径**：现在数子很朴素。
4. **任何能让评估更懂密铺棋形的东西。** 这是这盘棋真正有意思的地方。

### 提交前请读这一句

**16 局不足以定结论。** 8 局换色配对的 95% 置信区间大约是 **[38%, 82%]** —— 你会先看到"68.8% 大胜"，下一批掉回 43.8%。

**要报结论：至少三批独立种子，|z| ≥ 3 且目差同向。**

---

## 仓库结构

```
.
├── ai/                        ★ 模型包（本仓库的主角）
│   ├── tgn.onnx                   部署权重：ONNX，动态拓扑，1.9 MB
│   ├── tgn_weights.bin/.json      同一份权重给 GDScript 前向（89 张量 / 471,486 参数）
│   ├── README.md                  模型包说明
│   ├── infer/infer_demo.py        最小推理示例（Python + onnxruntime）
│   ├── gd/                        游戏内 AI 代码：tgn_net / tgn_feat_gd / ai_engine* / nn_value
│   ├── native/                    C++ GDExtension（ONNX Runtime 1.20.1 CPU）源码 + 预编译 DLL
│   └── training/                  训练最小复现集（自对弈 / 训练 / 导出 / 20 张盘拓扑）
├── game/                      游戏本体（Godot 4.8 GDScript，参考实现）
│   ├── *.gd  menu.tscn  game.tscn    对局 / 菜单 / 规则内核 / 主题 / 音乐 / 存档…
│   ├── art/  audio/  themes/
├── docs/                      截图
├── project.godot              Godot 工程壳（autoload 指向 game/）
├── export_presets.cfg         Windows Desktop / Windows Desktop (Lite)
├── MODEL_CARD.md              模型卡
├── README.md / README.en.md
├── THIRD-PARTY-NOTICES.md  ·  LICENSE
└── .github/workflows/release.yml   tag 触发导出 Lite 包并发布 Release
```

`ai/training/dump_boards.gd` 是唯一会反向读游戏的东西：离屏实例化 `game/game.tscn` 把 20 张盘的邻接表 dump 成
`ai/training/boards/*.json`（盘面几何真源永远在游戏生成器里）。

## 游戏本体（参考实现）

### 盘型

| 盘型 | 结构性来源 | 菜单项 |
|---|---|---|
| 彭罗斯 | Penrose P3 菱形密铺（Robinson 三角形替换法生成） | 固定 / 随机 |
| 立方体 | 每 3 块菱形拼成正六边形，再排成蜂窝大盘 | 固定 / 随机 |
| 筝形 | 每 3 块筝形钝角相对拼成等边三角形，三角形再密铺 | 固定 |
| 雪花 | Ammann–Beenker 密铺（八格网对偶），盘心 8 块锐角共点 | 固定 / 随机 |
| 七曜 | 七格网对偶 → 七重旋转对称菱形密铺（三种菱形） | 固定 / 随机 |
| 向日葵 | 九格网对偶 → 九重旋转对称菱形密铺（四种菱形 20°/40°/60°/80°，盘心正九角星） | 固定（小 92 / 中 126 格） |

大小三档统一对标 9×9 / 13×13 / 19×19（各盘实际格数略有差异，如立方体 57/183/381、雪花 72/144/408）。
带「随机」的盘型在同一大小档下**每局现场生成一张形状不同的盘**（格数仍吃大小档）；筝形与向日葵没有随机项。

规则照围棋来：气、连通块、提子、打劫、超级劫、数子。邻接按**共享边**定义 —— 所以"一眼"的形状是三角形/四边形/五边形混着的，方格盘上的棋形直觉到这里全部失效。

四个 AI 对手：

| 名字 | 是什么 |
|---|---|
| 天工 | TGN 神经网络（`ai/gd/ai_engine_tgn.gd` + `ai/tgn.onnx` / `ai/tgn_weights.*`） |
| 磐石 | 主启发式引擎，MCTS + 评估（三档难度） |
| 疾风 | 更激进的变体 |
| 流水 | 另一套搜索结构，用于交叉验证 |

### 精简版（Lite）刻意砍掉了什么

`Windows Desktop (Lite)` 预设（`custom_features="lite"`）是唯一发布形态：

| 砍掉 | 原因 |
|---|---|
| 联机对战 | 依赖 Steam SDK，要账号体系与大厅服务 |
| 棋谱 / 复盘 / 死活题库 | 完整版功能，与"下一盘棋"无关 |
| 关卡 / 教程 /《釉谱》 | 完整版内容：九道内建教程关、题库编辑器与剧情线 |
| 主题切换 | 只留一套「经典」配色（宣纸） |

留下的是：**棋盘 + 规则 + AI**。完整版（12 套主题、棋谱复盘、死活题/关卡、Steam 联机）留给 Steam 版。

## 从源码跑 / 构建发布包

需要 **Godot 4.8**（GL Compatibility，无 C#、无编译步骤）。

```bash
git clone https://github.com/Xiran-D/Tilingo-TGN.git
cd Tilingo-TGN
godot --path .
```

主场景 `game/menu.tscn`；直接进对局：`godot --path . res://game/game.tscn`。

仓库**不含 Steam SDK**（`game/addons/godotsteam/`、`steam_api64.dll` 等已在 `.gitignore` 排除）。`game/steam_net.gd` 全程反射调用，插件缺失时只是 `is_available()` 返回 false，游戏照常运行 —— 精简版本就不显示联机入口。

打 tag 触发 GitHub Actions 导出并发布；本地手动导出：

```bash
godot --headless --path . --export-release "Windows Desktop (Lite)" dist/Tilingo.exe
```

> 原生后端（`ai/native`）的 DLL 必须按 pck 里的 `res://` 相对路径摆在 exe 同级的 `ai/native/bin/` 下，
> 导出模板按"exe 目录 + 去 `res://` 的相对路径"找库；平铺在 exe 旁边无效。CI 的打包步骤已按此处理。

## 已知限制

- 只有 Windows 预设，Linux/macOS 需自行加导出预设
- AI（天工与启发式引擎）是业余级，不追求段位强度
- 天工只在 `penrose_m`（170 格）上训练过，其它盘型能跑但不保证棋力
- 移动端竖屏布局已暂停开发

## 授权

代码与模型权重均为 MIT，见 [LICENSE](LICENSE)。

随包字体 **霞鹜文楷 LXGW WenKai**：SIL Open Font License 1.1，详见 `game/art/font/README.md`。

引擎 **Godot Engine** 4.8：MIT；天工原生后端随包的 **ONNX Runtime** 1.20.1：MIT。

第三方资产的完整声明见 [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md)。
