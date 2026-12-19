# -*- coding: utf-8 -*-
"""参照物：三个**不用神经网络**的基准选手（评估口径的地板与台阶）。

· `RandomBot`   ：均匀随机合法着法。地板。
· `GreedyBot`   ：一手贪心（提子 > 自救打吃 > 长气 > 占场），不做搜索。工程侧"疾风"那一族
                  启发式的极简等价物，用来量「没有搜索、只有启发」能到哪。
· `RolloutMCTS` ：UCT + 均匀先验 + 随机走子到底。经典 MCTS 地板，
                  用来量「有搜索但没有网络」能到哪（这是最硬的一条参照线）。

三者都吃同一套 `tg_core.Pos`，与神经选手共用规则与计分 ⇒ 胜负可比。
"""

from __future__ import annotations

import math
import random

import numpy as np

from tg_core import BLACK, EMPTY, PASS, WHITE, Pos, opp


class Bot:
    name = "bot"

    def move(self, pos: Pos):
        raise NotImplementedError


class RandomBot(Bot):
    name = "random"

    def __init__(self, seed=0):
        self.rng = random.Random(seed)

    def move(self, pos):
        lm = pos.legal_moves()
        if not lm:
            return PASS
        return self.rng.choice(lm)


class GreedyBot(Bot):
    """单层贪心：不搜索，只看「若落子」的精确量与场。"""

    name = "greedy"

    def __init__(self, seed=0, pass_bias=0.0):
        self.rng = random.Random(seed)
        self.pass_bias = pass_bias

    def move(self, pos):
        part = pos.partition()
        gid, sizes, libsets, stones = part
        n = pos.n
        own = pos.side
        opp_c = opp(own)
        best = None
        best_s = -1e9
        for v in range(n):
            if pos.b[v] != EMPTY:
                continue
            mi = pos.move_info(v, part)
            if mi is None or not mi["legal"]:
                continue
            s = 0.0
            caps = len(mi["caps"])
            s += 40.0 * caps
            la = mi["libs"]
            s += 3.0 * min(la, 5)
            if mi["self_atari"]:
                s -= 25.0
            # 救自己只剩 1 气的块
            for u in pos.topo.adj[v]:
                if pos.b[u] == own and len(libsets[gid[u]]) == 1:
                    s += 30.0
                if pos.b[u] == opp_c and len(libsets[gid[u]]) == 1:
                    s += 10.0
            # 靠近对方 / 远离盘边（浅层启发）
            dc = 0.0
            for u in pos.topo.adj[v]:
                if pos.b[u] == opp_c:
                    dc += 1.0
            s += 1.0 * dc
            s += 0.6 * float(pos.topo.d_rim[v]) / max(float(pos.topo.d_rim.max()), 1.0)
            s += self.rng.random() * 0.5
            if s > best_s:
                best_s = s
                best = v
        if best is None:
            return PASS
        # 盘面几乎填满时停手
        if int((pos.b != EMPTY).sum()) > 0.92 * n:
            return PASS
        return best


class RolloutMCTS(Bot):
    """UCT + 随机走子。`playouts` 每次决策固定；`roll_cap` 每次 rollout 的最大手数。"""

    name = "rollmcts"

    def __init__(self, playouts=48, c=1.4, seed=0, roll_cap=260):
        self.playouts = playouts
        self.c = c
        self.rng = random.Random(seed)
        self.roll_cap = roll_cap

    def move(self, pos):
        lm = pos.legal_moves()
        if not lm:
            return PASS
        N = {v: 0 for v in lm}
        N[PASS] = 0
        W = {v: 0.0 for v in lm}
        W[PASS] = 0.0
        moves = lm + [PASS]
        for _ in range(self.playouts):
            tot = sum(N.values())
            best = None
            best_s = -1e9
            for m in moves:
                if N[m] == 0:
                    s = 1e3 + self.rng.random()     # 先各试一次
                else:
                    s = W[m] / N[m] + self.c * math.sqrt(math.log(max(tot, 1)) / N[m])
                    s += self.rng.random() * 1e-6
                if s > best_s:
                    best_s = s
                    best = m
            v = self._rollout(pos, best)
            N[best] += 1
            W[best] += v
        best = max(moves, key=lambda m: (N[m], W[m] / max(N[m], 1)))
        return best

    def _rollout(self, pos, first):
        p = pos.copy()
        p.superko = False
        mi = p.move_info(first) if first != PASS else None
        p.play(first, mi["caps"] if mi else None)
        steps = 0
        while not p.over and steps < self.roll_cap:
            lm = p.legal_moves(superko=False)
            if not lm:
                p.play(PASS)
            else:
                p.play(self.rng.choice(lm))
            steps += 1
        rb = p.result_black()
        return rb if pos.side == BLACK else -rb


def play_game(bot_black: Bot, bot_white: Bot, topo, komi=0.0, max_ply=0, superko="recent",
              stop_empty: int = 0, verbose: bool = False, start=None):
    """下一整局，返回 (黑分, 白分, 手数)。

    `stop_empty > 0` 时，裁判在**盘面剩余空点 ≤ stop_empty** 时立刻终止并计分。
    ★ 为什么需要它：本工程的引擎都可以"永不主动停手"（`流水` 只在一盘空点都没了才返回 −1，
      TGN 的停手门也能收到最严），两两对局就会一路填子—提子地循环到 `max_ply`，
      终局分数被"提子数"灌成四位数，胜负退化成收官阶段的奇偶。这条终止规则**双方同口径**、
      不改任何一方的着法选择，只是把"该收官了"这件事交给裁判。

    `start`：从给定局面接着下（成对换色实验的随机开局；`Pos` 会被拷一份，不影响调用方）。
    """
    p = start.copy() if start is not None else Pos(topo, komi=komi, max_ply=max_ply,
                                                   superko=superko)
    while not p.over:
        bot = bot_black if p.side == BLACK else bot_white
        m = bot.move(p)
        if m >= topo.n:                 # 神经选手用下标 n 表示停手
            m = PASS
        mi = p.move_info(m) if m != PASS else None
        if mi is not None and not mi["legal"]:
            raise RuntimeError("引擎给出非法着法 %s（%s）" % (m, bot.name))
        p.play(m, mi["caps"] if mi else None)
        if verbose:
            print("      %3d %s → %s" % (p.ply, "黑" if bot is bot_black else "白",
                                          "停手" if m == PASS else int(m)))
        if stop_empty > 0 and int((p.b == EMPTY).sum()) <= stop_empty:
            break
    sb, sw = p.score()
    return sb, sw, p.ply
