# -*- coding: utf-8 -*-
"""numba 加速的规则 + 特征内核（自对弈热点）。

为什么需要这一层
----------------
纯 Python 的 `tg_core.Pos` + `tg_feat.expand` 一次展开约 **1 ms**（partition 0.09 ms +
逐空点 move_info 0.6 ms + 特征 0.4 ms）。自对弈一代 = 局数 × 手数 × 一次模拟一次展开，
1 ms 会让「256 局 × 180 手 × 64 次模拟」= 2.95M 次展开要 **49 分钟** —— 预算全烧在 Python 里。
本文件把这两件事编译成机器码，实测目标 20~50 µs/次展开。

口径纪律
--------
**本文件不新造规则**：`analyze()` 与 `tg_core.Pos.move_info()` 逐位等价，
`features()` 与 `tg_feat.batch_from()` 数值等价（float32 容差）。
两条都有对拍判据（`tg_selftest.py --fast`），红一条就不许上算力。
"""

from __future__ import annotations

import numpy as np

from tg_core import BLACK, EMPTY, WHITE
import tg_feat

try:
    from numba import njit
    HAS_NUMBA = True
except Exception:      # pragma: no cover
    HAS_NUMBA = False

    def njit(*a, **kw):
        if a and callable(a[0]):
            return a[0]

        def deco(f):
            return f
        return deco

LIB_CAP = 8.0
DCAP = 9.0
F_COUNT = len(tg_feat.FEATS)
IDX = tg_feat.IDX
PHI1, PHI2 = 12, 40

# 通道下标（numba 里用全局常量；与 tg_feat.FEATS 同名同序）
I_OWN = IDX["own"]
I_OPP = IDX["opp"]
I_EMPTY = IDX["empty"]
I_OWN_LIBS = IDX["own_libs"]
I_OWN_SIZE = IDX["own_size"]
I_OWN_ATARI = IDX["own_atari"]
I_OPP_LIBS = IDX["opp_libs"]
I_OPP_SIZE = IDX["opp_size"]
I_OPP_ATARI = IDX["opp_atari"]
I_MV_LIBS = IDX["mv_libs"]
I_MV_CAPS = IDX["mv_caps"]
I_MV_ATARI = IDX["mv_self_atari"]
I_MV_CONN = IDX["mv_connect"]
I_MV_KO = IDX["mv_ko"]
I_MV_LEGAL = IDX["mv_legal"]
I_D_OWN = IDX["d_own"]
I_D_OPP = IDX["d_opp"]
I_DEG = IDX["deg"]
I_RIM = IDX["rim"]
I_D_RIM = IDX["d_rim"]
I_RADIAL = IDX["radial"]
I_AREA = IDX["area"]
I_PHI1 = IDX["phi16"]
I_PHI2 = IDX["phi64"]
I_R1O = IDX["r1_own"]
I_R1P = IDX["r1_opp"]
I_R2O = IDX["r2_own"]
I_R2P = IDX["r2_opp"]


# ============================ 内核 1：展开 ============================

@njit(cache=True)
def _analyze(b, ko, side, adj, deg, n, D):
    gid = np.full(n, -1, np.int32)
    gsize = np.zeros(n, np.int32)
    glib = np.zeros(n, np.int32)
    stone_ptr = np.zeros(n + 1, np.int32)
    stone_cells = np.empty(n, np.int32)
    lib_ptr = np.zeros(n + 1, np.int32)
    lib_cells = np.empty(n * D, np.int32)
    mark = np.zeros(n, np.int32)
    stack = np.empty(n, np.int32)
    ng = 0
    for s in range(n):
        c = b[s]
        if c == 0 or gid[s] >= 0:
            continue
        gid[s] = ng
        stack[0] = s
        top = 1
        nst = 0
        nlib = 0
        epoch = ng + 1
        base_s = stone_ptr[ng]
        base_l = lib_ptr[ng]
        while top > 0:
            top -= 1
            cur = stack[top]
            stone_cells[base_s + nst] = cur
            nst += 1
            for k in range(deg[cur]):
                u = adj[cur, k]
                cu = b[u]
                if cu == 0:
                    if mark[u] != epoch:
                        mark[u] = epoch
                        lib_cells[base_l + nlib] = u
                        nlib += 1
                elif cu == c and gid[u] < 0:
                    gid[u] = ng
                    stack[top] = u
                    top += 1
        gsize[ng] = nst
        glib[ng] = nlib
        stone_ptr[ng + 1] = base_s + nst
        lib_ptr[ng + 1] = base_l + nlib
        ng += 1

    legal = np.zeros(n, np.bool_)
    libs_after = np.zeros(n, np.int32)
    self_atari = np.zeros(n, np.bool_)
    conn = np.zeros(n, np.bool_)
    caps_n = np.zeros(n, np.int32)
    caps_sz = np.zeros(n, np.int32)
    caps_grp = np.full((n, D), -1, np.int32)
    mark2 = np.zeros(n, np.int32)
    for v in range(n):
        if b[v] != 0 or v == ko:
            continue
        e2 = ng + v + 1
        cnt = 0
        ncap = 0
        connect = False
        for k in range(deg[v]):
            u = adj[v, k]
            cu = b[u]
            if cu == 0:
                if mark2[u] != e2:
                    mark2[u] = e2
                    cnt += 1
            elif cu == side:
                g = gid[u]
                lg = glib[g]
                if lg > 1:
                    connect = True
                    for t in range(lib_ptr[g], lib_ptr[g + 1]):
                        w = lib_cells[t]
                        if w != v and mark2[w] != e2:
                            mark2[w] = e2
                            cnt += 1
            else:
                g = gid[u]
                if glib[g] == 1:
                    dup = False
                    for q in range(ncap):
                        if caps_grp[v, q] == g:
                            dup = True
                            break
                    if not dup:
                        caps_grp[v, ncap] = g
                        ncap += 1
                        caps_sz[v] += gsize[g]
        # 提子腾出的气：被提组里**邻接本点**的格点（对方组的气只剩 v 这一条）
        for q in range(ncap):
            g = caps_grp[v, q]
            for t in range(stone_ptr[g], stone_ptr[g + 1]):
                u = stone_cells[t]
                for k in range(deg[v]):
                    if adj[v, k] == u:
                        if mark2[u] != e2:
                            mark2[u] = e2
                            cnt += 1
                        break
        libs_after[v] = cnt
        legal[v] = cnt > 0
        caps_n[v] = ncap
        self_atari[v] = (cnt == 1 and ncap == 0)
        conn[v] = connect and cnt > 1
    return legal, libs_after, self_atari, conn, caps_n, caps_sz, caps_grp, gid, glib, gsize


