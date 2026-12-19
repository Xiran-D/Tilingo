# Tilingo-TGN — Tiangong (TGN)

[中文](README.md) | English

**Tilingo** = *tiling* + *go*: Go played on **aperiodic tilings**. No corners. No edges. Every cell has a different number of neighbours.

The repo name **Tilingo-TGN** = the game *Tilingo* + the model *TGN*.

The star of this repository is **Tiangong (TGN, Tile Graph Net)** — a small Go neural network
(~0.47 M parameters) for arbitrary planar tilings, trained from scratch by AlphaZero-style
self-play, running one forward pass in 2–4 ms inside the game. Weights, an inference demo,
a C++ native backend and the whole training pipeline live here; the Godot 4.8 project in
`game/` is the reference implementation and demo. MIT licensed.

![Main menu](docs/screenshot-menu.png)

![Game](docs/screenshot-board.png)

---

## The model at a glance

| | |
|---|---|
| Name | Tiangong / **TGN (Tile Graph Net)** — shipped generation 41 (P4b) |
| Task | Go on tiling graphs: **policy** (per-cell move + pass), **value**, **ownership** |
| Inputs | 28 per-tile features + 7 global features + topology (neighbour mask, 13-hop distance bins) |
| Architecture | d=96, 4 heads, FFN 192: **5 local neighbour-attention blocks + 1 hop-biased global attention block**; no positional embeddings, all geometry via structural features |
| Size | 471,486 parameters (0.47 M); `ai/tgn.onnx` 1.9 MB, `ai/tgn_weights.bin` 1.9 MB |
| Training | **Pure self-play** (PUCT, 512 sims), zero human games; loss `CE(π) + MSE(z) + 0.3·MSE(own) + eye aux` |
| Inference | `ai/native/` C++ GDExtension + ONNX Runtime 1.20.1 CPU: **2–4 ms/forward**; falls back to pure GDScript (2–3 s) when the extension is absent |
| Training code | [`ai/training/`](ai/training/README.md): 14 Python files + board topology JSONs for 20 boards |
| Model card | [MODEL_CARD.md](MODEL_CARD.md) (architecture / data / recipe / evals / limits) |

## Quick start

### Model only: minimal inference (no Godot needed)

```bash
pip install numpy onnxruntime
python ai/infer/infer_demo.py                        # empty penrose_m: value + policy top-5
python ai/infer/infer_demo.py --moves 3,12,95 --board penrose_l --topk 8
```

```
盘 penrose_m: n=170 手数=0 行棋方=黑 贴目=8.0
value = +0.668（当前行棋方视角）
policy top-5:
             顶点 26   p = 0.1994
             顶点 7    p = 0.1994
             ...
```

One forward pass = `x (1,n,28)` + `g (1,7)` + `adj (n,D)` + `nb (n,D)` + `dist (n,n)` → `logits (1,n+1)`, `value (1,)`, `own (1,n)`.
`n` and `D` are dynamic: the same `tgn.onnx` works on any tiling graph.

### Retrain (CPU, ~1 minute smoke)

```bash
cd ai/training
pip install -r requirements.txt
python run_tilego.py train --board penrose_m --games 4 --sims 8 --gens 1 --positions 500 --batch 32 --device cpu --out out_smoke
```

Full recipe and export commands: [`ai/training/README.md`](ai/training/README.md).

### Play

Grab `Tilingo-windows-x64.zip` from [Releases](../../releases), unzip, run `Tilingo.exe`. Windows 10/11 x64; saves live in `%APPDATA%/Godot/app_userdata/瓷砖围棋/`.

---

## How Tiangong (TGN) was trained

**Architecture** — trained in PyTorch, exported as ONNX and as raw float32:

- **Nodes = tiles, edges = shared edges** (degree 2–6, no translational grid) → the backbone is graph attention;
  no learned "row/column" positional embedding. Geometry enters only as **structural features**
  (hop-distance bias, distance-to-rim, radial, area), so the same weights can be fed another board type.
- `d=96`, 4 heads, FFN 192: **5 local edge-attention blocks** (softmax over a node's own neighbours —
  liberties, connection, cutting) + **1 global attention block** with Graphormer-style bias over
  13 hop bins (whole-board influence).
