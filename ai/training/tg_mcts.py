# -*- coding: utf-8 -*-
"""批量 PUCT 搜索（自对弈与评估共用）。

结构
----
`Forest`：G 局**同步推进**——每一手让所有局各跑一次模拟、把叶子攒成一批送进网络，
这样 GPU 一次前向就吃掉 G 个点（G=256 时网络耗时可忽略，瓶颈是 Python 的树操作）。

数（口径）
---------
· Q 存在于**该节点的行棋方视角**；回传时逐层变号（标准 AZ 口径）。
· 虚拟损失：选中即 `N+=1, W-=1`，回传时先 `W+=1` 再加真值 —— 两者不能合并写。
· 终局（连停两手 / 达 max_ply）：叶子不再展开，直接用终局目差（面积计分）作价值。
· 根节点加 Dirichlet 噪声（自对弈）；评估时关闭。
· 温度：前 `temp_plies` 手按 N^(1/τ) 采样（τ=1），之后 τ→0（取最大访问数）。
"""

from __future__ import annotations

import numpy as np
import torch

from tg_core import BLACK, PASS, WHITE, Pos


def pass_allowed(pos, empty_frac: float = 0.08, floor_empties: int = 4) -> bool:
    """**停手门**（搜索侧的引导约束，自对弈与评估同口径）。

    为什么需要它（两次实测的教训）
    ----------------------------
    ① 早先按「手数 ≥ 0.3n 才可停手」放开，结果**双方在盘面约 40% 满时互相停手**就终局了：
       胜负由提子差决定，而提子差在这种半空盘上几乎全是噪声 ⇒ 目标 z 近乎常数，
       一代代训下来黑方全灭、白方 60+/64 全胜（`out_pilot` 日志），信号彻底塌掉。
    ② 本工程的计分把**提子数也算进总分**（`_compute_scores()`：子+空区+提子），
       所以「填子被提」是双倍亏损 ⇒ 越早停手越像最优，形成稳定坏均衡。

    这里改成「**盘面接近填满才允许停手**」：空点 ≤ max(4, 0.08n) 或已无合法着法。
    这恰好也是本项目 `GreedyBot` 的收官口径（占用 > 92% 即停手）——实测贪心自战在 13×13
    彭罗斯盘上 160 手、黑白 3:5、平均目差 -1.2，说明「下到接近填满再停」这套口径本身是公平的；
    而放开到 50% 满就停手，胜负会退化成「半空盘上谁的空区大」，z 变成噪声。
    规则本身没改（游戏侧随时可停手）；这是训练/评估共用的**回合约束**。
    """
    n_empty = int(np.count_nonzero(pos.b == 0))
    return n_empty <= max(floor_empties, int(empty_frac * pos.n))


class NetEval:
    """torch 前向的薄包装：把一批特征 → (先验概率, 胜率, 归属)。

    `prior_eps > 0` 时按 (1-ε)·网络 + ε·`tg_prior.heuristic_prior` 混合先验
    —— 这是**冷启动用的先验初始化**，随代数衰减到 0（评估时恒为 0）。
    """

    def __init__(self, model, topo, device="cpu", prior_eps: float = 0.0,
                 prior_temp: float = 6.0):
        self.model = model
        self.device = device
        self.n = topo.n
        self.topo = topo
        self.prior_eps = float(prior_eps)
        self.prior_temp = float(prior_temp)
        adj = topo.adj_pad.astype(np.int64)
        nb = np.zeros_like(adj, dtype=bool)
        for i in range(topo.n):
            nb[i, :topo.deg[i]] = True
        self.adj_pad = torch.from_numpy(adj).to(device)
        self.nb_mask = torch.from_numpy(nb).to(device)
        self.dist_bin = torch.from_numpy(topo.dist_bin.astype(np.int64)).to(device)

    @torch.no_grad()
    def __call__(self, Xs, Gs, masks):
        x = torch.from_numpy(np.stack(Xs)).to(self.device)
        g = torch.from_numpy(np.stack(Gs)).to(self.device)
        m = torch.from_numpy(np.stack(masks)).to(self.device)
        logits, v, own = self.model(x, g, self.adj_pad, self.nb_mask, self.dist_bin)
        z = logits.masked_fill(~m, -1e9)
        p = torch.softmax(z, dim=-1)
        p = p.cpu().numpy().astype(np.float32)
        if self.prior_eps > 0.0:
            Xb = np.stack(Xs)
            p = self._blend(p, Xb)
        return (p, v.cpu().numpy().astype(np.float32),
                own.cpu().numpy().astype(np.float32))

    def _blend(self, p, Xb):
        import tg_prior
        return tg_prior.blend(p, Xb, self.topo, self.prior_eps, self.prior_temp)


