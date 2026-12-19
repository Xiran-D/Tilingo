# -*- coding: utf-8 -*-
"""瓷砖围棋 · 图围棋规则内核（Python 侧，训练用）

真源对齐
--------
规则语义逐条对齐工程侧 `rules_kernel.gd` / `game.gd::place_stone()`：
  · 颜色编码 EMPTY=0 / BLACK=1 / WHITE=2（与 GDScript 同一契约）；
  · 合法性 = 空点 + 非劫点 + 非自杀 + 非同形再现（positional superko）；
  · 打劫点 = 「恰好提掉 1 子且该点在落子点邻域」时记为该点，否则 −1（对齐 game.gd:17978）；
  · 计分 = 面积计分（子 + 单色边界空区）**再加提子数**，白方另加 komi（对齐 `_compute_scores()`）。

实现取舍（为什么不做增量气表）
------------------------------
工程侧吃过「陈旧气数」的亏（研报 §1.2）。这里不维护增量气表：需要时**从盘面重算一次
连通块划分**（`partition()`，O(n·deg)），盘面是唯一真源。代价是 `partition()` 成为热点，
所以 MCTS 在**扩展节点时只算一次**，并把每个合法着法的「提子清单 + 落子后己方气数」
一起缓存（`move_info`），落子/撤销本身只改数组。
"""

from __future__ import annotations

import json
import os
from collections import deque

import numpy as np

EMPTY, BLACK, WHITE = 0, 1, 2
PASS = -1

_DEFAULT_ZOB_SEED = 20261130
_EMPTY_HIST = {}


def opp(c: int) -> int:
    return WHITE if c == BLACK else BLACK


# ============================== 拓扑 ==============================

