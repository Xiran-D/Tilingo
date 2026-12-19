# -*- coding: utf-8 -*-
"""训练主循环：自对弈 → 训练 → 评估 → 存档（AlphaZero 骨架，全 Python 可移植）。

一轮（generation）做四件事
--------------------------
1. **自对弈**：当前网络 + PUCT（`sims` 次模拟/手、根加 Dirichlet 噪声）跑 `games` 局；
   每手记下（盘面, 行棋方, 劫点, 手数, 访问分布 π），终局记（胜负 z, 归属）。
2. **训练**：从最近 `buffer` 轮的对局里均匀抽局面，特征**当场重算**（93 µs/局面，
   比存特征省一个数量级的内存），损失 = CE(π) + MSE(z) + 0.3·MSE(归属)。
3. **评估**：与固定参照（随机 / 贪心 / 随机走子 UCT）成对换色对局，且与上一代做一次配对比较。
4. **存档**：权重 + 元数据 + 逐轮指标（JSON 与纯文本两套，方便无下载通道时读结论）。

所有随机源都有种子；同配置重跑得到同一批数据（评估对手含随机走子，故评估只统计不承诺逐位复现）。
"""

from __future__ import annotations

import json
import math
import os
import time

import numpy as np
import torch

import tg_arena
import tg_baselines
import tg_core
import tg_fast
import tg_feat
import tg_mcts
import tg_net
import _ld_geom as EG
from tg_core import BLACK, PASS, WHITE, Pos


def now() -> str:
    return time.strftime("%H:%M:%S")


def expand_state_dict(src, dst):
    """把较窄的 TGN 权重扩展进较宽模型（旧通道复制，新通道小随机初始化）。

    仅用于容量扩展的 warm start：旧通道/旧 FFN 原样复制；新通道不能置零
    （零通道在残差与 LayerNorm 下梯度为 0，会永远学不起来），统一用
    std=0.02 的小随机数打破对称。
    qkv 的 [q;k;v] 分段、pass_head 的 [mean;max] 分段、val1 的均值/最大值列
    需要显式搬运，不能简单复制左上角。
    """
    out = {}
    for k, tgt in dst.items():
        if k not in src:
            raise KeyError("anchor/expand missing key: %s" % k)
        s = src[k].detach().to(device=tgt.device, dtype=tgt.dtype)
        if tuple(s.shape) == tuple(tgt.shape):
            out[k] = s.clone()
            continue
        if s.ndim == 2 and tgt.ndim == 2 and k.endswith(".qkv.weight"):
            d_old = s.shape[0] // 3
            d_new = tgt.shape[0] // 3
            z = torch.zeros_like(tgt)
            for j in range(3):
                z[j * d_new:j * d_new + d_old, :d_old] = s[j * d_old:(j + 1) * d_old, :d_old]
            out[k] = z
        elif s.ndim == 1 and tgt.ndim == 1 and k.endswith(".qkv.bias"):
            d_old = s.shape[0] // 3
            d_new = tgt.shape[0] // 3
            z = torch.zeros_like(tgt)
            for j in range(3):
                z[j * d_new:j * d_new + d_old] = s[j * d_old:(j + 1) * d_old]
            out[k] = z
        elif s.ndim == 2 and tgt.ndim == 2 and k.endswith(".pass_head.weight"):
            d_old = s.shape[1] // 2
            d_new = tgt.shape[1] // 2
            z = torch.zeros_like(tgt)
            z[:, :d_old] = s[:, :d_old]
            z[:, d_new:d_new + d_old] = s[:, d_old:]
            out[k] = z
        elif s.ndim == 2 and tgt.ndim == 2 and k.endswith(".val1.weight"):
            d_old = s.shape[0]
            d_new = tgt.shape[0]
            z = torch.zeros_like(tgt)
            z[:d_old, :d_old] = s[:, :d_old]
            z[:d_old, d_new:d_new + d_old] = s[:, d_old:]
            out[k] = z
        elif s.ndim == 1 and tgt.ndim == 1 and (k.endswith(".n1.weight") or
                                                 k.endswith(".n2.weight") or
                                                 k.endswith(".norm.weight")):
            z = torch.ones_like(tgt)
            z[:s.shape[0]] = s
            out[k] = z
        elif s.ndim == 2 and tgt.ndim == 2:
            z = torch.zeros_like(tgt)
            r = min(s.shape[0], tgt.shape[0])
            c = min(s.shape[1], tgt.shape[1])
            z[:r, :c] = s[:r, :c]
            # 仅输入嵌入的新通道给非零初值，让它们进入残差流；
            # 其余新输出权重保持 0，先保持原模型函数，再由梯度长出来。
            if k in ("inp.weight", "ginp.weight") or k.endswith(".f1.weight"):
                z[r:] = torch.randn_like(z[r:]) * 0.02
            out[k] = z
        elif s.ndim == 1 and tgt.ndim == 1:
            z = torch.zeros_like(tgt)
            z[:min(s.shape[0], tgt.shape[0])] = s[:min(s.shape[0], tgt.shape[0])]
            out[k] = z
        else:
            raise ValueError("cannot expand %s: %s -> %s" % (k, tuple(s.shape), tuple(tgt.shape)))
    return out