class Node:
    __slots__ = ("pos", "P", "N", "W", "legal", "children", "done", "z", "caps", "expanded")

    def __init__(self, pos: Pos):
        self.pos = pos
        n = pos.n
        self.P = np.zeros(n + 1, dtype=np.float32)
        self.N = np.zeros(n + 1, dtype=np.int32)
        self.W = np.zeros(n + 1, dtype=np.float32)
        self.legal = np.zeros(n + 1, dtype=bool)
        self.children = {}
        self.caps = {}
        self.expanded = False
        self.done = pos.over
        self.z = 0.0
        if self.done:
            rb = pos.result_black()
            self.z = rb if pos.side == BLACK else -rb


class Searcher:
    def __init__(self, fast, neteval: NetEval, sims: int = 64, c_puct: float = 1.6,
                 dir_alpha: float = 0.3, dir_eps: float = 0.25, temp_plies: int = 20,
                 rng=None, vloss: float = 1.0, pass_frac: float = 0.08,
                 pass_floor: int = 4, eye_guard: bool = False):
        self.fast = fast
        self.net = neteval
        self.sims = sims
        self.c_puct = c_puct
        self.dir_alpha = dir_alpha
        self.dir_eps = dir_eps
        self.temp_plies = temp_plies
        self.rng = rng or np.random.default_rng()
        self.vloss = vloss
        # 停手门口径（见 `pass_allowed` 的说明）。对外对局时把它收到 0/0 ⇒ 只在一盘空点
        # 都没了才停手，与「流水」（无空点才停）同口径，避免"我早停一手、对手白填一片"。
        self.pass_frac = float(pass_frac)
        self.pass_floor = int(pass_floor)
        # 根节点禁止「填自己的单点眼」：只改取手/目标，不改搜索树的展开。
        self.eye_guard = bool(eye_guard)

    def _bad_eye(self, root):
        if not self.eye_guard or root.done:
            return set()
        from _ld_geom import bad_eye_moves
        legal = set(int(v) for v in np.flatnonzero(root.legal) if int(v) < root.pos.n)
        return bad_eye_moves(root.pos.b.tolist(), self.fast.topo.adj, root.pos.side,
                             legal, root.caps)

    # ---------- 单局面的「一手」搜索 ----------
    def search_roots(self, roots, add_noise=True):
        """对一批根节点（每局一个）各跑 `sims` 次模拟。就地更新这些节点。"""
        need_feat = []
        for _ in range(self.sims):
            leaves = []
            for r in roots:
                if r.done:
                    continue
                leaf, path = self._descend(r)
                leaves.append((leaf, path))
            if not leaves:
                break
            todo = [(i, leaf, path) for i, (leaf, path) in enumerate(leaves) if not leaf.done]
            # 先把终局叶子回传（不需要网络）
            for i, (leaf, path) in enumerate(leaves):
                if leaf.done:
                    self._backup(path, leaf.z)
            if todo:
                Xs, Gs, ms = [], [], []
                for i, leaf, path in todo:
                    ex = self.fast.analyze(leaf.pos)
                    X, G = self.fast.features(leaf.pos, ex)
                    m = np.zeros(leaf.pos.n + 1, dtype=bool)
                    m[ex["legal"]] = True
                    # 停手：受「停手门」约束；若一个合法点都没有则必须允许
                    m[leaf.pos.n] = bool(pass_allowed(leaf.pos, self.pass_frac,
                                                      self.pass_floor) or len(ex["legal"]) == 0)
                    leaf.caps = ex["caps"]
                    Xs.append(X)
                    Gs.append(G)
                    ms.append(m)
                P, V, OWN = self.net(Xs, Gs, ms)
                for k, (i, leaf, path) in enumerate(todo):
                    leaf.P = P[k]
                    leaf.legal = ms[k]
                    leaf.expanded = True
                    self._backup(path, float(V[k]))
        if add_noise:
            for r in roots:
                self._add_noise(r)
        return roots

    def _descend(self, root):
        node = root
        path = []
        while True:
            if not node.expanded:
                return node, path          # 未展开的节点就是本次要评估的叶子
            if node.done:
                return node, path
            m = self._select(node)
            node.N[m] += 1
            node.W[m] -= self.vloss
            path.append((node, m))
            ch = node.children.get(m)
            if ch is None:
                npos = node.pos.copy()
                mv = PASS if m >= node.pos.n else m          # 下标 n = 停手
                caps = node.caps.get(m)
                npos.play(mv, caps)
                ch = Node(npos)
                node.children[m] = ch
                return ch, path
            node = ch
            if node.done:
                return node, path

    def _select(self, node):
        """选择：Q + 探索项。

        ★ 探索项为什么不是教科书 PUCT
        --------------------------------
        经典 PUCT 用 `c·P·sqrt(N)/(1+n)`。这个式子在**先验平坦**（L=170 个合法点、P≈1/170）
        且模拟次数很少（32~64）时**几乎不探索**：Q 的量级是 O(0.01~0.1)，而 U 只有
        c·P·sqrt(N) ≈ 0.01，于是搜索死死咬住第一个叶子给出的估值（实测：8 次模拟全给同一手）。
        AlphaZero 能这么写，是因为它的先验早已锐利（P≈0.3），且每手几千次模拟。

        这里改成「**按均匀先验归一** + log 增长」的混合式：
            u = c · (P·L) · sqrt( log(N+1) / (1+n) )
        其中 L = 该节点的合法着法数。平坦先验时 P·L = 1，退回标准 UCT（探索足够）；
        网络变锐（P 大）时 P·L 同步放大，探索自动集中到网络看好的点上。
        这样同一个 c 在小盘/大盘、平先验/锐先验下都量纲可比 —— 迁移时不用重调。
        """
        N = node.N
        W = node.W
        P = node.P
        L = float(max(int(node.legal.sum()), 1))
        sN = float(N.sum())
        q = np.where(N > 0, W / np.maximum(N, 1), 0.0)
        u = self.c_puct * (P * L) * np.sqrt(np.log(sN + 1.0) / (1.0 + N))
        sc = q + u
        sc[~node.legal] = -1e9
        return int(np.argmax(sc))

    def _backup(self, path, v):
        sgn = -1.0
        for nd, m in reversed(path):
            nd.W[m] += 1.0 + sgn * v      # 1.0 = 撤销虚拟损失
            sgn = -sgn

    def _add_noise(self, root):
        if not root.legal.any() or root.done:
            return
        idx = np.flatnonzero(root.legal)
        noise = self.rng.dirichlet([self.dir_alpha] * len(idx))
        root.P[idx] = (1.0 - self.dir_eps) * root.P[idx] + self.dir_eps * noise

    # ---------- 从根节点取着法 ----------
    def pick(self, root, ply):
        legal = root.legal
        N = root.N.astype(np.float64)
        bad = self._bad_eye(root)
        if bad:
            legal = legal.copy()
            legal[list(bad)] = False
            N[list(bad)] = -1.0
            if not legal.any():
                legal = root.legal
                N = root.N.astype(np.float64)
        if ply < self.temp_plies:
            w = np.where(legal, N, 0.0)          # τ=1：按访问次数抽样
            s = w.sum()
            if s <= 0:
                idx = np.flatnonzero(legal)
                return int(self.rng.choice(idx))
            p = w / s
            return int(self.rng.choice(len(p), p=p))
        # τ→0：取访问最多者，但**并列时随机**（否则恒取最小下标 ⇒ 同色总是先手抢同一片区域）
        N = np.where(legal, N, -1.0)
        best = N.max()
        cand = np.flatnonzero(N >= best - 1e-9)
        if cand.size == 1:
            return int(cand[0])
        return int(self.rng.choice(cand))

    def root_pi(self, root):
        N = root.N.astype(np.float64)
        bad = self._bad_eye(root)
        if bad:
            N[list(bad)] = 0.0
        s = N.sum()
        return (N / s) if s > 0 else root.legal.astype(np.float64) / max(root.legal.sum(), 1)