- **Inputs = 28 dims per tile + 7 global dims.** Every quantity that can be computed exactly is fed in as channels:
  liberties, group size, atari, post-move liberties / captures / self-atari / connection / ko / legality mask,
  distance to rim, radial, area fraction, two φ fields, 1- and 2-hop neighbourhood fractions; globals are ply,
  empty fraction, stone diff, komi, side to move, both sides' atari counts. The network does not re-invent these operators.
- **Three heads**: policy (per-cell + pass), value (win rate; later target `tanh(score_margin/20)`),
  ownership (terminal ownership, dense per-cell supervision, 170 labels per game).

**Training** — AlphaZero-style self-play, **starting from random weights, zero human games, zero human features**:

1. Current net + PUCT (`sims` simulations per move, Dirichlet noise at the root, temperature for the first 20 plies)
   plays `games` self-play games: each move records the position and visit distribution π; terminal gives win z,
   score margin and ownership;
2. Sample positions uniformly from the last `buffer` (8) generations, recompute features on the fly; loss
   `CE(π) + MSE(z) + 0.3·MSE(ownership)` (plus an eye auxiliary head `w_eye=0.5`);
   AdamW, 2 epochs per generation, batch 128;
3. Each generation plays a **colour-swapped paired** eval against a fixed anchor and the previous generation (240 games/pair);
   if it does not improve, the old weights are kept.

**Lineage** (all on 13×13 Penrose `penrose_m`, 170 cells):

- gens 0–21: 96 games/gen × 48 sims, lr 2e-3 — `top1` (agreement between policy argmax and search visit distribution)
  0.21 → 0.80; 2112 games in 22 generations from random init, average game length 210 → 179 moves;
- later: deeper search, lower lr; eye auxiliary head added from gen 37;
- gen 41 (P4b, shipped): 64 games/gen × 512 sims, lr 2e-4, **fixed komi = 8** (the 50/50 point calibrated by
  testing komi 0/4/8/12 at 64 games each), value head regresses score margin; vs gen39 / gen42 over 240 games per pairing:
  56.25% / 54.17% (std err ≈ 3.2 pp — same direction, not overwhelming).

**Export & parity gates**:

- `ai/tgn_weights.bin` (89 tensors, float32 little-endian, ~1.9 MB) + `ai/tgn_weights.json` (index + hyperparams)
  feed the pure GDScript forward (`ai/gd/tgn_net.gd`); `ai/tgn.onnx` (~1.9 MB, dynamic topology) feeds the native backend.
- `ai/native/` is a C++ GDExtension that runs the ONNX forward with ONNX Runtime 1.20.1 on CPU, **2–4 ms/forward**
  (GDScript forward ≈ 2–3 s); if the extension or the model is missing it falls back to GDScript automatically.
- A parity gate (`_tgn_gate.gd`) checks 6 golden positions: features ≤ 1e-4, logits/value/own ≤ 1e-3 on both sides.
- In-game each move is **one forward pass** only: policy argmax + pass gate (empty cells ≤ max(4, 8%·n)) + eye mask
  (skip single-point eyes surrounded by own colour). No search — the 48-sim search version was tested in Python;
  the single-forward version is what fits real-time.

### What was tried and did not work (don't spend compute again)

- **Don't mix external data into TGN.** External games (wins only or all) for one generation train worse than the same
  budget of pure self-play; accumulating old weak-generation replay into the buffer dilutes the strong distribution
  (measured: it drops). **Keep replay to strong generations only.**
- **P4 (128 games × 128 sims) lost to P4b (64 games × 512 sims)**: twice the data with half the sims ⇒ shallower targets.
- **Komi must be pinned at the 50/50 point** (K=8): at K=0 / 12 one colour wins overwhelmingly and the value head degrades.

---

## 🎯 Come build this AI

This is the main reason the repository is open source, and why it now puts the model front and centre.

TGN is roughly amateur strength, and I know exactly where it plateaus — I've hit those walls already. Everything you need is here:

