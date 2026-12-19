# -*- coding: utf-8 -*-
"""瓷砖围棋 · TGN 训练/评估/迁移 命令行入口。

用法
----
  python run_tilego.py train   --board penrose_m --games 256 --sims 64 --gens 100
  python run_tilego.py eval    --board penrose_m --ckpt out/model.pt --pairs 8 --sims 128
  python run_tilego.py transfer --ckpt out/model.pt --boards penrose_s,penrose_l,cube_m,...
  python run_tilego.py smoke                      # 端到端小跑（本机 CPU 用）
"""

from __future__ import annotations

import argparse
import json
import os
import pickle
import sys
import time

import numpy as np
import torch

import tg_arena
import tg_baselines
import tg_core
import tg_feat
import tg_mcts
import tg_net
import tg_selfplay
from tg_train import Trainer, now


def build_args(a):
    return a


def pick_device(a):
    if a.device == "auto":
        return "cuda" if torch.cuda.is_available() else "cpu"
    return a.device


def selfplay_stats(recs):
    lens = [len(r.states) for r in recs]
    zs = [r.z_black for r in recs]
    bw = sum(1 for z in zs if z > 0)
    ww = sum(1 for z in zs if z < 0)
    dr = len(zs) - bw - ww
    return {"games": len(recs), "ply_mean": float(np.mean(lens)) if lens else 0.0,
            "ply_max": int(np.max(lens)) if lens else 0, "black_win": bw,
            "white_win": ww, "draw": dr}


def top1_agree(trainer, packs, n=512):
    """先验 argmax 与访问分布 argmax 的一致率（工程侧 `val_top1` 的同口径替代）。"""
    if not packs:
        return 0.0
    sel = packs[:n]
    X, G, PI, Z, OWN, MS, EYE = trainer.featurize(sel)
    trainer.model.eval()
    with torch.no_grad():
        x = torch.from_numpy(X).to(trainer.device)
        g = torch.from_numpy(G).to(trainer.device)
        m = torch.from_numpy(MS).to(trainer.device)
        logits, v, o = trainer.model(x, g, trainer.neval.adj_pad, trainer.neval.nb_mask,
                                     trainer.neval.dist_bin)
        pred = torch.argmax(logits.masked_fill(~m, -1e9), dim=-1).cpu().numpy()
    tgt = np.argmax(PI, axis=1)
    return float((pred == tgt).mean())


def _tgn_won(rec):
    """外部对局里 TGN 是否获胜；`sides[0]` 是 TGN 本局执的颜色。"""
    if not rec.sides:
        return False
    my = int(rec.sides[0])
    return bool(rec.z_black > 0) if my == tg_core.BLACK else bool(rec.z_black < 0)


def _atomic_pickle(path, obj):
    """先写 .tmp 再替换，避免超时/中断留下半个 pickle。"""
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        pickle.dump(obj, f, protocol=4)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _save_partial(outdir, gen, recs, done, games, t0):
    """每块自对弈后落盘；即使后面被 kill，也能从 _sp_partial.pkl 取回已完成的对局。"""
    st = selfplay_stats(recs)
    obj = {"gen": gen, "done": done, "games": games, "recs": recs,
           "stats": st, "sec": round(time.time() - t0, 1)}
    _atomic_pickle(os.path.join(outdir, "_sp_partial.pkl"), obj)
    print("[自对弈] 已落盘 %d/%d 局（黑 %d / 白 %d / 和 %d，均 %.0f 手）" % (
        done, games, st["black_win"], st["white_win"], st["draw"],
        st["ply_mean"]), flush=True)