class GameRec:
    """一局的训练记录：逐手 (盘面, 行棋方, 劫点, 手数, π 稀疏) + 终局 z 与归属。"""

    __slots__ = ("states", "sides", "kos", "plies", "pis", "moves", "z_black", "margin_black",
                 "own", "n", "komi")

    def __init__(self, n):
        self.n = n
        self.states = []
        self.sides = []
        self.kos = []
        self.plies = []
        self.pis = []          # 稀疏：list of (idx array, prob array)
        self.moves = []
        self.z_black = 0.0
        # 终局目差（黑 - 白，含贴目）；价值头改「目差回归」时用它做连续标签。
        self.margin_black = 0.0
        self.own = None
        # ★ 本局实际使用的贴目。训练时重算特征**必须**用它（特征里有 komi 通道），
        #   否则每局的贴目与标签对不上，价值头学到的仍是"轮到谁谁赢"。
        self.komi = 0.0


def _random_opening(topo, komi, open_plies, seed, max_ply=0):
    """随机铺 open_plies 手，作为自对弈的多样化开局（不记录为训练样本）。

    不直接用 `tg_arena.opening_pos`：那会引入循环导入。这里只做同样的合法随机落子；
    开局阶段不可能出现单点眼，因此不必做眼位过滤。
    """
    rng = np.random.default_rng(int(seed))
    p = Pos(topo, komi=float(komi), max_ply=max_ply, superko="recent")
    tries = 0
    while p.ply < int(open_plies) and tries < int(open_plies) * 8:
        lm = [int(v) for v in p.legal_moves()]
        if not lm:
            break
        v = int(rng.choice(lm))
        mi = p.move_info(v)
        tries += 1
        if mi is None or not mi["legal"]:
            continue
        p.play(v, mi["caps"])
    return p