| What you want | Where |
|---|---|
| Model files | `ai/tgn.onnx`, `ai/tgn_weights.bin/.json` |
| Model card | [MODEL_CARD.md](MODEL_CARD.md) |
| Training code | `ai/training/` (`run_tilego.py` is the entry point) |
| Features / rules kernel | `ai/training/tg_feat.py`, `tg_core.py`, `tg_fast.py` |
| Network definitions | `ai/training/tg_net.py` ↔ `ai/gd/tgn_net.gd` (GDScript) ↔ `ai/native/src/` (C++) |
| In-game move policy | `ai/gd/ai_engine_tgn.gd` |
| Native acceleration | `ai/native/` (C++ GDExtension + ONNX Runtime, source and prebuilt DLLs) |
| Heuristic engines | `ai/gd/ai_engine.gd` (~5500 lines, MCTS + heuristic eval, every knob is an `@export`), `ai/gd/ai_engine_liushui.gd` |
| Self-play / A-B tooling | `--aispec` / `--aiprof` / `--aibud` in `game/game.gd` |

### Run an experiment in five minutes (heuristic-engine tooling)

```bash
# Two engine variants play 16 games (colours auto-swapped), differing by one parameter
godot --headless --path . -- --aispec=r16:pw100:a=count_prisoners=false:b=count_prisoners=true
```

`a=` and `b=` each hold "param=value" overrides (comma-separated), tokens separated by colons. It reports win rate, score margin and time ratio at the end. Reproducible (seeded), paired (same game, swapped colours), no manual set-up.

### Dead ends, already marked for you (heuristic engine)

All measured here — **don't spend time on them again**:

- **Compute is saturated.** Time budget 200 ms → 400 ms (1.64× more time), 32 colour-swapped games: **16:16**. Threads likewise (53.1%, z=0.35).
- **The influence/territory term in evaluation is load-bearing.** Turning it off drops win rate to **15.6%** (single-thread 80.6% / production 84.4%, two independent seeds). Don't touch it.
- **Dead-stone gate, capture reward, full-board scan**: all three tried, all A/B noise (capture term pooled 56 games z=−0.27); defaults are optimal.
- **Evaluation radius** (influence diffusion distance): all four directions tried; 7 is optimal, narrower or wider only hurts.

Only one thing is left: **the shape of the evaluation function** — not compute, not noise, not search width.

### Directions I'd love to see

1. **Bring search back into TGN.** The game does one forward pass; the 512-sim PUCT version is still in `ai/training/`, just slow. Making it fast/lean is a clear path.
2. **Keep training**: strength of play, pass rules and data quality; larger or other boards (dynamic-topology ONNX already accepts them).
3. **Better terminal evaluation / scoring**: scoring is naive today.
4. **Anything that makes evaluation understand tiling shapes better.** That's the genuinely interesting part of this game.

### One thing to read before you report a result

**16 games prove nothing.** A colour-swapped 8-game pair has a 95% CI of about **[38%, 82%]** — you'll first see a "68.8% win", then 43.8% on the next batch.

**To claim anything: at least three independent seeds, |z| ≥ 3 and score margins in the same direction.**

---

## Layout

```
.
├── ai/                        ★ the model package (the point of this repo)
│   ├── tgn.onnx                   shipped weights: ONNX, dynamic topology, 1.9 MB
│   ├── tgn_weights.bin/.json      same weights for the GDScript forward (89 tensors / 471,486 params)
│   ├── README.md                  model package guide
│   ├── infer/infer_demo.py        minimal inference demo (Python + onnxruntime)
│   ├── gd/                        in-game AI code: tgn_net / tgn_feat_gd / ai_engine* / nn_value
│   ├── native/                    C++ GDExtension (ONNX Runtime 1.20.1 CPU), source + prebuilt DLLs
│   └── training/                  minimal training pipeline (self-play / training / export / 20 board topologies)
├── game/                      the game (Godot 4.8 GDScript reference implementation)
│   ├── *.gd  menu.tscn  game.tscn    match / menu / rules kernel / themes / music / records…
│   ├── art/  audio/  themes/
├── docs/                      screenshots
├── project.godot              thin Godot shell (autoloads point into game/)
├── export_presets.cfg         Windows Desktop / Windows Desktop (Lite)
├── MODEL_CARD.md              model card
├── README.md / README.en.md
├── THIRD-PARTY-NOTICES.md  ·  LICENSE
└── .github/workflows/release.yml   tag-triggered export of the Lite build + GitHub Release
```

`ai/training/dump_boards.gd` is the only piece that reads the game: it instantiates `game/game.tscn` off-screen and dumps the
adjacency of 20 boards into `ai/training/boards/*.json` (the ground truth for board geometry stays in the game generator).