def _load_replay(path, topo_tag=""):
    """读取跨作业 replay。兼容 `_sp_partial.pkl`（单块 dict）和 replay 文件。"""
    if not path or not os.path.exists(path):
        return []
    with open(path, "rb") as f:
        obj = pickle.load(f)
    if isinstance(obj, dict) and "recs" in obj:
        recs = obj["recs"]
        return [recs] if recs else []
    if isinstance(obj, dict) and "gens" in obj:
        return [g["recs"] for g in obj["gens"] if g.get("recs")]
    if isinstance(obj, list):
        if obj and isinstance(obj[0], list):
            return obj
        return [obj] if obj else []
    raise ValueError("无法识别的 replay 格式：%s" % path)


def _save_replay(path, buffer, topo_tag=""):
    """把当前 replay buffer 原子写回本机文件；buffer 是 list[list[GameRec]]。"""
    if not path:
        return
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    obj = {"version": 1, "board": topo_tag, "updated": time.time(),
           "gens": [{"gen": i, "recs": recs} for i, recs in enumerate(buffer)]}
    _atomic_pickle(path, obj)


def cmd_train(a):
    boards = tg_core.load_boards()
    topo = boards[a.board]
    device = pick_device(a)
    outdir = a.out or os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
    os.makedirs(outdir, exist_ok=True)
    tr = Trainer(a, topo, device)
    print("[信息] 盘=%s n=%d 边=%d | 设备=%s | 参数=%.2fM | numba=%s" % (
        topo.tag, topo.n, topo.edges, device,
        tg_net.count_params(tr.model) / 1e6, __import__("tg_fast").HAS_NUMBA), flush=True)
    if a.resume and os.path.exists(a.resume):
        tr.load(a.resume)
        print("[信息] 续训：%s（gen=%d）" % (a.resume, tr.gen), flush=True)
    # 外部陪练对局（`_opp_collect.py` 产出）：只作为额外局面进 buffer，
    # 不改变自对弈本身。`--external-wins-only` 仅用于 A/B/C 对照里的偏差臂。
    if getattr(a, "external", ""):
        if not os.path.exists(a.external):
            raise FileNotFoundError(a.external)
        with open(a.external, "rb") as f:
            ext = pickle.load(f)
        if a.external_wins_only:
            ext = [r for r in ext if _tgn_won(r)]
        if getattr(a, "external_limit", 0) and len(ext) > a.external_limit:
            idx = np.random.default_rng(getattr(a, "external_seed", 7)).choice(
                len(ext), size=a.external_limit, replace=False)
            ext = [ext[int(i)] for i in sorted(idx)]
        n_pos = sum(len(r.states) for r in ext)
        tr.buffer.append(ext)
        print("[信息] 外部对局：%d 局 / %d 局面%s" % (
            len(ext), n_pos, "（仅胜局）" if a.external_wins_only else "（全部）"), flush=True)
    replay_gens = _load_replay(a.replay, topo.tag)
    if replay_gens:
        tr.buffer.extend(replay_gens)
        n_rep = sum(len(g) for g in replay_gens)
        n_pos = sum(len(r.states) for g in replay_gens for r in g)
        print("[replay] 载入 %d 代 / %d 局 / %d 局面：%s" % (
            len(replay_gens), n_rep, n_pos, a.replay), flush=True)
    t_start = time.time()
    sp_cfg = {"dim": a.dim, "ffn": int(getattr(a, "ffn", 0)), "local_layers": a.local_layers,
              "global_layers": a.global_layers, "heads": a.heads,
              "worker_device": a.worker_device}
    with tg_selfplay.SelfPlayPool(a.workers, sp_cfg) as pool:
      for gen in range(tr.gen, tr.gen + a.gens):
        t0 = time.time()
        # 冷启动先验：ε 随代数线性衰减到 0（见 tg_prior.py 的说明）
        eps = a.prior_eps * max(0.0, 1.0 - gen / max(1, a.prior_decay))
        tr.set_prior_eps(eps)
        tr.save(os.path.join(outdir, "_sp_w.pt"))       # 子进程按这个文件读权重
        base_seed = a.seed + gen * 7919
        recs = []
        done = 0
        est_chunk = 0.0
        t_sp0 = time.time()
        sp_deadline = (t_sp0 + a.deadline_sec) if a.deadline_sec > 0 else 0.0
        if (a.chunk_games and a.chunk_games > 0) or a.deadline_sec > 0:
            chunk = max(1, int(a.chunk_games)) if a.chunk_games > 0 else 8
            while done < a.games:
                n = min(chunk, a.games - done)
                # 留出最后一块的余量；宁可少下一块，也不要撞到进程超时。
                if sp_deadline > 0 and est_chunk > 0:
                    remain = sp_deadline - time.time()
                    if remain < est_chunk * 1.05:
                        print("[自对弈] 到达截止：已完成 %d/%d 局，停止取新块" % (
                            done, a.games), flush=True)
                        break
                c, d = pool.run(os.path.join(outdir, "_sp_w.pt"), a.board, n,
                                a.sims, a.c_puct, a.dir_alpha, a.dir_eps, a.temp_plies,
                                a.komi, a.max_ply, base_seed + done * 104729,
                                komi_range=a.komi_range, eye_guard=a.eye_guard,
                                open_plies=a.open_plies, komi_g0=done,
                                komi_total=a.games,
                                open_seed=base_seed + done * 104729,
                                open_mode=a.open_mode, open_temp=a.open_temp)
                recs.extend(c)
                done += len(c)
                est_chunk = max(est_chunk, float(d))
                _save_partial(outdir, gen, recs, done, a.games, t_sp0)
        else:
            recs, _ = pool.run(os.path.join(outdir, "_sp_w.pt"), a.board, a.games,
                               a.sims, a.c_puct, a.dir_alpha, a.dir_eps, a.temp_plies,
                               a.komi, a.max_ply, base_seed,
                               komi_range=a.komi_range, eye_guard=a.eye_guard,
                               open_plies=a.open_plies,
                               open_mode=a.open_mode, open_temp=a.open_temp)
            done = len(recs)
            _save_partial(outdir, gen, recs, done, a.games, t_sp0)
        if not recs:
            raise RuntimeError("没有完成任何自对弈对局，无法训练")
        if done < a.games:
            print("[警告] 自对弈提前截止：只用 %d/%d 局训练本代" % (done, a.games),
                  flush=True)
        t_sp = time.time() - t_sp0
        st = selfplay_stats(recs)
        tr.buffer.append(recs)
        keep = a.replay_max_gens or a.buffer
        cap = max(a.buffer, keep if a.replay else a.buffer)
        while len(tr.buffer) > cap:
            tr.buffer.pop(0)
        if a.replay:
            out_replay = a.replay_out or a.replay
            _save_replay(out_replay, tr.buffer[-keep:], topo.tag)
            print("[replay] 写回 %d 代 / %d 局：%s" % (
                len(tr.buffer[-keep:]), sum(len(g) for g in tr.buffer[-keep:]), out_replay),
                flush=True)
        packs = tr.sample_positions(a.positions)
        t0 = time.time()
        loss = tr.train_epochs(packs)
        t_tr = time.time() - t0
        agree = top1_agree(tr, packs, n=min(384, len(packs)))
        ev = {}
        if a.eval_every and (gen % a.eval_every == 0 or gen == tr.gen + a.gens - 1):
            t0 = time.time()
            ev = tr.eval_strength(n_pairs=a.eval_pairs)
            ev["_sec"] = round(time.time() - t0, 1)
        row = {"gen": gen, "sp_sec": round(t_sp, 1), "tr_sec": round(t_tr, 1),
               "prior_eps": round(eps, 3),
               "positions": len(packs), "top1": round(agree, 4), **st}
        for k, v in loss.items():
            row["L_" + k] = round(v, 4) if isinstance(v, float) else v
        for k, v in ev.items():
            if isinstance(v, dict):
                row["ev_" + k] = "%d:%d" % (v["a_win"], v["b_win"])
                row["ev_%s_margin" % k] = round(v["margin"], 1)
            else:
                row["ev" + k] = v
        tr.hist.append(row)
        tr.gen = gen + 1
        print("[%s] gen %d | 自对弈 %.0fs（%d 局，均 %.0f 手，黑胜 %d/白胜 %d）| "
              "训练 %.0fs | top1 %.3f | L %.3f/%.3f/%.3f | 累计 %.1f min" % (
                  now(), gen, t_sp, st["games"], st["ply_mean"], st["black_win"],
                  st["white_win"], t_tr, agree, loss.get("pol", 0), loss.get("val", 0),
                  loss.get("own", 0), (time.time() - t_start) / 60), flush=True)
        if ev:
            print("        评估：" + " | ".join(
                "%s %d:%d (目差 %+.0f)" % (k, v["a_win"], v["b_win"], v["margin"])
                for k, v in ev.items() if isinstance(v, dict)), flush=True)
        ck = os.path.join(outdir, "model.pt")
        tr.save(ck)
        with open(os.path.join(outdir, "metrics.json"), "w", encoding="utf-8") as f:
            json.dump(tr.hist, f, ensure_ascii=False, indent=1)
        with open(os.path.join(outdir, "metrics.txt"), "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        if a.gens > 1 and tr.gen % max(1, a.keep_every) == 0:
            tr.save(os.path.join(outdir, "model_gen%04d.pt" % tr.gen))
    print("[完成] 权重 %s" % os.path.join(outdir, "model.pt"), flush=True)


def _args_for_ckpt(a, path):
    """评估时按 checkpoint 的 meta 自动补齐 dim/ffn/层数（兼容 D128）。"""
    if not path or not os.path.exists(path):
        return a
    try:
        ck = torch.load(path, map_location="cpu", weights_only=False)
        meta = ck.get("meta", {})
    except Exception:
        return a
    if not meta:
        return a
    out = argparse.Namespace(**vars(a))
    out.ckpt = path
    out.dim = int(meta.get("dim", out.dim))
    out.ffn = int(meta.get("ffn", getattr(out, "ffn", 0)))
    out.local_layers = int(meta.get("local_layers", out.local_layers))
    out.global_layers = int(meta.get("global_layers", out.global_layers))
    out.heads = int(meta.get("heads", out.heads))
    return out


def load_trainer(a, board_tag, device, topo, ckpt_path=None):
    path = ckpt_path or a.ckpt
    tr = Trainer(_args_for_ckpt(a, path), topo, device)
    tr.load(path)
    return tr


def cmd_eval(a):
    boards = tg_core.load_boards()
    topo = boards[a.board]
    device = pick_device(a)
    tr = load_trainer(a, a.board, device, topo)
    tr.neval.prior_eps = 0.0          # 评估一律纯网络
    print("[评估] 盘=%s n=%d | ckpt=%s | sims=%d | 成对局数=%d" % (
        topo.tag, topo.n, a.ckpt, a.sims, a.pairs), flush=True)
    bot = tr.make_bot(sims=a.sims, temp=0.0, seed=a.seed)
    res = {}
    opps = tr.baseline_bots(seed=a.seed)
    if a.opponents:
        keep = [s.strip() for s in a.opponents.split(",") if s.strip()]
        opps = {k: v for k, v in opps.items() if k in keep}
    for name, opp in opps.items():
        t0 = time.time()
        r = tg_arena.match(bot, opp, topo, n_pairs=a.pairs, komi=a.komi, verbose=a.verbose)
        r["sec"] = round(time.time() - t0, 1)
        res[name] = r
        print("  TGN vs %-9s → %d:%d（目差 %+.1f，均 %.0f 手，%.0fs，Elo %+.0f）" % (
            name, r["a_win"], r["b_win"], r["margin"], r["plies"], r["sec"], r["elo"]),
            flush=True)
    if a.ckpt_b:
        tr_b = load_trainer(a, a.board, device, topo, ckpt_path=a.ckpt_b)
        tr_b.neval.prior_eps = 0.0
        bot_b = tr_b.make_bot(sims=a.sims, temp=0.0, seed=a.seed + 1)
        t0 = time.time()
        r = tg_arena.match(bot, bot_b, topo, n_pairs=a.pairs, komi=a.komi, verbose=a.verbose)
        r["sec"] = round(time.time() - t0, 1)
        res["vs_" + os.path.basename(os.path.dirname(a.ckpt_b))] = r
        print("  TGN vs %-9s → %d:%d（目差 %+.1f，Elo %+.0f）" % (
            os.path.basename(os.path.dirname(a.ckpt_b)), r["a_win"], r["b_win"],
            r["margin"], r["elo"]), flush=True)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=1)
        print("[写入] %s" % a.out)


