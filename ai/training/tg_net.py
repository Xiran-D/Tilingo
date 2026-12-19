# -*- coding: utf-8 -*-
"""TGN —— Tile Graph Net（本项目新架构，2026-11-30 立项）

为什么长这样（每一条都能指到本项目的实测或结构事实）
--------------------------------------------------
1. **棋盘不是网格，是瓷砖对偶图**：度谱 2~6（penrose 中档 2:20 3:10 4:140），没有卷积核可平移。
   ⇒ 主干是**图上的注意力**，权重只认「邻接」与「跳数」，与盘型/朝向/格数无关。
2. **算子优先**：气/块/提/打吃/调和场这些量能精确算（`tg_fast.analyze`，93 µs），
   而本项目实测「让网络学场」打不过 8 次迭代的求解器（FlowNet 报告）。
   ⇒ 它们作为**输入通道**进来，网络不再重复造它们，只做决策。
3. **无位置天赋**：不放任何「第几号砖/第几行」的可学习嵌入——那是与盘型绑定的记忆，
   会直接掐死迁移。全部位置信息走**结构量**（跳数偏置、环域占比、到边距离、径向）。
4. **两级感受野**：局部邻域边注意力（管气/连接/切断）+ 一层**跳数偏置的全图注意力**
   （管全盘影响力与方向，170 格全 attention 成本可忽略）。跳数分箱 ≤12，箱偏置可学习。
5. **三个头**：policy（逐点 + pass）、value（胜率）、ownership（终局归属，稠密监督）。
   归属头是白送的正则：一局给 170 个标签，比一个胜负标量密 170 倍。

参数量目标 ~0.4~0.6M：自对弈里 NN 不是瓶颈（实测一次整代 256 局 × 180 手 × 64 模拟，
GPU 前向总耗时只有几十秒），瓶颈在 MCTS 的 Python 侧。
"""

from __future__ import annotations

import math

import torch
import torch.nn as nn
import torch.nn.functional as F


class LocalBlock(nn.Module):
    """邻域边注意力：每个点只在自己的邻居（度 ≤6）上做 softmax 注意力。"""

    def __init__(self, d: int, heads: int, ffn: int, drop: float = 0.0):
        super().__init__()
        assert d % heads == 0
        self.h = heads
        self.hd = d // heads
        self.n1 = nn.LayerNorm(d)
        self.qkv = nn.Linear(d, 3 * d)
        self.o = nn.Linear(d, d)
        self.n2 = nn.LayerNorm(d)
        self.f1 = nn.Linear(d, ffn)
        self.f2 = nn.Linear(ffn, d)
        self.drop = nn.Dropout(drop)
        self.scale = 1.0 / math.sqrt(self.hd)

    def forward(self, x, adj_pad, nb_mask):
        B, n, d = x.shape
        H, hd = self.h, self.hd
        D = adj_pad.shape[1]
        y = self.n1(x)
        qkv = self.qkv(y).view(B, n, 3, H, hd)
        q, k, v = qkv[:, :, 0], qkv[:, :, 1], qkv[:, :, 2]          # (B,n,H,hd)
        k_nb = k[:, adj_pad]                                         # (B,n,D,H,hd)
        v_nb = v[:, adj_pad]
        sc = (q[:, :, None] * k_nb).sum(-1) * self.scale             # (B,n,D,H)
        sc = sc.permute(0, 3, 1, 2)                                  # (B,H,n,D)
        sc = sc.masked_fill(~nb_mask[None, None], -1e9)
        at = torch.softmax(sc, dim=-1)
        out = (at[..., None] * v_nb.permute(0, 3, 1, 2, 4)).sum(3)    # (B,H,n,hd)
        out = out.permute(0, 2, 1, 3).reshape(B, n, d)
        x = x + self.drop(self.o(out))
        y = self.n2(x)
        x = x + self.drop(self.f2(F.gelu(self.f1(y))))
        return x


