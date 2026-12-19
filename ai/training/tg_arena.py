# -*- coding: utf-8 -*-
"""神经网络选手 + 对局台（评估口径）。

口径纪律（沿用本工程的规矩）
--------------------------
· **换色**：每对局都成对下（同开局两色互换），先手偏置不进入胜负统计。
· **计分**：与游戏侧同一套面积计分（子 + 单色空区 + 提子 + komi）。
· **非法着法**：神经选手的着法来自合法掩码；一旦出现非法立刻抛错（不许静默改判）。
· **可复现**：每个选手持有自己的种子；同种子同预算重跑得到同一批对局（搜索退化除外）。
"""

from __future__ import annotations

import math

import numpy as np

from tg_baselines import Bot, play_game
from tg_core import BLACK, PASS, WHITE, Pos
from tg_mcts import Node, Searcher


class NNBot(Bot):
    name = "tgn"

    def __init__(self, searcher: Searcher, fast, topo, sims=None, temperature=0.0, seed=0,
                 temp_plies: int = 0):
        self.searcher = searcher
        self.fast = fast
        self.topo = topo
        self.sims = sims if sims is not None else searcher.sims
        self.temperature = temperature
        self.temp_plies = temp_plies
        self.rng = np.random.default_rng(seed)

    def move(self, pos):
        old = self.searcher.sims
        self.searcher.sims = self.sims
        root = Node(pos.copy())
        self.searcher.search_roots([root], add_noise=False)
        self.searcher.sims = old
        if root.done:
            return PASS
        N = root.N.astype(np.float64)
        # 前 `temp_plies` 手按访问次数抽样（τ=1）⇒ 双方都确定性时也能产生不同对局
        temp = self.temperature if pos.ply >= self.temp_plies else max(1.0, self.temperature)
        if temp <= 1e-6:
            return int(np.argmax(N))
        w = np.where(root.legal, N ** (1.0 / temp), 0.0)
        s = w.sum()
        if s <= 0:
            return int(np.argmax(N))
        return int(self.rng.choice(len(w), p=w / s))


def elo_diff(wins, losses, draws=0):
    """两两胜负 → Elo 差（logistic，含 400 分制）。和局按半胜计。"""
    n = wins + losses + draws
    if n == 0:
        return 0.0
    p = (wins + 0.5 * draws) / n
    p = min(max(p, 1e-3), 1 - 1e-3)
    return 400.0 * math.log10(p / (1 - p))


def opening_pos(topo, plies=6, seed=0, komi=0.0, max_ply=0):
    """造一个随机开局局面（裁判自己下，两局共用同一开局 ⇒ 成对比较的方差更小）。

    ★ 为什么必须有：`流水` 是确定性引擎，训练好的 TGN 在 τ=0 下也是确定性的 ⇒ 不给随机开局
      的话"第 2 对"与"第 1 对"会下出**一模一样**的两局，`n_pairs` 只是把同一个样本数了 n 遍。
    """
    rng = np.random.default_rng(seed)
    p = Pos(topo, komi=komi, max_ply=max_ply, superko=True)
    played = 0
    stuck = 0
    while played < plies and stuck < 60:
        legal = [int(v) for v in p.legal_moves()
                 if int(np.count_nonzero([p.b[u] == p.side for u in topo.adj[v]])) < topo.deg[v]]
        if not legal:
            stuck += 1
            p.play(PASS)
            continue
        v = int(rng.choice(legal))
        mi = p.move_info(v)
        if mi is None or not mi["legal"]:
            stuck += 1
            continue
        p.play(v, mi["caps"])
        played += 1
    return p


def match(bot_a: Bot, bot_b: Bot, topo, n_pairs=6, komi=0.0, max_ply=0, verbose=False,
          superko="recent", stop_empty=0, open_plies=0, open_seed=0):
    """成对换色对局。返回 dict：a 胜(黑+白合并)、目差均值(a 视角)、手数均值。

    `superko`：正式对局（与其他引擎对打）用 `True` = 全历史 positional superko，
    与游戏侧 `rules_kernel.gd` 同口径；训练/一般评估沿用 `"recent"`（最近 32 手）。
    `stop_empty`：盘面剩余空点 ≤ 它时裁判终止（见 `play_game` 的说明）。
    `open_plies`：每对局先用随机开局铺 `open_plies` 手（双方引擎都确定性时保证样本独立）。
    """
    a_win = 0
    b_win = 0
    draw = 0
    margin = []
    plies = []
    for i in range(n_pairs):
        start = (opening_pos(topo, open_plies, open_seed + i, komi=komi, max_ply=max_ply)
                 if open_plies > 0 else None)
        for a_is_black in (True, False):
            bb = bot_a if a_is_black else bot_b
            bw = bot_b if a_is_black else bot_a
            sb, sw, pl = play_game(bb, bw, topo, komi=komi, max_ply=max_ply,
                                   superko=superko, stop_empty=stop_empty, start=start)
            if verbose:
                print("   局%02d A执%s → 黑 %d 白 %d（%d 手）" % (
                    i, "黑" if a_is_black else "白", sb, sw, pl))
            a_score = sb if a_is_black else sw
            b_score = sw if a_is_black else sb
            if a_score > b_score:
                a_win += 1
            elif b_score > a_score:
                b_win += 1
            else:
                draw += 1
            margin.append(a_score - b_score)
            plies.append(pl)
    return {"a_win": a_win, "b_win": b_win, "draw": draw,
            "margin": float(np.mean(margin)) if margin else 0.0,
            "plies": float(np.mean(plies)) if plies else 0.0,
            "elo": elo_diff(a_win, b_win, draw)}