def cmd_transfer(a):
    boards = tg_core.load_boards()
    tags = [t.strip() for t in a.boards.split(",") if t.strip()]
    device = pick_device(a)
    res = {}
    for tag in tags:
        topo = boards[tag]
        tr = load_trainer(a, tag, device, topo)
        bot = tr.make_bot(sims=a.sims, temp=0.0, seed=a.seed)
        row = {}
        for name, opp in tr.baseline_bots(seed=a.seed).items():
            r = tg_arena.match(bot, opp, topo, n_pairs=a.pairs, komi=a.komi)
            row[name] = r
            print("  [%s] %d格 TGN vs %-9s → %d:%d（目差 %+.1f）" % (
                tag, topo.n, name, r["a_win"], r["b_win"], r["margin"]), flush=True)
        res[tag] = row
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=1)
        print("[写入] %s" % a.out)


def base_parser():
    p = argparse.ArgumentParser()
    p.add_argument("--board", default="penrose_m")
    p.add_argument("--dim", type=int, default=96)
    p.add_argument("--ffn", type=int, default=0,
                   help="局部 FFN 宽度；0 = 2*dim（96→192，128→256）")
    p.add_argument("--local-layers", type=int, default=5)
    p.add_argument("--global-layers", type=int, default=1)
    p.add_argument("--heads", type=int, default=4)
    p.add_argument("--lr", type=float, default=2e-3)
    p.add_argument("--wd", type=float, default=1e-4)
    p.add_argument("--batch", type=int, default=128)
    p.add_argument("--epochs", type=int, default=2)
    p.add_argument("--sims", type=int, default=64)
    p.add_argument("--c-puct", type=float, default=1.6)
    p.add_argument("--dir-alpha", type=float, default=0.3)
    p.add_argument("--dir-eps", type=float, default=0.25)
    p.add_argument("--temp-plies", type=int, default=20)
    p.add_argument("--komi", type=float, default=0.0)
    # 贴目随机化半径：自对弈每代把对局铺在 [komi-r, komi+r] 上（0 表示关掉）。
    # 贴目为零 + 深搜 ⇒ 黑胜约 97%，价值头退化（见《试点结果_20261202》）。
    p.add_argument("--komi-range", type=float, default=0.0)
    # 自对弈随机开局手数：从空盘先随机铺 N 手，打破强策略下大量对局收敛到同一终局。
    p.add_argument("--open-plies", type=int, default=0)
    p.add_argument("--open-mode", choices=["random", "policy"], default="random",
                   help="随机开局方式：random=均匀合法手；policy=按网络先验采样")
    p.add_argument("--open-temp", type=float, default=1.0,
                   help="policy 开局的采样温度（1=先验，越大越平）")
    p.add_argument("--max-ply", type=int, default=0)
    p.add_argument("--w-val", type=float, default=1.0)
    # 价值头目标：win = 终局胜负 ±1；margin = tanh(当前方目差 / scale)。
    p.add_argument("--val-target", choices=["win", "margin"], default="win")
    p.add_argument("--val-margin-scale", type=float, default=20.0)
    p.add_argument("--w-own", type=float, default=0.3)
    # 填自己的单点眼：目标里抹掉坏手 + 辅助惩罚；自对弈根节点也禁止这类手。
    p.add_argument("--w-eye", type=float, default=0.0)
    p.add_argument("--eye-target", action="store_true")
    p.add_argument("--eye-guard", action="store_true")
    p.add_argument("--prior-eps", type=float, default=0.6)
    p.add_argument("--prior-temp", type=float, default=6.0)
    p.add_argument("--prior-decay", type=int, default=40)
    p.add_argument("--seed", type=int, default=20261130)
    p.add_argument("--device", default="auto")
    p.add_argument("--out", default="")
    p.add_argument("--verbose", action="store_true")
    return p