class GlobalBlock(nn.Module):
    """跳数偏置的全图注意力（Graphormer 式偏置，但偏置按**瓷砖图跳数**而非网格距离）。"""

    def __init__(self, d: int, heads: int, n_bins: int, ffn: int = 0, drop: float = 0.0):
        super().__init__()
        assert d % heads == 0
        if ffn <= 0:
            ffn = 2 * d
        self.h = heads
        self.hd = d // heads
        self.n1 = nn.LayerNorm(d)
        self.qkv = nn.Linear(d, 3 * d)
        self.o = nn.Linear(d, d)
        self.hop_bias = nn.Parameter(torch.zeros(heads, n_bins))
        self.n2 = nn.LayerNorm(d)
        self.f1 = nn.Linear(d, ffn)
        self.f2 = nn.Linear(ffn, d)
        self.drop = nn.Dropout(drop)
        self.scale = 1.0 / math.sqrt(self.hd)

    def forward(self, x, dist_bin):
        B, n, d = x.shape
        H, hd = self.h, self.hd
        y = self.n1(x)
        qkv = self.qkv(y).view(B, n, 3, H, hd)
        q, k, v = qkv[:, :, 0], qkv[:, :, 1], qkv[:, :, 2]
        sc = torch.einsum("bihd,bjhd->bhij", q, k) * self.scale       # (B,H,n,n)
        sc = sc + self.hop_bias[:, dist_bin][None]                    # (B,H,n,n)
        at = torch.softmax(sc, dim=-1)
        out = torch.einsum("bhij,bjhd->bihd", at, v).reshape(B, n, d)
        x = x + self.drop(self.o(out))
        y = self.n2(x)
        x = x + self.drop(self.f2(F.gelu(self.f1(y))))
        return x


class TGN(nn.Module):
    def __init__(self, f_in: int, g_in: int, d: int = 96, local_layers: int = 5,
                 global_layers: int = 1, heads: int = 4, ffn: int = 0,
                 n_hop_bins: int = 13, drop: float = 0.0):
        super().__init__()
        if ffn <= 0:
            ffn = 2 * d
        self.ffn = int(ffn)
        self.f_in = f_in
        self.d = d
        self.inp = nn.Linear(f_in, d)
        self.ginp = nn.Linear(g_in, d)
        self.locals = nn.ModuleList([LocalBlock(d, heads, ffn, drop) for _ in range(local_layers)])
        self.globals = nn.ModuleList([GlobalBlock(d, max(2, heads // 2), n_hop_bins,
                                                  ffn=ffn, drop=drop)
                                      for _ in range(global_layers)])
        self.norm = nn.LayerNorm(d)
        self.pol = nn.Linear(d, 1)
        self.pass_head = nn.Linear(2 * d, 1)
        self.val1 = nn.Linear(2 * d, d)
        self.val2 = nn.Linear(d, 1)
        self.own = nn.Linear(d, 1)
        self.act = nn.GELU()

    def forward(self, x, g, adj_pad, nb_mask, dist_bin):
        """x: (B,n,F) float32; g: (B,Gl); adj_pad: (n,D) int64; nb_mask: (n,D) bool;
        dist_bin: (n,n) int64。返回 logits (B,n+1)、value (B,)、own (B,n)。"""
        h = self.inp(x) + self.ginp(g)[:, None, :]
        for blk in self.locals:
            h = blk(h, adj_pad, nb_mask)
        for blk in self.globals:
            h = blk(h, dist_bin)
        h = self.norm(h)
        pool = torch.cat([h.mean(1), h.max(1).values], dim=-1)        # (B,2d)
        logits = self.pol(h).squeeze(-1)                              # (B,n)
        pass_logit = self.pass_head(pool)                             # (B,1)
        logits = torch.cat([logits, pass_logit], dim=-1)              # (B,n+1)
        v = torch.tanh(self.val2(self.act(self.val1(pool)))).squeeze(-1)
        own = torch.tanh(self.own(h)).squeeze(-1)
        return logits, v, own


def policy_ce(logits, target_pi, legal_mask):
    """legal_mask: (B,n+1) bool；target_pi: (B,n+1) 概率。返回逐样本 CE。"""
    z = logits.masked_fill(~legal_mask, -1e9)
    logp = torch.log_softmax(z, dim=-1)
    return -(target_pi * logp).sum(-1)


def count_params(m: nn.Module) -> int:
    return sum(p.numel() for p in m.parameters())
