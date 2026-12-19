# -*- coding: utf-8 -*-
"""把训练好的 TGN 权重导出成 GDScript 能读的两份文件，并顺带产出**黄金数据**。

为什么要导成二进制而不是 JSON
--------------------------
0.47M 个 float32 写成 JSON 文本约 6~9 MB，GDScript 侧解析要好几秒，而这一步发生在**开局**。
二进制 `to_float32_array()` 是零解析的 —— 直接得到 `PackedFloat32Array`。

产物（都放在 `res://ai/`）
-----------------------
· `tgn_weights.bin`  —— 所有张量按 float32 小端拼接
· `tgn_weights.json` —— `{meta, index: {张量名: {offset, n, shape}}}`
· `tgn_golden.json`  —— 对拍用：若干局面的 (board, ko, side) + 特征 X/G + logits/value/own
                         + 该局面上网络先验的 argmax（不含搜索）

对拍口径（`_tgn_gate.gd`）：GDScript 侧必须用**同一份权重、同一套特征**复算出同样的数。
特征允许浮点尾差（1e-4），输出要求 1e-3 以内 —— 这不是"差不多就行"，而是"移植正确"的判据。
"""
import json
import os
import sys

import numpy as np
import torch

import tg_core
import tg_feat
import tg_net
from tg_core import BLACK, PASS, WHITE, Pos

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.dirname(os.path.dirname(HERE)), "ai")   # res://ai/（与 yema 权重同目录）
GOLD = os.path.join(HERE, "tgn_golden.json")
CKPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(HERE), "tgn_penrose_m.pt")
os.makedirs(OUT, exist_ok=True)


def export_weights():
    ck = torch.load(CKPT, map_location="cpu", weights_only=False)
    sd = ck["model"]
    meta = dict(ck.get("meta", {}))
    index = {}
    chunks = []
    off = 0
    for k in sorted(sd.keys()):
        v = sd[k].detach().cpu().numpy().astype(np.float32).ravel()
        index[k] = {"offset": off, "n": int(v.size), "shape": list(sd[k].shape)}
        chunks.append(v)
        off += int(v.size)
    blob = np.concatenate(chunks).astype("<f4").tobytes()
    with open(os.path.join(OUT, "tgn_weights.bin"), "wb") as f:
        f.write(blob)
    with open(os.path.join(OUT, "tgn_weights.json"), "w", encoding="utf-8") as f:
        json.dump({"meta": meta, "n_floats": off, "index": index}, f, ensure_ascii=False, indent=1)
    print("[导出] %d 个张量 / %.2f MB / meta=%s" % (len(index), len(blob) / 1e6, meta))
    return sd, meta


def goldens(model, topo, fast, n_pos=6):
    """造局面 → 记 (board, ko, side) + 特征 + 网络输出。局面用固定种子，可复现。"""
    rng = np.random.default_rng(20261201)
    out = []
    for ci in range(n_pos):
        p = Pos(topo, komi=0.0, superko="recent")
        plies = [0, 6, 18, 34, 56, 78][ci]
        # 用**流水引擎**的思路随机铺子太慢；这里用均匀随机合法点，只求覆盖不同填充率
        done = 0
        while done < plies:
            legal = [int(v) for v in p.legal_moves()]
            if not legal:
                break
            v = int(rng.choice(legal))
            mi = p.move_info(v)
            if mi is None or not mi["legal"]:
                continue
            p.play(v, mi["caps"])
            done += 1
        ex = fast.analyze(p)
        X, G = fast.features(p, ex)
        m = np.zeros(topo.n + 1, dtype=bool)
        m[ex["legal"]] = True
        m[topo.n] = True
        nev = __import__("tg_mcts").NetEval(model, topo, "cpu", prior_eps=0.0)
        P, V, OWN = nev([X], [G], [m])
        out.append({
            "board": {str(i): int(p.b[i]) for i in range(topo.n) if int(p.b[i]) != 0},
            "ko": int(p.ko), "side": int(p.side), "ply": int(p.ply),
            "X": np.round(X.reshape(-1), 6).tolist(),
            "G": np.round(G.reshape(-1), 6).tolist(),
            "logits": np.round(P[0].reshape(-1), 6).tolist(),
            "value": float(V[0]),
            "own": np.round(OWN[0].reshape(-1), 6).tolist(),
            "legal": [int(v) for v in ex["legal"]],
        })
        print("[黄金] 第%d 局面 ply=%d 子=%d 合法=%d" % (
            ci, p.ply, int((p.b != 0).sum()), len(ex["legal"])))
    return out


def main():
    sd, meta = export_weights()
    model = tg_net.TGN(len(tg_feat.FEATS), len(tg_feat.GLOBALS),
                       d=int(meta.get("dim", 96)), local_layers=int(meta.get("local_layers", 5)),
                       global_layers=int(meta.get("global_layers", 1)), heads=int(meta.get("heads", 4)))
    model.load_state_dict(sd)
    model.eval()
    topo = tg_core.load_boards()["penrose_m"]
    fast = __import__("tg_fast").FastBoard(topo)
    g = goldens(model, topo, fast)
    with open(GOLD, "w", encoding="utf-8") as f:
        json.dump({"n": topo.n, "feats": tg_feat.FEATS, "globals": tg_feat.GLOBALS,
                   "meta": meta, "cases": g}, f, ensure_ascii=False)
    print("[黄金] 写入 %s（%d 个局面）" % (GOLD, len(g)))


if __name__ == "__main__":
    main()