class Trainer:
    def __init__(self, args, topo, device="cpu"):
        self.args = args
        self.topo = topo
        self.fast = tg_fast.FastBoard(topo)
        self.device = device
        self.model = tg_net.TGN(len(tg_feat.FEATS), len(tg_feat.GLOBALS),
                                d=args.dim, local_layers=args.local_layers,
                                global_layers=args.global_layers, heads=args.heads,
                                ffn=int(getattr(args, "ffn", 0))).to(device)
        self.anchor_model = None
        self.anchor_weight = float(getattr(args, "anchor_weight", 0.0))
        anchor_path = getattr(args, "anchor", "")
        if anchor_path and self.anchor_weight > 0.0:
            ack = torch.load(anchor_path, map_location=device, weights_only=False)
            ameta = ack.get("meta", {})
            self.anchor_model = tg_net.TGN(
                len(tg_feat.FEATS), len(tg_feat.GLOBALS),
                d=int(ameta.get("dim", 96)),
                local_layers=int(ameta.get("local_layers", args.local_layers)),
                global_layers=int(ameta.get("global_layers", args.global_layers)),
                heads=int(ameta.get("heads", args.heads)),
                ffn=int(ameta.get("ffn", 0))).to(device)
            self.anchor_model.load_state_dict(ack["model"])
            self.anchor_model.eval()
            for p in self.anchor_model.parameters():
                p.requires_grad_(False)
            print("[anchor] %s gen=%s dim=%d weight=%.3f" % (
                anchor_path, str(ameta.get("gen", "?")), int(ameta.get("dim", 96)),
                self.anchor_weight), flush=True)
        self.opt = torch.optim.AdamW(self.model.parameters(), lr=args.lr,
                                     weight_decay=args.wd, betas=(0.9, 0.999))
        self.rng = np.random.default_rng(args.seed)
        self.prior_eps = float(getattr(args, "prior_eps", 0.0))
        self.neval = tg_mcts.NetEval(self.model, topo, device, prior_eps=self.prior_eps,
                                     prior_temp=getattr(args, "prior_temp", 6.0))
        self.searcher = tg_mcts.Searcher(self.fast, self.neval, sims=args.sims,
                                         c_puct=args.c_puct, dir_alpha=args.dir_alpha,
                                         dir_eps=args.dir_eps, temp_plies=args.temp_plies,
                                         rng=np.random.default_rng(args.seed + 1))
        self.buffer = []          # list of list[GameRec]
        self.hist = []            # 逐轮指标
        self.gen = 0

    # ---------------- 数据 ----------------
    def sample_positions(self, n_target):
        """从缓冲里均匀抽 (rec, ply) 下标。"""
        games = [r for gen in self.buffer for r in gen if len(r.states) > 0]
        if not games:
            return []
        total = sum(len(r.states) for r in games)
        pick = self.rng.integers(0, total, size=min(n_target, total))
        # 前缀和定位
        bounds = np.cumsum([len(r.states) for r in games])
        out = []
        for g_i in pick:
            gi = int(np.searchsorted(bounds, g_i, side="right"))
            gi = min(gi, len(games) - 1)
            off = int(g_i) - (int(bounds[gi - 1]) if gi > 0 else 0)
            off = max(0, min(off, len(games[gi].states) - 1))
            out.append((games[gi], off))
        return out

    def featurize(self, packs):
        """[(rec, ply)] → (X, G, PI, Z, OWN, MASK) numpy。"""
        n = self.topo.n
        Xs, Gs, PIs, Zs, OWNs, MS, EYs = [], [], [], [], [], [], []
        for rec, k in packs:
            # ★ 用该局实际贴目（komi 随机化后每局不同）；特征里有 komi 通道，这里错一档
            #   就等于给网络喂了张冠李戴的局面。
            p = Pos(self.topo, komi=float(getattr(rec, "komi", self.args.komi)), superko=False)
            p.b = rec.states[k].copy()
            p.side = int(rec.sides[k])
            p.ko = int(rec.kos[k])
            p.ply = int(rec.plies[k])
            ex = self.fast.analyze(p)
            X, G = self.fast.features(p, ex)
            pi = np.zeros(n + 1, dtype=np.float32)
            idx, pr = rec.pis[k]
            pi[idx] = pr
            s = pi.sum()
            pi = pi / s if s > 0 else pi
            # 「不要填自己的单点眼」：目标里直接抹掉坏手；坏手概率另加辅助损失。
            eye = np.zeros(n + 1, dtype=np.float32)
            if getattr(self.args, "w_eye", 0.0) > 0 or getattr(self.args, "eye_target", False):
                bad = EG.bad_eye_moves(p.b.tolist(), self.topo.adj, p.side,
                                       set(int(v) for v in ex["legal"]), ex["caps"])
                if bad:
                    eye[list(bad)] = 1.0
                    if getattr(self.args, "eye_target", False):
                        pi[list(bad)] = 0.0
                        s2 = pi.sum()
                        if s2 > 0:
                            pi /= s2
                        else:
                            pi[n] = 1.0
            sign = 1.0 if p.side == BLACK else -1.0
            # 价值目标：默认仍是胜负 ±1；`--val-target margin` 改成终局目差的
            # tanh 压缩（当前行棋方视角），给价值头连续的强弱信号，避免只剩 ±1。
            z = float(rec.z_black) * sign
            if getattr(self.args, "val_target", "win") == "margin":
                scale = max(1e-6, float(getattr(self.args, "val_margin_scale", 20.0)))
                z = math.tanh(float(getattr(rec, "margin_black", 0.0)) * sign / scale)
            Xs.append(X)
            Gs.append(G)
            PIs.append(pi)
            Zs.append(z)
            OWNs.append(rec.own.astype(np.float32) * sign)
            EYs.append(eye)
            m = np.zeros(n + 1, dtype=bool)
            m[ex["legal"]] = True
            m[n] = True
            MS.append(m)
        return (np.stack(Xs), np.stack(Gs), np.stack(PIs),
                np.asarray(Zs, dtype=np.float32), np.stack(OWNs), np.stack(MS),
                np.stack(EYs))

    def train_epochs(self, packs):
        n = len(packs)
        if n == 0:
            return {}
        bs = self.args.batch
        tot = {"loss": 0.0, "pol": 0.0, "val": 0.0, "own": 0.0, "eye": 0.0,
               "anchor": 0.0, "n": 0}
        order = self.rng.permutation(n)
        self.model.train()
        for ep in range(self.args.epochs):
            for i in range(0, n, bs):
                sel = [packs[j] for j in order[i:i + bs]]
                X, G, PI, Z, OWN, MS, EYE = self.featurize(sel)
                x = torch.from_numpy(X).to(self.device)
                g = torch.from_numpy(G).to(self.device)
                pi = torch.from_numpy(PI).to(self.device)
                z = torch.from_numpy(Z).to(self.device)
                own = torch.from_numpy(OWN).to(self.device)
                m = torch.from_numpy(MS).to(self.device)
                eye = torch.from_numpy(EYE).to(self.device)
                logits, v, o = self.model(x, g, self.neval.adj_pad, self.neval.nb_mask,
                                          self.neval.dist_bin)
                l_pol = tg_net.policy_ce(logits, pi, m).mean()
                l_val = torch.mean((v - z) ** 2)
                l_own = torch.mean((o - own) ** 2)
                w_eye = float(getattr(self.args, "w_eye", 0.0))
                if w_eye > 0:
                    pr = torch.softmax(logits, dim=1)
                    has = (eye.sum(dim=1) > 0).float()
                    l_eye = ((pr * eye).sum(dim=1) * has).sum() / has.sum().clamp(min=1.0)
                else:
                    l_eye = torch.zeros((), device=self.device)
                l_anchor = torch.zeros((), device=self.device)
                if self.anchor_model is not None and self.anchor_weight > 0.0:
                    with torch.no_grad():
                        t_logits, t_v, t_o = self.anchor_model(
                            x, g, self.neval.adj_pad, self.neval.nb_mask,
                            self.neval.dist_bin)
                        t_prob = torch.softmax(t_logits.masked_fill(~m, -1e9), dim=-1)
                    s_logp = torch.log_softmax(logits.masked_fill(~m, -1e9), dim=-1)
                    l_anchor_p = -(t_prob * s_logp).sum(-1).mean()
                    l_anchor_v = torch.mean((v - t_v) ** 2)
                    l_anchor = l_anchor_p + l_anchor_v
                loss = (l_pol + self.args.w_val * l_val + self.args.w_own * l_own +
                        w_eye * l_eye + self.anchor_weight * l_anchor)
                self.opt.zero_grad(set_to_none=True)
                loss.backward()
                torch.nn.utils.clip_grad_norm_(self.model.parameters(), 5.0)
                self.opt.step()
                tot["loss"] += float(loss.detach()) * len(sel)
                tot["pol"] += float(l_pol.detach()) * len(sel)
                tot["val"] += float(l_val.detach()) * len(sel)
                tot["own"] += float(l_own.detach()) * len(sel)
                tot["eye"] += float(l_eye.detach()) * len(sel)
                tot["anchor"] += float(l_anchor.detach()) * len(sel)
                tot["n"] += len(sel)
        self.model.eval()
        k = max(tot["n"], 1)
        return {"loss": tot["loss"] / k, "pol": tot["pol"] / k,
                "val": tot["val"] / k, "own": tot["own"] / k,
                "eye": tot["eye"] / k, "anchor": tot["anchor"] / k,
                "steps": tot["n"]}

    def _unused(self):
        pass

    # ---------------- 评估 ----------------
    def make_bot(self, sims=None, temp=0.0, seed=0):
        return tg_arena.NNBot(self.searcher, self.fast, self.topo,
                              sims=sims or self.args.sims, temperature=temp, seed=seed)

    def baseline_bots(self, seed=0):
        return {"random": tg_baselines.RandomBot(seed=seed),
                "greedy": tg_baselines.GreedyBot(seed=seed),
                "rollmcts": tg_baselines.RolloutMCTS(playouts=self.args.roll_playouts, seed=seed)}

    def eval_strength(self, n_pairs, sims=None, verbose=False):
        bot = self.make_bot(sims=sims, temp=0.0, seed=self.gen)
        out = {}
        eps = self.neval.prior_eps
        self.neval.prior_eps = 0.0      # 评估一律「纯网络」，把冷启动先验摘掉
        try:
            for name, opp in self.baseline_bots(seed=self.gen).items():
                r = tg_arena.match(bot, opp, self.topo, n_pairs=n_pairs, komi=self.args.komi,
                                   verbose=verbose)
                out[name] = r
        finally:
            self.neval.prior_eps = eps
        return out

    # ---------------- 存档 ----------------
    def set_prior_eps(self, eps):
        """冷启动先验的混合权重（子进程按存档里的 `prior_eps` 读同一值）。"""
        self.prior_eps = float(eps)
        self.neval.prior_eps = float(eps)

    def save(self, path, extra=None):
        meta = {"gen": self.gen, "dim": self.args.dim, "ffn": self.model.ffn,
                "local_layers": self.args.local_layers,
                "global_layers": self.args.global_layers, "heads": self.args.heads,
                "board": self.topo.tag, "n": self.topo.n, "feats": tg_feat.FEATS,
                "globals": tg_feat.GLOBALS, "hist": self.hist,
                "prior_eps": self.prior_eps,
                "prior_temp": float(getattr(self.args, "prior_temp", 6.0))}
        if extra:
            meta.update(extra)
        torch.save({"model": self.model.state_dict(), "opt": self.opt.state_dict(),
                    "meta": meta, "args": vars(self.args)}, path)
        with open(path.replace(".pt", "_meta.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=1)

    def load(self, path):
        ck = torch.load(path, map_location=self.device, weights_only=False)
        expanded = False
        try:
            self.model.load_state_dict(ck["model"])
        except RuntimeError:
            # 容量扩展：允许从较窄 checkpoint warm start（零填充新通道）
            self.model.load_state_dict(expand_state_dict(ck["model"], self.model.state_dict()))
            expanded = True
            print("[expand] %s -> dim=%d ffn=%d" % (
                path, self.model.d, self.model.ffn), flush=True)
        # 续训必须带上优化器动量：从收敛点（gen35 起）重置 Adam 会让前几百步
        # 近似 sign-SGD，足以把已经锐化的策略推歪。旧存档没有 "opt"，保持兼容。
        if ck.get("opt") and not expanded:
            try:
                self.opt.load_state_dict(ck["opt"])
                # 命令行 lr/wd 覆盖存档中的 optimizer 超参（续训小步时常用）
                for pg in self.opt.param_groups:
                    pg["lr"] = float(self.args.lr)
                    pg["weight_decay"] = float(getattr(self.args, "wd", 0.0))
            except (ValueError, KeyError):
                pass
        self.gen = int(ck.get("meta", {}).get("gen", 0))
        self.hist = ck.get("meta", {}).get("hist", [])
        return ck