def _policy_opening(searcher, fast, topo, komi, open_plies, seed, max_ply=0, temp=1.0):
    """按网络先验采样开局，而不是均匀随机落子。

    与 `_random_opening` 一样，这几手**不记录为训练样本**；区别是每手从当前网络的
    policy softmax（温度 temp）里抽，避免把明显不自然的随机形状带进后续训练分布。
    """
    rng = np.random.default_rng(int(seed))
    p = Pos(topo, komi=float(komi), max_ply=max_ply, superko="recent")
    tau = max(float(temp), 1e-3)
    for _ in range(int(open_plies)):
        ex = fast.analyze(p)
        legal = np.asarray(ex["legal"], dtype=np.int64)
        if legal.size == 0:
            break
        X, G = fast.features(p, ex)
        m = np.zeros(p.n + 1, dtype=bool)
        m[legal] = True
        m[p.n] = False                    # 开局阶段不采样停手
        prob, _, _ = searcher.net([X], [G], [m])
        q = np.asarray(prob[0][:p.n], dtype=np.float64)
        q[~m[:p.n]] = 0.0
        if tau != 1.0:
            q = np.power(q, 1.0 / tau)
        s = q.sum()
        v = int(rng.choice(p.n, p=q / s)) if s > 0 else int(rng.choice(legal))
        mi = p.move_info(v)
        if mi is None or not mi["legal"]:
            continue
        p.play(v, mi["caps"])
    return p


