# -*- coding: utf-8 -*-
"""特征管线：把局面变成「精确算子通道 + 多尺度场」，供 TGN 前向。

设计动机（本项目已有实测，不是文献假设）
--------------------------------------
· `自训练可行性评估_20261024.md`：17 维点级标量只能表达「位置热图」，val_top1 天花板 35.7%；
· `FlowNet_第一版结果.md`：把 φ 场**喂进**输入有用（真场 −打乱场 = +2.73pp，5/5 同号），
  而「网络算场」打不过 8 次迭代的求解器 ⇒ **场给网络，别让网络去产生场**。
⇒ 原则一：**能精确算的都算出来当通道**（气/块/提/打吃/落子后气数/场），网络只做决策。
⇒ 原则二（迁移用）：所有通道都是**图不变量或尺度归一量**，没有与盘型绑定的坐标天赋，
  同一套权重能直接吃别的瓷砖盘。

一个局面只做**一次** `expand()`：它同时产出
  · 合法着法掩码（MCTS 直接用，不必再算一遍）
  · 每个空点「若落子」的精确量（气/提子数/自杀式打吃）→ 进特征
  · 每个着法的提子组（落子时再展开成格点）

本文件的纯 Python 版本是**真源**；`tg_fast.py` 的 numba 版本必须与它逐位等价（有对拍判据）。
"""

from __future__ import annotations

import numpy as np

from tg_core import BLACK, EMPTY, WHITE, Pos, opp

FEATS = [
    "own", "opp", "empty",
    "own_libs", "own_size", "own_atari",
    "opp_libs", "opp_size", "opp_atari",
    "mv_libs", "mv_caps", "mv_self_atari", "mv_connect", "mv_ko", "mv_legal",
    "d_own", "d_opp",
    "deg", "rim", "d_rim", "radial", "area",
    "phi16", "phi64",
    "r1_own", "r1_opp", "r2_own", "r2_opp",
]
GLOBALS = ["ply", "empty_frac", "stone_diff", "komi", "side", "own_atari_cnt", "opp_atari_cnt"]
IDX = {k: i for i, k in enumerate(FEATS)}

LIB_CAP = 8.0
DCAP = 9.0


def static_feats(topo) -> np.ndarray:
    """静态通道 [n,5]：deg / rim / d_rim / radial / area（全部尺度归一）。"""
    out = np.empty((topo.n, 5), dtype=np.float32)
    out[:, 0] = topo.deg / max(topo.deg_max, 1)
    out[:, 1] = topo.is_rim
    out[:, 2] = topo.d_rim / max(float(topo.d_rim.max()), 1.0)
    out[:, 3] = topo.radial
    out[:, 4] = topo.areas / max(float(topo.areas.mean()), 1e-6) / 4.0
    return out


def expand(topo, pos: Pos) -> dict:
    """单局面一次性展开：连通块 + 逐空点着法信息（MCTS 与特征共用）。"""
    n = topo.n
    part = pos.partition()
    gid, sizes, libsets, stones = part
    b = pos.b
    side = pos.side
    glib = np.zeros(n, dtype=np.float32)
    gsize = np.zeros(n, dtype=np.float32)
    for v in range(n):
        g = gid[v]
        if g >= 0:
            glib[v] = len(libsets[g])
            gsize[v] = sizes[g]
    legal = []
    caps = {}
    libs_after = np.zeros(n, dtype=np.float32)
    self_atari = np.zeros(n, dtype=np.float32)
    mv_caps = np.zeros(n, dtype=np.float32)
    mv_connect = np.zeros(n, dtype=np.float32)
    mv_ko = np.zeros(n, dtype=np.float32)
    adj = topo.adj
    for v in range(n):
        if b[v] != EMPTY:
            continue
        mi = pos.move_info(v, part)
        if mi is None:
            continue
        libs_after[v] = min(mi["libs"], int(LIB_CAP)) / LIB_CAP
        if mi["legal"]:
            legal.append(v)
            if mi["caps"]:
                caps[v] = mi["caps"]
                mv_caps[v] = min(len(mi["caps"]) * 2.0, 4.0) / 4.0
            if mi["self_atari"]:
                self_atari[v] = 1.0
            if any(int(b[u]) == side and glib[u] > 1 for u in adj[v]) and mi["libs"] > 1:
                mv_connect[v] = 1.0
        elif mi["reason"] == "ko":
            mv_ko[v] = 1.0
    lm = np.zeros(n, dtype=bool)
    for v in legal:
        lm[v] = True
    return {"gid": gid, "glib": glib, "gsize": gsize, "legal": legal, "caps": caps,
            "libs_after": libs_after, "self_atari": self_atari,
            "mv_caps": mv_caps, "mv_connect": mv_connect, "mv_ko": mv_ko,
            "legal_mask": lm}


def bfs_hops(topo, states: np.ndarray, src_mask: np.ndarray, steps: int = 9) -> np.ndarray:
    """多源 BFS（向量化，自环填充的邻接表）：到最近源点的跳数，截断在 steps。"""
    d = np.full(states.shape, float(steps), dtype=np.float32)
    d[src_mask] = 0.0
    adj_pad = topo.adj_pad
    for _ in range(steps):
        d = np.minimum(d, d[:, adj_pad].min(axis=2) + 1.0)
    return np.minimum(d, float(steps))