# ============================ 内核 2：点特征 ============================

@njit(cache=True)
def _phi(b, side, adj, deg, n, iters, out):
    # 绝对口径：黑边界 = 1 / 白边界 = 0（视角化留到特征里乘 sgn，与 tg_feat.phi_field 同式）
    for v in range(n):
        c = b[v]
        out[v] = 1.0 if c == 1 else (0.0 if c == 2 else 0.5)
    buf = np.empty(n, np.float32)
    for _ in range(iters):
        for v in range(n):
            if b[v] == 0:
                s = 0.0
                for k in range(deg[v]):
                    s += out[adj[v, k]]
                buf[v] = s / deg[v]
        for v in range(n):
            if b[v] == 0:
                out[v] = buf[v]


@njit(cache=True)
def _hops(b, color, adj, deg, n, cap, out):
    q = np.empty(n, np.int32)
    head = 0
    tail = 0
    for v in range(n):
        if b[v] == color:
            out[v] = 0
            q[tail] = v
            tail += 1
    while head < tail:
        cur = q[head]
        head += 1
        dn = out[cur] + 1
        if dn > cap:
            continue
        for k in range(deg[cur]):
            u = adj[cur, k]
            if out[u] > dn:
                out[u] = dn
                q[tail] = u
                tail += 1


