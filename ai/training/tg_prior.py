# -*- coding: utf-8 -*-
"""启发式先验（vectorized）：把 GreedyBot 的那套「一眼好手」写成张量运算。

为什么需要它
------------
从**随机权重**开始的自对弈会掉进两个坏均衡：
  ① 双方在半空盘面互相停手 ⇒ 目标 z 近乎常数（`out_pilot`：黑方 0/64 全败）。
  ② 放开门禁后，双方一路填子，盘面连成一片只剩 1 气，一手**整块被打吃**（实测一手提 39 子），
     胜负完全由「谁被迫填最后一口气」决定。
两者本质相同：早期网络既不懂气，也不懂何时收手。项目里现成的 `GreedyBot` 恰好懂这两件事
（提子 +40、气 +3、自杀 -25、救自己 1 气块 +30），于是把它写成**先验混入**：
    P = (1-ε)·P_net + ε·P_heur,  ε 随代数线性衰减到 0
这不是作弊：它是搜索先验的**初始化**，随训练消失；而且用的是本项目自己的算子（`tg_feat` 通道）
算出来的，不是外部数据。评估时 ε=0，也就是纯网络。

口径：只用 `X`（特征张量）里的 mv_libs / mv_caps / mv_self_atari / own_atari / opp_atari，
加上邻接矩阵的一次乘法，整批 O(B·n) —— 比网络前向便宜两个数量级。
"""

from __future__ import annotations

import numpy as np

import tg_feat

I_LIBS = tg_feat.FEATS.index("mv_libs")
I_CAPS = tg_feat.FEATS.index("mv_caps")
I_SA = tg_feat.FEATS.index("mv_self_atari")
I_OWN_ATARI = tg_feat.FEATS.index("own_atari")
I_OPP_ATARI = tg_feat.FEATS.index("opp_atari")
I_LEGAL = tg_feat.FEATS.index("mv_legal")
I_EMPTY = tg_feat.FEATS.index("empty")
I_DRIM = tg_feat.FEATS.index("d_rim")

W_CAP = 40.0        # 提子
W_LIB = 3.0         # 落子后气数（封顶 5）
W_SELF_ATARI = -25.0
W_SAVE_OWN = 30.0   # 邻着自家只剩 1 气的块 ⇒ 接应
W_PRESS = 10.0      # 邻着对方只剩 1 气的块 ⇒ 打吃
W_RIM = 6.0         # 远离盘边（与 GreedyBot 同向，同时用来打破空盘上的完全平局）
W_EMPTY = 0.0


_DENSE = {}


def _dense_adj(topo) -> np.ndarray:
    """稠密 0/1 邻接（按 topo 缓存；只在混先验时用，成本一次性）。"""
    key = id(topo)
    A = _DENSE.get(key)
    if A is None:
        A = np.zeros((topo.n, topo.n), dtype=np.float32)
        for i in range(topo.n):
            for j in topo.adj[i]:
                A[i, int(j)] = 1.0
        _DENSE[key] = A
    return A


def heuristic_scores(X, topo) -> np.ndarray:
    """X: (B, n, F) 特征 ⇒ (B, n+1) 启发式打分（最后一列是停手，恒为 0）。"""
    B, n, _ = X.shape
    libs = X[:, :, I_LIBS]
    caps = X[:, :, I_CAPS]
    sa = X[:, :, I_SA]
    legal = X[:, :, I_LEGAL]
    s = W_CAP * caps + W_LIB * np.minimum(libs, 5.0) + W_SELF_ATARI * sa
    # 邻接池化：把「邻点是否属于只剩 1 气的块」搬到候选点上
    A = _dense_adj(topo)
    own_at = X[:, :, I_OWN_ATARI] @ A          # (B, n)：邻点里自家 1 气块的数量（已按 own 归一）
    opp_at = X[:, :, I_OPP_ATARI] @ A
    s = s + W_SAVE_OWN * np.minimum(own_at, 1.0) + W_PRESS * np.minimum(opp_at, 1.0)
    # 盘边惩罚：空盘上所有点气数相同，必须有这一项才能把先验推到内部（否则完全平局）
    s = s + W_RIM * np.minimum(X[:, :, I_DRIM], 6.0) / 6.0
    s = np.where(legal > 0, s, -1e9)
    out = np.zeros((B, n + 1), dtype=np.float32)
    out[:, :n] = s
    return out


def heuristic_prior(X, topo, temp: float = 6.0) -> np.ndarray:
    s = heuristic_scores(X, topo) / float(temp)
    s = s - s.max(axis=1, keepdims=True)
    e = np.exp(s)
    e /= e.sum(axis=1, keepdims=True)
    return e.astype(np.float32)


def blend(p_net: np.ndarray, X, topo, eps: float, temp: float = 6.0) -> np.ndarray:
    """P ← (1-ε)·P_net + ε·P_heur（保持归一，且只在合法着法上有质量）。"""
    if eps <= 0.0:
        return p_net
    ph = heuristic_prior(X, topo, temp)
    out = (1.0 - eps) * p_net + eps * ph
    tot = out.sum(axis=1, keepdims=True)
    tot[tot <= 0] = 1.0
    return (out / tot).astype(np.float32)
