# -*- coding: utf-8 -*-
"""TGN 最小推理示例：只依赖 Python + ONNX Runtime（不需要 Godot）。

用法
----
  python ai/infer/infer_demo.py                       # penrose_m 空盘，输出网络给的前几个候选点
  python ai/infer/infer_demo.py --moves 3,12,95       # 先按顺序落这几手再看
  python ai/infer/infer_demo.py --board penrose_l --topk 8

依赖：numpy、onnxruntime（版本不限）。
拓扑与特征代码复用 ai/training（tg_core / tg_fast / tg_feat），模型是 ai/tgn.onnx。
注意：这里只是**一次前向**（等价于游戏里每手做的），不做搜索。
"""
from __future__ import annotations

import argparse
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
AI_DIR = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(AI_DIR, "training"))

import tg_core  # noqa: E402
import tg_fast  # noqa: E402


def build_inputs(topo, pos, fast):
    ex = fast.analyze(pos)
    X, G = fast.features(pos, ex)
    X = np.ascontiguousarray(X)
    if X.shape[0] != topo.n:  # features 可能返回 (F,n) 或 (n,F)
        X = X.T
    n, D = topo.n, int(topo.deg_max)
    adj = np.ascontiguousarray(topo.adj_pad, dtype=np.int64)
    nb = np.zeros((n, D), dtype=np.int64)
    for i in range(n):
        nb[i, : int(topo.deg[i])] = 1
    dist = np.ascontiguousarray(topo.dist_bin, dtype=np.int64)
    feed = {
        "x": X[None].astype(np.float32),
        "g": np.asarray(G, dtype=np.float32)[None],
        "adj": adj,
        "nb": nb,
        "dist": dist,
    }
    return feed, ex


def main() -> int:
    ap = argparse.ArgumentParser(description="TGN 最小推理示例")
    ap.add_argument("--board", default="penrose_m", help="ai/training/boards 里的盘型标签，如 penrose_m / penrose_l")
    ap.add_argument("--moves", default="", help="按顺序落子的顶点号，逗号分隔（空 = 空盘）")
    ap.add_argument("--komi", type=float, default=8.0, help="贴目（训练时固定为 8）")
    ap.add_argument("--topk", type=int, default=5)
    ap.add_argument("--model", default=os.path.join(AI_DIR, "tgn.onnx"))
    args = ap.parse_args()

    import onnxruntime as ort

    boards = tg_core.load_boards()
    if args.board not in boards:
        print("可用盘型：", ", ".join(sorted(boards)))
        return 1
    topo = boards[args.board]
    fast = tg_fast.FastBoard(topo)

    pos = tg_core.Pos(topo, komi=args.komi, superko="recent")
    for tok in filter(None, (t.strip() for t in args.moves.split(","))):
        v = int(tok)
        mi = pos.move_info(v)
        if mi is None or not mi["legal"]:
            print("非法落子：", v)
            return 1
        pos.play(v, mi["caps"])

    feed, ex = build_inputs(topo, pos, fast)
    sess = ort.InferenceSession(args.model, providers=["CPUExecutionProvider"])
    logits, value, _own = sess.run(None, feed)
    logits = logits[0]
    n = topo.n

    legal = list(int(v) for v in ex["legal"]) + [n]  # 末位 n = 停一手
    lg = logits[legal]
    lg = lg - lg.max()
    pr = np.exp(lg) / np.exp(lg).sum()
    order = np.argsort(-pr)[: args.topk]

    print(f"盘 {args.board}: n={n} 手数={pos.ply} 行棋方={'黑' if pos.side == tg_core.BLACK else '白'} 贴目={pos.komi}")
    side = "黑" if pos.side == tg_core.BLACK else "白"
    val_black = float(value[0]) if pos.side == tg_core.BLACK else -float(value[0])
    print(f"value = {float(value[0]):+.3f}（当前行棋方视角；换算成黑方胜率约 {val_black:+.3f}）")
    print("policy top-%d：" % args.topk)
    for j in order:
        v = legal[int(j)]
        name = "停一手（pass）" if v == n else f"顶点 {v}"
        print(f"  {name:>16s}   p = {float(pr[int(j)]):.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