def main():
    argv = sys.argv[1:]
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd = argv[0]
    p = base_parser()
    p.add_argument("--games", type=int, default=64)
    p.add_argument("--external", default="",
                   help="外部陪练对局的 pickle（_opp_collect.py 产出），只进 buffer 不参与自对弈")
    p.add_argument("--external-wins-only", action="store_true",
                   help="只保留 TGN 获胜的外部对局（偏差对照臂用，默认全部保留）")
    p.add_argument("--external-limit", type=int, default=0,
                   help="外部对局最多用多少局（0=全部）；B/C 对照必须设成同一个数")
    p.add_argument("--external-seed", type=int, default=7,
                   help="外部对局子集抽样种子（保证 B/C 用同一批局的同色同贴目分布）")
    # 跨作业 replay：本机文件，作业输入带上、作业结束再 cp 回来；默认关。
    p.add_argument("--replay", default="",
                   help="跨作业 replay pickle 路径；启动时并入 buffer，训练后原子写回")
    p.add_argument("--replay-max-gens", type=int, default=0,
                   help="replay 最多保留几代（0=用 --buffer）")
    p.add_argument("--replay-out", default="",
                   help="replay 写回路径（默认覆盖 --replay）；候选代先写这里，胜出后再替换强代库")
    p.add_argument("--gens", type=int, default=1)
    p.add_argument("--positions", type=int, default=20000)
    p.add_argument("--buffer", type=int, default=8)
    p.add_argument("--eval-every", type=int, default=0)
    p.add_argument("--eval-pairs", type=int, default=2)
    p.add_argument("--roll-playouts", type=int, default=48)
    p.add_argument("--keep-every", type=int, default=10)
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--worker-device", default="auto")
    # 分块自对弈：每 block 局落盘一次 _sp_partial.pkl；配合 --deadline-sec 可在
    # 进程超时前停止取新块，用已完成的对局训练并保存模型（0=不分块，保持旧行为）。
    p.add_argument("--chunk-games", type=int, default=0,
                   help="每块自对弈局数；0=一次性跑完 --games")
    p.add_argument("--deadline-sec", type=int, default=0,
                   help="自对弈阶段的时间预算（秒）；到点后停止取新块，用已完成数据训练")
    p.add_argument("--resume", default="")
    p.add_argument("--anchor", default="",
                   help="教师模型 ckpt；训练时加策略 KL + 价值 MSE 锚定（容量扩展用）")
    p.add_argument("--anchor-weight", type=float, default=0.0)
    p.add_argument("--ckpt", default="")
    p.add_argument("--ckpt-b", default="")
    p.add_argument("--opponents", default="")
    p.add_argument("--pairs", type=int, default=6)
    p.add_argument("--boards", default="")
    a = p.parse_args(argv[1:])
    if cmd == "train":
        return cmd_train(a)
    if cmd == "eval":
        return cmd_eval(a)
    if cmd == "transfer":
        return cmd_transfer(a)
    print("未知子命令：%s" % cmd)
    return 2


if __name__ == "__main__":
    raise SystemExit(main() or 0)
