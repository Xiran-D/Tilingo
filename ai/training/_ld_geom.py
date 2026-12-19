# -*- coding: utf-8 -*-
"""死活几何：空区/眼/团的关键点。只依赖纯 Python（numpy 都不需要）。

与 `_ld_gen.py` 里的同名判据同源，但这里是**给实战局面用**的版本：
盘面直接从对局里取，不构造形状。可以在本机单独跑（不需要 torch）。
"""
EMPTY, BLACK, WHITE = 0, 1, 2


def empty_regions(board, adj):
    seen = set()
    out = []
    for i in range(len(board)):
        if board[i] != EMPTY or i in seen:
            continue
        stack = [i]
        seen.add(i)
        comp = []
        while stack:
            u = stack.pop()
            comp.append(u)
            for w in adj[u]:
                if board[w] == EMPTY and w not in seen:
                    seen.add(w)
                    stack.append(w)
        out.append(comp)
    return out


def eye_regions(board, adj, color):
    """被 color 完全包住的空区（真眼）。要求边界非空。"""
    res = []
    for r in empty_regions(board, adj):
        rs = set(r)
        bd = {w for t in r for w in adj[t] if w not in rs}
        if bd and all(board[w] == color for w in bd):
            res.append(r)
    return res


def groups_of(board, adj, color):
    seen = set()
    out = []
    for i in range(len(board)):
        if board[i] != color or i in seen:
            continue
        stack = [i]
        seen.add(i)
        comp = []
        while stack:
            u = stack.pop()
            comp.append(u)
            for w in adj[u]:
                if board[w] == color and w not in seen:
                    seen.add(w)
                    stack.append(w)
        out.append(comp)
    return out


def eyes_of_group(board, adj, color, grp):
    """只数**本团自己的**眼：空区边界全部落在本团内。"""
    gs = set(grp)
    res = []
    for r in eye_regions(board, adj, color):
        rs = set(r)
        bd = {w for t in r for w in adj[t] if w not in rs}
        if bd and bd <= gs:
            res.append(r)
    return res


def vital_points(board, adj, color, grp, cur_eyes=None):
    """找一手能补出第二眼。

    条件：本团当前正好一眼；候选点是本团邻接的空点；落子后本团眼数 ≥ 2。
    返回 (v, 现有眼的格子) 或 (None, None)。

    ★ 候选**包含现有眼内部**的点：三格大眼的补眼手正是填中间那一点，把它拆成两只眼。
      早期版本把眼位排除掉，于是这类手永远找不到（合成局面上 0/12 复现）。
      "往一眼里乱填"那种坏手会被"落子后眼数 ≥ 2"直接筛掉，不需要额外排除。
    """
    if cur_eyes is None:
        cur_eyes = eyes_of_group(board, adj, color, grp)
    if len(cur_eyes) != 1:
        return None, cur_eyes
    cand = set()
    for t in grp:
        for w in adj[t]:
            if board[w] == EMPTY:
                cand.add(w)
    out = []
    for v in sorted(cand):
        b2 = list(board)
        b2[v] = color
        if len(eyes_of_group(b2, adj, color, list(grp) + [v])) >= 2:
            out.append(v)
    return out, cur_eyes


def vital_point(board, adj, color, grp, cur_eyes=None):
    """兼容旧调用：只取一个关键点。返回 (v 或 None, 现有眼)。"""
    vs, e = vital_points(board, adj, color, grp, cur_eyes)
    return (vs[0] if vs else None), e


def bad_eye_moves(board, adj, color, legal=None, caps=None):
    """返回「填自己单点眼」的坏手集合（不碰多格大眼的补眼手）。

    判据：眼区长度 == 1、该点合法、落子不提对方子、落子后本团眼数不增加。
    `caps` 是 {点: 被提子 tuple}（`Pos.move_info` / `FastBoard.analyze` 的 caps）。
    """
    bad = set()
    for grp in groups_of(board, adj, color):
        eyes = eyes_of_group(board, adj, color, grp)
        one = [int(r[0]) for r in eyes if len(r) == 1]
        if not one:
            continue
        for v in one:
            if legal is not None and v not in legal:
                continue
            if caps is not None and len(caps.get(v, ())) > 0:
                continue
            b2 = list(board)
            b2[v] = color
            merged = [g for g in groups_of(b2, adj, color) if v in g]
            ne = len(eyes_of_group(b2, adj, color, merged[0])) if merged else 0
            if ne <= len(eyes):
                bad.add(v)
    return bad