def play_forest(searcher: Searcher, fast, topo, games, komi=0.0, max_ply=0,
                record=True, resign_value=None, komi_range=0.0,
                komi_g0=0, komi_total=0, open_plies=0, open_seed=0,
                open_mode="random", open_temp=1.0):
    """G 局同步自对弈，返回 (GameRec 列表, 统计)。"""
    n = topo.n
    recs = [GameRec(n) for _ in range(games)]
    roots = []
    # ★ komi 随机化（2026-12-02）：贴目为零时深搜让黑胜率达到 97%，价值标签退化成
    #   "执黑必胜"，L_val 掉到 0.014 却什么都没学到（见《试点结果_20261202》）。
    #   这里把每代的对局在 [komi-range, komi+range] 上**等间距铺开**：
    #   ① 对局重新平衡 ⇒ 价值标签恢复信息量；② 网络学会按贴目走棋（komi 本来就是输入特征）；
    #   ③ 比随机抽样更均匀地覆盖贴目轴，且完全可复现（不依赖 RNG 状态）。
    if komi_range > 0.0:
        total = int(komi_total) if komi_total else int(games)
        _ks = [komi + komi_range * (2.0 * ((komi_g0 + g) + 0.5) / total - 1.0)
               for g in range(games)]
    else:
        _ks = [komi] * games
    for g in range(games):
        if open_plies > 0:
            if open_mode == "policy":
                pos = _policy_opening(searcher, fast, topo, float(_ks[g]), open_plies,
                                      int(open_seed) + 1009 * g, max_ply=max_ply,
                                      temp=open_temp)
            else:
                pos = _random_opening(topo, float(_ks[g]), open_plies,
                                      int(open_seed) + 1009 * g, max_ply=max_ply)
        else:
            pos = Pos(topo, komi=float(_ks[g]), max_ply=max_ply, superko="recent")
        recs[g].komi = float(_ks[g])
        roots.append(Node(pos))
    alive = [True] * games
    ply = 0
    while any(alive):
        act = [i for i in range(games) if alive[i]]
        # 每手：重建根（上一手的子树直接丢弃 —— 省内存、也避免旧树把搜索带偏）
        cur = [roots[i] for i in act]
        searcher.search_roots(cur, add_noise=True)
        for k, i in enumerate(act):
            root = cur[k]
            if root.done:
                alive[i] = False
                continue
            m = searcher.pick(root, ply)
            if record:
                pi = searcher.root_pi(root)
                nz = np.flatnonzero(pi > 1e-6)
                recs[i].states.append(root.pos.b.copy())
                recs[i].sides.append(root.pos.side)
                recs[i].kos.append(root.pos.ko)
                recs[i].plies.append(root.pos.ply)
                recs[i].pis.append((nz.astype(np.int16), pi[nz].astype(np.float32)))
                recs[i].moves.append(int(m))
            npos = root.pos.copy()
            npos.play(PASS if m >= n else m, root.caps.get(m))
            roots[i] = Node(npos)
        ply += 1
        if ply > 4 * n + 10:
            for i in act:
                alive[i] = False
    out = []
    for i in range(games):
        r = recs[i]
        # 终局：把最后一手的局面（roots）当终局盘面
        endpos = roots[i].pos
        bsc, wsc = endpos.score()
        r.z_black = endpos.result_black()
        r.margin_black = float(bsc - wsc)
        r.own = endpos.ownership().astype(np.int8)
        out.append(r)
    return out