def phi_field(topo, states: np.ndarray, iters: int) -> np.ndarray:
    """调和场：黑=1 / 白=0 为边界，空点取邻域均值（Jacobi 迭代）。"""
    phi = np.where(states == BLACK, 1.0,
                   np.where(states == WHITE, 0.0, 0.5)).astype(np.float32)
    free = (states == EMPTY)
    w = topo.adj_w
    adj_pad = topo.adj_pad
    for _ in range(iters):
        phi = np.where(free, (phi[:, adj_pad] * w).sum(axis=2), phi)
    return phi


def batch_from(items, topo, stat=None, phi_iters=(16, 64)):
    """[(pos, expand结果)] → (X [B,n,F], G [B,G])。场与距离是**整批向量化**的。"""
    B = len(items)
    n = topo.n
    if stat is None:
        stat = static_feats(topo)
    states = np.stack([it[0].b for it in items]).astype(np.int8)
    sides = np.array([it[0].side for it in items], dtype=np.int8)
    own_mask = (states == sides[:, None])
    opp_mask = (states == (3 - sides[:, None]))
    empty_mask = (states == EMPTY)
    d_own = bfs_hops(topo, states, own_mask)
    d_opp = bfs_hops(topo, states, opp_mask)
    sgn = np.where(sides == BLACK, 1.0, -1.0).astype(np.float32)[:, None]
    phi1 = phi_field(topo, states, phi_iters[0])
    phi2 = phi_field(topo, states, phi_iters[1])
    dist = topo.dist
    r1 = (dist == 1).astype(np.float32)
    r2 = (dist == 2).astype(np.float32)
    n1 = np.maximum(r1.sum(1), 1.0)
    n2 = np.maximum(r2.sum(1), 1.0)
    X = np.zeros((B, n, len(FEATS)), dtype=np.float32)
    G = np.zeros((B, len(GLOBALS)), dtype=np.float32)
    for k, off in (("deg", 0), ("rim", 1), ("d_rim", 2), ("radial", 3), ("area", 4)):
        X[:, :, IDX[k]] = stat[:, off][None, :]
    for bi, (pos, ex) in enumerate(items):
        b = states[bi]
        glib = ex["glib"]
        gsize = ex["gsize"]
        po = own_mask[bi].astype(np.float32)
        pp = opp_mask[bi].astype(np.float32)
        X[bi, :, IDX["own"]] = po
        X[bi, :, IDX["opp"]] = pp
        X[bi, :, IDX["empty"]] = empty_mask[bi]
        X[bi, :, IDX["own_libs"]] = np.minimum(glib, LIB_CAP) / LIB_CAP * po
        X[bi, :, IDX["own_size"]] = np.minimum(gsize / n * 4.0, 1.0) * po
        X[bi, :, IDX["own_atari"]] = ((glib == 1) & (b == sides[bi])).astype(np.float32)
        X[bi, :, IDX["opp_libs"]] = np.minimum(glib, LIB_CAP) / LIB_CAP * pp
        X[bi, :, IDX["opp_size"]] = np.minimum(gsize / n * 4.0, 1.0) * pp
        X[bi, :, IDX["opp_atari"]] = ((glib == 1) & (b == (3 - sides[bi]))).astype(np.float32)
        X[bi, :, IDX["mv_libs"]] = ex["libs_after"]
        X[bi, :, IDX["mv_caps"]] = ex["mv_caps"]
        X[bi, :, IDX["mv_self_atari"]] = ex["self_atari"]
        X[bi, :, IDX["mv_connect"]] = ex["mv_connect"]
        X[bi, :, IDX["mv_ko"]] = ex["mv_ko"]
        X[bi, :, IDX["mv_legal"]] = ex["legal_mask"].astype(np.float32)
        X[bi, :, IDX["d_own"]] = d_own[bi] / DCAP
        X[bi, :, IDX["d_opp"]] = d_opp[bi] / DCAP
        X[bi, :, IDX["phi16"]] = (2.0 * phi1[bi] - 1.0) * sgn[bi]
        X[bi, :, IDX["phi64"]] = (2.0 * phi2[bi] - 1.0) * sgn[bi]
        X[bi, :, IDX["r1_own"]] = r1 @ po / n1
        X[bi, :, IDX["r1_opp"]] = r1 @ pp / n1
        X[bi, :, IDX["r2_own"]] = r2 @ po / n2
        X[bi, :, IDX["r2_opp"]] = r2 @ pp / n2
        G[bi, 0] = pos.ply / max(n, 1)
        G[bi, 1] = float(empty_mask[bi].mean())
        G[bi, 2] = float(po.sum() - pp.sum()) / n
        G[bi, 3] = pos.komi / 10.0
        G[bi, 4] = 1.0 if int(sides[bi]) == BLACK else -1.0
        G[bi, 5] = float(((glib == 1) & (b == sides[bi])).sum()) / n * 4.0
        G[bi, 6] = float(((glib == 1) & (b == (3 - sides[bi]))).sum()) / n * 4.0
    return X, G
