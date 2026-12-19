# -*- coding: utf-8 -*-
"""自对弈的并行外壳：多进程各跑一批对局，权重按代同步。

为什么值得上多进程
----------------
单次「展开」在 numba 里约 93 µs（analyze 64 + features 29），是自对弈的硬成本；
一代 256 局 × 180 手 × 64 模拟 = 2.95M 次展开 ≈ 4.6 分钟/代，全在 **Python/numba 侧**。
GPU 前向只占几十秒 ⇒ 多开几个进程就是接近线性的吞吐提升（8 进程 ≈ 8 倍），
远比换更快的卡划算。每个进程用同一份权重、不同种子，各跑 `games/workers` 局。

⚠️ 有些沙箱禁止命名管道（Windows 本机实测 ProcessPoolExecutor 起不来）⇒ 这里探测失败就
**退化为单进程**并打印一行警告，绝不静默改预算。
"""

from __future__ import annotations

import time

import numpy as np
import torch

import tg_core
import tg_fast
import tg_feat
import tg_mcts
import tg_net

_CFG = {}


def _init(cfg):
    _CFG.update(cfg)


def _worker(task):
    """在一个子进程里跑一批对局，返回 GameRec 列表（可 pickle）。"""
    from tg_mcts import NetEval, Searcher, play_forest
    dev = _CFG.get("worker_device", "cpu")
    if dev == "auto":
        dev = "cuda" if torch.cuda.is_available() else "cpu"
    if dev == "cpu":
        torch.set_num_threads(1)          # 多进程时避免线程互抢
    topo = tg_core.load_boards()[task["board"]]
    fast = tg_fast.FastBoard(topo)
    model = tg_net.TGN(len(tg_feat.FEATS), len(tg_feat.GLOBALS), d=_CFG["dim"],
                       local_layers=_CFG["local_layers"], global_layers=_CFG["global_layers"],
                       heads=_CFG["heads"], ffn=int(_CFG.get("ffn", 0)))
    ck = torch.load(task["weights"], map_location="cpu", weights_only=False)
    model.load_state_dict(ck["model"])
    model.to(dev)
    model.eval()
    meta = ck.get("meta", {})
    nev = NetEval(model, topo, dev, prior_eps=float(meta.get("prior_eps", 0.0)),
                  prior_temp=float(meta.get("prior_temp", 6.0)))
    sr = Searcher(fast, nev, sims=task["sims"], c_puct=task["c_puct"],
                  dir_alpha=task["dir_alpha"], dir_eps=task["dir_eps"],
                  temp_plies=task["temp_plies"], rng=np.random.default_rng(task["seed"]),
                  eye_guard=bool(task.get("eye_guard", False)))
    t0 = time.time()
    recs = play_forest(sr, fast, topo, games=task["games"], komi=task["komi"],
                       max_ply=task["max_ply"],
                       komi_range=float(task.get("komi_range", 0.0)),
                       komi_g0=int(task.get("komi_g0", 0)),
                       komi_total=int(task.get("komi_total", 0)),
                       open_plies=int(task.get("open_plies", 0)),
                       open_seed=int(task.get("open_seed", task.get("seed", 0))),
                       open_mode=str(task.get("open_mode", "random")),
                       open_temp=float(task.get("open_temp", 1.0)))
    return recs, time.time() - t0


class SelfPlayPool:
    def __init__(self, workers, cfg):
        self.workers = int(max(1, workers))
        self.cfg = cfg
        self.pool = None

    def __enter__(self):
        if self.workers > 1:
            import concurrent.futures as cf
            import multiprocessing as mp
            try:
                ctx = mp.get_context("spawn")
                self.pool = cf.ProcessPoolExecutor(max_workers=self.workers,
                                                   mp_context=ctx, initializer=_init,
                                                   initargs=(self.cfg,))
                self.pool.submit(int, 1).result(timeout=20)   # 真起得来才算数
            except Exception as e:      # pragma: no cover
                print("[自对弈] 多进程不可用（%s）⇒ 退化为单进程" % e, flush=True)
                self.pool = None
                self.workers = 1
        return self

    def __exit__(self, *a):
        if self.pool is not None:
            self.pool.shutdown(wait=True, cancel_futures=True)

    def run(self, weights_path, board, games, sims, c_puct, dir_alpha, dir_eps,
            temp_plies, komi, max_ply, seed, komi_range=0.0, eye_guard=False,
            open_plies=0, komi_g0=0, komi_total=0, open_seed=None,
            open_mode="random", open_temp=1.0):
        """跑一批对局。komi_g0/komi_total/open_seed 用于把大 batch 拆成多个 block：
        komi 铺开位置和随机开局种子必须按**全局**局号算，不能每块从 0 重来。"""
        ktotal = int(komi_total) if komi_total else int(games)
        oseed0 = int(open_seed) if open_seed is not None else int(seed)
        if self.workers <= 1:
            _init(self.cfg)
            return _worker(dict(weights=weights_path, board=board, games=games,
                                sims=sims, c_puct=c_puct, dir_alpha=dir_alpha,
                                dir_eps=dir_eps, temp_plies=temp_plies, komi=komi,
                                max_ply=max_ply, seed=seed, komi_range=komi_range,
                                eye_guard=eye_guard, komi_g0=komi_g0, komi_total=ktotal,
                                open_plies=open_plies, open_seed=oseed0,
                                open_mode=open_mode, open_temp=open_temp))
        per = [games // self.workers + (1 if i < games % self.workers else 0)
               for i in range(self.workers)]
        futs = []
        g0 = 0
        for i, g in enumerate(per):
            if g <= 0:
                continue
            futs.append(self.pool.submit(_worker, dict(
                weights=weights_path, board=board, games=g, sims=sims, c_puct=c_puct,
                dir_alpha=dir_alpha, dir_eps=dir_eps, temp_plies=temp_plies, komi=komi,
                max_ply=max_ply, seed=seed + 1000 * (i + 1), komi_range=komi_range,
                eye_guard=eye_guard, komi_g0=komi_g0 + g0, komi_total=ktotal,
                open_plies=open_plies, open_seed=oseed0 + 1000 * (i + 1),
                open_mode=open_mode, open_temp=open_temp)))
            g0 += g
        out = []
        dt = 0.0
        for f in futs:
            recs, d = f.result()
            out.extend(recs)
            dt = max(dt, d)
        return out, dt