class Topo:
    """一张盘的静态拓扑（与局面无关，读一次缓存住）。"""

    __slots__ = ("tag", "name", "n", "adj", "adj_set", "deg", "deg_max", "is_rim", "d_rim",
                 "adj_pad", "adj_w", "dist", "cen", "cen_norm", "radial", "areas",
                 "edges", "zob", "dist_bin", "diam")

    def __init__(self, rec: dict, zob_seed: int = _DEFAULT_ZOB_SEED):
        self.tag = rec["tag"]
        self.name = rec["name"]
        self.n = n = int(rec["n"])
        self.adj = [list(map(int, a)) for a in rec["adj"]]
        self.adj_set = [set(a) for a in self.adj]
        self.deg = np.array([len(a) for a in self.adj], dtype=np.int16)
        self.deg_max = int(self.deg.max())
        self.edges = int(rec.get("edges", int(self.deg.sum()) // 2))
        # 环边：度数低于最大度数的点（工程侧 nn_data.Topo 的同口径）
        self.is_rim = (self.deg < self.deg_max).astype(np.float32)
        self.d_rim = _bfs(self.adj, np.where(self.is_rim > 0)[0].tolist()).astype(np.float32)
        D = self.deg_max
        pad = np.arange(n, dtype=np.int32)[:, None].repeat(D, 1)
        w = np.zeros((n, D), dtype=np.float32)
        for i, a in enumerate(self.adj):
            pad[i, :len(a)] = a
            w[i, :len(a)] = 1.0 / len(a)
        self.adj_pad = pad
        self.adj_w = w
        self.dist = _all_pairs(self.adj)
        self.diam = int(self.dist.max())
        cen = np.array(rec["centroids"], dtype=np.float64)
        self.cen = cen
        c0 = cen.mean(0)
        rad = float(np.sqrt(((cen - c0) ** 2).sum(1)).max())
        self.radial = (np.sqrt(((cen - c0) ** 2).sum(1)) / max(rad, 1e-9)).astype(np.float32)
        self.cen_norm = ((cen - c0) / max(rad, 1e-9)).astype(np.float32)
        self.areas = np.array(rec["areas"], dtype=np.float32)
        rng = np.random.default_rng(zob_seed + (abs(hash(self.tag)) % 100003))
        self.zob = rng.integers(1, 2 ** 62, size=(n, 3), dtype=np.int64)
        self.dist_bin = np.minimum(self.dist, 12).astype(np.int16)

    def __repr__(self):
        return "<Topo %s n=%d edges=%d degmax=%d diam=%d>" % (
            self.tag, self.n, self.edges, self.deg_max, self.diam)


def _bfs(adj, srcs):
    n = len(adj)
    dist = np.full(n, 10 ** 6, dtype=np.int32)
    q = deque()
    for s in srcs:
        dist[s] = 0
        q.append(s)
    while q:
        cur = q.popleft()
        d1 = dist[cur] + 1
        for u in adj[cur]:
            if dist[u] > d1:
                dist[u] = d1
                q.append(u)
    return dist


def _all_pairs(adj):
    n = len(adj)
    out = np.zeros((n, n), dtype=np.int16)
    for i in range(n):
        out[i] = _bfs(adj, [i])
    return out


def load_boards(board_dir=None) -> dict:
    """读 dump_boards.gd 产出的 JSON，返回 {tag: Topo}（按 tag 排序）。"""
    if board_dir is None:
        board_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "boards")
    out = {}
    for fn in sorted(os.listdir(board_dir)):
        if not (fn.startswith("dump_") and fn.endswith(".json")):
            continue
        with open(os.path.join(board_dir, fn), "r", encoding="utf-8") as f:
            rec = json.load(f)
        out[rec["tag"]] = Topo(rec)
    return out


# ============================== 局面 ==============================

class Pos:
    """图围棋局面。盘面 `b` 是唯一真源；连通块按需重算并缓存。"""

    __slots__ = ("topo", "n", "b", "side", "ko", "ply", "passes", "cap",
                 "komi", "hash", "hist", "hist_full", "khist", "over", "_part",
                 "max_ply", "superko")

    def __init__(self, topo: Topo, komi: float = 0.0, side: int = BLACK, max_ply: int = 0,
                 superko=True, khist: int = 32):
        """`superko`：
        · True  = 工程侧口径（**全历史**集合，positional superko）—— 对拍与正式裁决用它；
        · False = 只留简劫（最快）；
        · "recent" = **最近 khist 手**的指纹环形表（自对弈用：拦截劫循环，copy 成本 O(khist)）。
        """
        self.topo = topo
        self.n = topo.n
        self.b = np.zeros(self.n, dtype=np.int8)
        self.side = side
        self.ko = -1
        self.ply = 0
        self.passes = 0
        self.cap = [0, 0]          # cap[0]=黑提掉的白子数, cap[1]=白提掉的黑子数
        self.komi = float(komi)
        self.hash = 0
        self.superko = superko
        self.khist = khist
        self.hist = (0,) if superko == "recent" else ()
        self.hist_full = {0} if superko is True else None
        self.over = False
        self.max_ply = max_ply if max_ply > 0 else 4 * self.n
        self._part = None

    # ---------- 复制 / 重置 ----------
    def copy(self) -> "Pos":
        p = Pos.__new__(Pos)
        p.topo = self.topo
        p.n = self.n
        p.b = self.b.copy()
        p.side = self.side
        p.ko = self.ko
        p.ply = self.ply
        p.passes = self.passes
        p.cap = list(self.cap)
        p.komi = self.komi
        p.hash = self.hash
        # ★ 自对弈用 recent 环形表（tuple，copy 是 O(khist)）；对拍用全历史集合
        p.superko = self.superko
        p.khist = self.khist
        p.hist = self.hist
        p.hist_full = set(self.hist_full) if self.hist_full is not None else None
        p.over = self.over
        p.max_ply = self.max_ply
        p._part = None
        return p

    def set_board(self, b) -> None:
        """从外部盘面重设（回放自对弈数据用）：重算指纹，历史与劫重置。"""
        self.b = np.array(b, dtype=np.int8)
        z = self.topo.zob
        h = 0
        for i, c in enumerate(self.b):
            if c:
                h ^= int(z[i, c])
        self.hash = h
        self.hist = (h,) if self.superko == "recent" else ()
        self.hist_full = {h} if self.superko is True else None
        self.ko = -1
        self.ply = int((self.b > 0).sum())
        self.passes = 0
        self.over = False
        self._part = None

    # ---------- 连通块 ----------
    def partition(self, refresh: bool = False):
        """返回 (gid, sizes, libsets, stones)，都是按连通块编号索引的列表。"""
        if self._part is not None and not refresh:
            return self._part
        n = self.n
        b = self.b
        adj = self.topo.adj
        gid = [-1] * n
        sizes = []
        libs = []
        stones = []
        for s in range(n):
            c = int(b[s])
            if c == EMPTY or gid[s] >= 0:
                continue
            g = len(sizes)
            gid[s] = g
            stack = [s]
            libset = set()
            st = []
            while stack:
                cur = stack.pop()
                st.append(cur)
                for u in adj[cur]:
                    cu = int(b[u])
                    if cu == EMPTY:
                        libset.add(u)
                    elif cu == c and gid[u] < 0:
                        gid[u] = g
                        stack.append(u)
            sizes.append(len(st))
            libs.append(libset)
            stones.append(st)
        self._part = (gid, sizes, libs, stones)
        return self._part

    # ---------- 合法性与着法信息 ----------
    def move_info(self, v: int, part=None) -> dict:
        """该空点若落子：合法与否、提子清单、落子后己方气数、是否自杀/自杀式打吃。

        `legal` 里**不含** superko（那要提子后的指纹，见 `hash_after`），由调用方补。
        """
        b = self.b
        if v < 0 or v >= self.n or b[v] != EMPTY:
            return None
        if v == self.ko:
            return {"legal": False, "reason": "ko", "caps": (), "libs": 0, "self_atari": False}
        gid, sizes, libs, stones = part if part is not None else self.partition()
        c = self.side
        libset = set()
        caps = []
        seen_g = set()
        for u in self.topo.adj[v]:
            cu = int(b[u])
            if cu == EMPTY:
                libset.add(u)
            elif cu == c:
                g = gid[u]
                if g >= 0 and len(libs[g]) > 1:
                    libset.update(libs[g])
            else:
                g = gid[u]
                # ★ 同一个敌方组可能经多个邻点被看到（瓷砖盘度数 3~5）⇒ 必须按组去重，
                #   否则提子清单里同一串会被数 2~3 遍（自检 §② 逮到的就是这个）。
                if g >= 0 and g not in seen_g:
                    seen_g.add(g)
                    if len(libs[g]) == 1:
                        caps.extend(stones[g])
                    # 敌方组的气与本方新组无关（除非它同时是本点邻域空点，已在上面算过）
        libset.discard(v)
        # 提子腾出的点里，只有**邻接落子点**的才是新组的气（对方组的气只剩 v 这一条）
        extra = 0
        adjacent = self.topo.adj_set[v]
        for u in caps:
            if u in adjacent:
                extra += 1
        nlibs = len(libset) + extra
        legal = nlibs > 0
        return {"legal": legal, "reason": "" if legal else "suicide",
                "caps": tuple(caps), "libs": nlibs,
                "self_atari": bool(legal and nlibs == 1 and not caps)}

    def hash_after(self, v: int, caps=()) -> int:
        z = self.topo.zob
        h = self.hash ^ int(z[v, self.side])
        for u in caps:
            h ^= int(z[u, int(self.b[u])])
        return h

    def legal_moves(self, superko: bool = True) -> list:
        part = self.partition()
        out = []
        b = self.b
        for v in range(self.n):
            if b[v] != EMPTY:
                continue
            mi = self.move_info(v, part)
            if mi is None or not mi["legal"]:
                continue
            if superko and self.superko and mi["caps"] and self._seen_hash(
                    self.hash_after(v, mi["caps"])):
                continue
            out.append(v)
        return out

    def legal_mask(self, superko: bool = True) -> np.ndarray:
        m = np.zeros(self.n, dtype=bool)
        for v in self.legal_moves(superko):
            m[v] = True
        return m

    def _seen_hash(self, h: int) -> bool:
        if self.hist_full is not None:
            return h in self.hist_full
        return h in self.hist

    def _push_hash(self, h: int):
        old = (self.hist,)
        if self.hist_full is not None:
            self.hist_full.add(h)
        else:
            self.hist = (self.hist + (h,))[-self.khist:]
        return old[0]

    def _pop_hash(self, h: int, old):
        if self.hist_full is not None:
            self.hist_full.discard(h)
        else:
            self.hist = old

    # ---------- 落子 / 撤销 ----------
    def play(self, v: int, caps=None, libs=None) -> tuple:
        """落子（调用方保证合法）。返回撤销令牌。v == PASS 表示停手。"""
        tok = (v, self.side, self.ko, self.ply, self.passes, self.hash, caps, self.over,
               self.hist)
        if v == PASS:
            self.passes += 1
            self.ply += 1
            self.side = opp(self.side)
            if self.passes >= 2 or self.ply >= self.max_ply:
                self.over = True
            self._part = None
            return tok
        b = self.b
        z = self.topo.zob
        c = self.side
        if caps is None:
            mi = self.move_info(v)
            caps = mi["caps"] if mi else ()
        b[v] = c
        h = self.hash ^ int(z[v, c])
        if caps:
            if len(caps) == 1 and caps[0] in self.topo.adj_set[v]:
                self.ko = int(caps[0])
            else:
                self.ko = -1
            for u in caps:
                h ^= int(z[u, int(b[u])])
                b[u] = EMPTY
            self.cap[c - 1] += len(caps)
        else:
            self.ko = -1
        self.hash = h
        if self.superko:
            self._push_hash(h)
        self.passes = 0
        self.ply += 1
        self.side = opp(c)
        self._part = None
        if self.ply >= self.max_ply:
            self.over = True
        return tok

    def undo(self, tok) -> None:
        v, side, ko, ply, passes, h, caps, over, hist_old = tok
        if self.superko:
            self._pop_hash(self.hash, hist_old)
        if v != PASS:
            self.b[v] = EMPTY
            if caps:
                oc = opp(side)
                for u in caps:
                    self.b[u] = oc
                self.cap[side - 1] -= len(caps)
        self.side = side
        self.ko = ko
        self.ply = ply
        self.passes = passes
        self.hash = h
        self.over = over
        self._part = None

    # ---------- 终局 ----------
    def score(self) -> tuple:
        """(黑总分, 白总分)。口径对齐 `_compute_scores()`：子 + 单色空区 + 提子 (+komi)。"""
        n = self.n
        b = self.b
        adj = self.topo.adj
        seen = np.zeros(n, dtype=bool)
        terr_b = terr_w = 0
        for s in range(n):
            if b[s] != EMPTY or seen[s]:
                continue
            region = [s]
            seen[s] = True
            i = 0
            touch_b = touch_w = False
            while i < len(region):
                cur = region[i]
                i += 1
                for u in adj[cur]:
                    cu = int(b[u])
                    if cu == EMPTY:
                        if not seen[u]:
                            seen[u] = True
                            region.append(u)
                    elif cu == BLACK:
                        touch_b = True
                    else:
                        touch_w = True
            if touch_b and not touch_w:
                terr_b += len(region)
            elif touch_w and not touch_b:
                terr_w += len(region)
        sb = int((b == BLACK).sum())
        sw = int((b == WHITE).sum())
        return (sb + terr_b + self.cap[0], sw + terr_w + self.cap[1] + self.komi)

    def result_black(self) -> float:
        bsc, wsc = self.score()
        d = bsc - wsc
        return 0.0 if abs(d) < 1e-9 else (1.0 if d > 0 else -1.0)

    def ownership(self) -> np.ndarray:
        """终局归属 +1 黑 / −1 白 / 0 单官。供归属头做稠密监督。"""
        n = self.n
        b = self.b
        adj = self.topo.adj
        own = np.zeros(n, dtype=np.int8)
        own[b == BLACK] = 1
        own[b == WHITE] = -1
        seen = np.zeros(n, dtype=bool)
        for s in range(n):
            if b[s] != EMPTY or seen[s]:
                continue
            region = [s]
            seen[s] = True
            i = 0
            tb = tw = False
            while i < len(region):
                cur = region[i]
                i += 1
                for u in adj[cur]:
                    cu = int(b[u])
                    if cu == EMPTY:
                        if not seen[u]:
                            seen[u] = True
                            region.append(u)
                    elif cu == BLACK:
                        tb = True
                    else:
                        tw = True
            if tb and not tw:
                own[region] = 1
            elif tw and not tb:
                own[region] = -1
        return own
