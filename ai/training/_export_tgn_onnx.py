# -*- coding: utf-8 -*-
"""导出 P4b TGN 为动态拓扑 ONNX（n/deg_max 可变），并与 PyTorch 对拍。"""
import json
import os
import sys

import numpy as np
import torch
import torch.nn as nn

import tg_core
import tg_feat
import tg_net

HERE = os.path.dirname(os.path.abspath(__file__))
CKPT = sys.argv[1] if len(sys.argv) > 1 else "p4b.pt"
OUT = os.path.join(os.path.dirname(HERE), "tgn.onnx")


class Wrap(nn.Module):
    def __init__(self, model):
        super().__init__()
        self.model = model

    def forward(self, x, g, adj, nb, dist):
        # nb 用 int64 传入，避免不同 ORT 绑定对 bool 张量布局的差异。
        return self.model(x, g, adj, nb != 0, dist)


def main():
    ck = torch.load(CKPT, map_location="cpu", weights_only=False)
    sd = ck["model"]
    meta = ck.get("meta", {})
    model = tg_net.TGN(len(tg_feat.FEATS), len(tg_feat.GLOBALS),
                       d=int(meta.get("dim", 96)),
                       local_layers=int(meta.get("local_layers", 5)),
                       global_layers=int(meta.get("global_layers", 1)),
                       heads=int(meta.get("heads", 4)),
                       ffn=int(meta.get("ffn", 0)))
    model.load_state_dict(sd)
    model.eval()
    boards = tg_core.load_boards()
    topo = boards["penrose_m"]
    n = topo.n
    deg_max = int(topo.deg_max)
    adj = torch.from_numpy(topo.adj_pad.astype(np.int64))
    nb = torch.zeros((n, deg_max), dtype=torch.int64)
    for i in range(n):
        nb[i, :int(topo.deg[i])] = 1
    dist = torch.from_numpy(topo.dist_bin.astype(np.int64))
    wrap = Wrap(model).eval()

    torch.manual_seed(20261214)
    x = torch.randn(1, n, len(tg_feat.FEATS), dtype=torch.float32)
    g = torch.randn(1, len(tg_feat.GLOBALS), dtype=torch.float32)
    with torch.no_grad():
        ref = wrap(x, g, adj, nb, dist)
    torch.onnx.export(
        wrap, (x, g, adj, nb, dist), OUT,
        input_names=["x", "g", "adj", "nb", "dist"],
        output_names=["logits", "value", "own"],
        dynamic_axes={
            "x": {1: "n"}, "adj": {0: "n", 1: "deg"},
            "nb": {0: "n", 1: "deg"}, "dist": {0: "n", 1: "n"},
            "logits": {1: "n_out"}, "own": {1: "n"},
        },
        opset_version=17, do_constant_folding=True, dynamo=False)
    print("[onnx] wrote", OUT, os.path.getsize(OUT))

    import onnxruntime as ort
    so = ort.SessionOptions()
    so.intra_op_num_threads = 4
    so.inter_op_num_threads = 1
    sess = ort.InferenceSession(OUT, sess_options=so, providers=["CPUExecutionProvider"])
    names = ["logits", "value", "own"]
    report = {}
    for tag in ("penrose_m", "penrose_l"):
        t = boards[tag]
        nt = t.n
        dmax = int(t.deg_max)
        a = torch.from_numpy(t.adj_pad.astype(np.int64))
        b = torch.zeros((nt, dmax), dtype=torch.int64)
        for i in range(nt):
            b[i, :int(t.deg[i])] = 1
        d = torch.from_numpy(t.dist_bin.astype(np.int64))
        xt = torch.randn(1, nt, len(tg_feat.FEATS), dtype=torch.float32)
        with torch.no_grad():
            rt = wrap(xt, g, a, b, d)
        outs = sess.run(None, {"x": xt.numpy(), "g": g.numpy(), "adj": a.numpy(),
                              "nb": b.numpy(), "dist": d.numpy()})
        report[tag] = {"n": nt, "deg_max": dmax}
        for k, ra, o in zip(names, rt, outs):
            rv = ra.numpy()
            diff = float(np.max(np.abs(rv - o)))
            report[tag][k] = {"max_abs": diff, "shape": list(o.shape)}
            print("[onnx] %s %s max_abs=%.3e shape=%s" % (tag, k, diff, o.shape))
            if diff > 1e-3:
                raise RuntimeError("ONNX 对拍超限：%s %s %.3e" % (tag, k, diff))
    with open(os.path.join(HERE, "onnx_check.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