@njit(cache=True)
def _features(b, side, ko, gid, glib, gsize, libs_after, legal, self_atari, conn, caps_n, caps_sz,
              adj, deg, n, D, stat, r2_pad, r2_cnt, it1, it2):
    X = np.zeros((n, F_COUNT), np.float32)
    o = 3 - side
    phi1 = np.empty(n, np.float32)
    phi2 = np.empty(n, np.float32)
    _phi(b, side, adj, deg, n, it1, phi1)
    _phi(b, side, adj, deg, n, it2, phi2)
    dmy = np.full(n, DCAP, np.int32)
    dops = np.full(n, DCAP, np.int32)
    _hops(b, side, adj, deg, n, int(DCAP), dmy)
    _hops(b, o, adj, deg, n, int(DCAP), dops)
    max_rim = 0.0
    for v in range(n):
        if stat[v, 2] > max_rim:
            max_rim = stat[v, 2]
    if max_rim <= 0.0:
        max_rim = 1.0
    sgn = 1.0 if side == BLACK else -1.0
    for v in range(n):
        c = b[v]
        isown = 1.0 if c == side else 0.0
        isopp = 1.0 if c == o else 0.0
        X[v, I_OWN] = isown
        X[v, I_OPP] = isopp
        X[v, I_EMPTY] = 1.0 if c == 0 else 0.0
        if c != 0:
            g = gid[v]
            lib = glib[g]
            szn = gsize[g] * 4.0 / n
            if szn > 1.0:
                szn = 1.0
            libn = lib if lib < 8 else 8
            atari = 1.0 if lib == 1 else 0.0
            X[v, I_OWN_LIBS] = libn / LIB_CAP * isown
            X[v, I_OWN_SIZE] = szn * isown
            X[v, I_OWN_ATARI] = atari * isown
            X[v, I_OPP_LIBS] = libn / LIB_CAP * isopp
            X[v, I_OPP_SIZE] = szn * isopp
            X[v, I_OPP_ATARI] = atari * isopp
        la = libs_after[v]
        X[v, I_MV_LIBS] = (la if la < 8 else 8) / LIB_CAP
        cc = caps_sz[v] * 2.0
        X[v, I_MV_CAPS] = (cc if cc < 4.0 else 4.0) / 4.0
        X[v, I_MV_ATARI] = 1.0 if self_atari[v] else 0.0
        X[v, I_MV_CONN] = 1.0 if conn[v] else 0.0
        X[v, I_MV_KO] = 1.0 if v == ko else 0.0
        X[v, I_MV_LEGAL] = 1.0 if legal[v] else 0.0
        X[v, I_D_OWN] = dmy[v] / DCAP
        X[v, I_D_OPP] = dops[v] / DCAP
        X[v, I_PHI1] = (2.0 * phi1[v] - 1.0) * sgn
        X[v, I_PHI2] = (2.0 * phi2[v] - 1.0) * sgn
        X[v, I_DEG] = stat[v, 0]
        X[v, I_RIM] = stat[v, 1]
        X[v, I_D_RIM] = stat[v, 2] / max_rim
        X[v, I_RADIAL] = stat[v, 3]
        X[v, I_AREA] = stat[v, 4]
        r1o = 0.0
        r1p = 0.0
        for k in range(deg[v]):
            u = adj[v, k]
            if b[u] == side:
                r1o += 1.0
            elif b[u] == o:
                r1p += 1.0
        r2o = 0.0
        r2p = 0.0
        cnt2 = r2_cnt[v]
        for k in range(cnt2):
            u = r2_pad[v, k]
            if b[u] == side:
                r2o += 1.0
            elif b[u] == o:
                r2p += 1.0
        X[v, I_R1O] = r1o / deg[v]
        X[v, I_R1P] = r1p / deg[v]
        if cnt2 > 0:
            X[v, I_R2O] = r2o / cnt2
            X[v, I_R2P] = r2p / cnt2
    G = np.zeros(7, np.float32)
    emp = 0
    mine = 0
    theirs = 0
    a1 = 0
    a2 = 0
    for v in range(n):
        c = b[v]
        if c == 0:
            emp += 1
        elif c == side:
            mine += 1
            if glib[gid[v]] == 1:
                a1 += 1
        else:
            theirs += 1
            if glib[gid[v]] == 1:
                a2 += 1
    G[1] = emp / n
    G[2] = (mine - theirs) / n
    G[4] = 1.0 if side == BLACK else -1.0
    G[5] = a1 * 4.0 / n
    G[6] = a2 * 4.0 / n
    return X, G


class FastBoard:
    """一张盘的内核打包；接口与 `tg_core.Pos + tg_feat.expand` 等价。"""

    def __init__(self, topo):
        self.topo = topo
        self.n = topo.n
        self.adj = np.ascontiguousarray(topo.adj_pad, dtype=np.int32)
        self.deg = np.ascontiguousarray(topo.deg, dtype=np.int32)
        self.D = int(topo.deg_max)
        self.stat = np.ascontiguousarray(tg_feat.static_feats(topo))
        # 2 跳环（按跳数精确分组，不用 n² 距离矩阵扫）
        r2 = []
        max2 = 1
        for v in range(self.n):
            s = set()
            for u in topo.adj[v]:
                for w in topo.adj[u]:
                    if w != v and topo.dist[v, w] == 2:
                        s.add(w)
            lst = sorted(s)
            r2.append(lst)
            max2 = max(max2, len(lst))
        r2_pad = np.zeros((self.n, max2), np.int32)
        r2_cnt = np.zeros(self.n, np.int32)
        for v, lst in enumerate(r2):
            r2_pad[v, :len(lst)] = lst
            r2_cnt[v] = len(lst)
        self.r2_pad = r2_pad
        self.r2_cnt = r2_cnt

    def analyze(self, pos) -> dict:
        b = np.ascontiguousarray(pos.b, dtype=np.int8)
        legal, libs_after, self_atari, conn, caps_n, caps_sz, caps_grp, gid, glib, gsize = _analyze(
            b, int(pos.ko), int(pos.side), self.adj, self.deg, self.n, self.D)
        mv = np.flatnonzero(legal)
        caps = {}
        for v in mv:
            k = int(caps_n[v])
            if k:
                grps = caps_grp[v, :k]
                caps[int(v)] = tuple(int(x) for x in np.flatnonzero(np.isin(gid, grps)))
        return {"legal": mv, "legal_mask": legal, "libs_after": libs_after,
                "self_atari": self_atari, "conn": conn, "caps": caps, "gid": gid,
                "glib": glib, "gsize": gsize, "caps_n": caps_n, "caps_sz": caps_sz, "b": b}

    def features(self, pos, ex) -> tuple:
        X, G = _features(np.ascontiguousarray(pos.b, dtype=np.int8), int(pos.side), int(pos.ko),
                         ex["gid"], ex["glib"], ex["gsize"], ex["libs_after"],
                         ex["legal_mask"], ex["self_atari"], ex["conn"],
                         ex["caps_n"], ex["caps_sz"],
                         self.adj, self.deg, self.n, self.D, self.stat,
                         self.r2_pad, self.r2_cnt, PHI1, PHI2)
        G = np.array(G, dtype=np.float32)
        G[0] = pos.ply / max(self.n, 1)
        G[3] = pos.komi / 10.0
        return np.array(X, dtype=np.float32), G