## The game (reference implementation)

### The boards

| Board | Underlying structure | Menu entry |
|---|---|---|
| Penrose | Penrose P3 rhombus tiling, generated by Robinson triangle substitution | fixed / random |
| Cube | Every 3 rhombi form a regular hexagon; hexagons tile into a honeycomb | fixed / random |
| Kite | Every 3 kites (obtuse tips together) form an equilateral triangle; triangles tile | fixed |
| Snowflake | Ammann–Beenker tiling (octagrid dual); 8 rhombi meet acutely at the centre | fixed / random |
| Hepta (七曜) | heptagrid dual → 7-fold rotationally symmetric rhombus tiling (three rhombus shapes) | fixed / random |
| Sunflower (向日葵) | nanogrid dual → 9-fold rotationally symmetric rhombus tiling (four rhombus shapes 20°/40°/60°/80°, nine-pointed star at the centre) | fixed (small 92 / medium 126 cells) |

Sizes map to the usual 9×9 / 13×13 / 19×19 classes (actual cell counts differ slightly per board, e.g. Cube 57/183/381, Snowflake 72/144/408).
Boards with a "random" entry regenerate a fresh shape **every game** at the chosen size class; Kite and Sunflower have no random entry.

Rules are ordinary Go: liberties, groups, capture, ko, superko, area scoring. Adjacency is defined by **shared edges**, so liberties take triangular, quadrilateral and pentagonal shapes — every bit of shape intuition you have from a square board is void here.

Four opponents:

| Name | What it is |
|---|---|
| 天工 (Tiangong) | TGN neural network (`ai/gd/ai_engine_tgn.gd` + `ai/tgn.onnx` / `ai/tgn_weights.*`) |
| 磐石 (Rock) | Main heuristic engine — MCTS + evaluation (3 difficulty levels) |
| 疾风 (Gale) | A more aggressive variant |
| 流水 (Current) | A different search structure, kept for cross-checking |

### What the Lite build deliberately leaves out

The `Windows Desktop (Lite)` preset (`custom_features="lite"`) is the only shipped shape:

| Removed | Why |
|---|---|
| Online multiplayer | Needs the Steam SDK, accounts, and lobby services |
| Game records / replay / puzzle library | Full-version feature, unrelated to playing a game |
| Levels / tutorials / "The Glaze Ledger" | Full-version content: nine built-in tutorial puzzles, puzzle editor, story line |
| Theme switching | One "classic" palette (rice-paper white) only |

What's left: **board + rules + AI**. The full version (12 themes, records/replay, life-and-death puzzles & levels, Steam online play) ships with the Steam release.

## Build from source / cutting a release

Needs **Godot 4.8** (GL Compatibility, no C#, no compile step).

```bash
git clone https://github.com/Xiran-D/Tilingo-TGN.git
cd Tilingo-TGN
godot --path .
```

Main scene is `game/menu.tscn`; straight into a match: `godot --path . res://game/game.tscn`.

The repo **ships no Steam SDK** (`game/addons/godotsteam/`, `steam_api64.dll` etc. are in `.gitignore`).
`game/steam_net.gd` calls it reflectively only: missing plugin simply makes `is_available()` false and the game keeps running —
the Lite build hides the online entry point anyway.

Pushing a tag triggers GitHub Actions to export and publish; manually:

```bash
godot --headless --path . --export-release "Windows Desktop (Lite)" dist/Tilingo.exe
```

> The native backend DLLs (`ai/native`) must sit at `ai/native/bin/` next to the exported exe, mirroring their `res://`
> path — export templates resolve libraries as "exe dir + path minus `res://`"; flat next to the exe does not work.
> The CI packaging step already does this.

## Known limitations

- Only a Windows preset; add your own export preset for Linux/macOS
- AI (Tiangong and heuristic engines) is amateur level, not dan strength
- TGN was trained only on `penrose_m` (170 cells); other boards run but strength is not guaranteed
- Mobile portrait layout is paused

## License

Code and model weights are MIT — see [LICENSE](LICENSE).

Bundled font **LXGW WenKai**: SIL Open Font License 1.1, see `game/art/font/README.md`.

Engine **Godot Engine** 4.8: MIT; bundled **ONNX Runtime** 1.20.1 for the TGN native backend: MIT.
Full third-party notices in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
