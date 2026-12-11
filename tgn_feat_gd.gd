class_name TGNTile
extends RefCounted

## ============================================================================
## TGN 的**特征与拓扑**纯 GDScript 实现（2026-12-01）
## ============================================================================
##
## 与 `bohrium/tilego2/tg_feat.py` / `tg_core.Topo` **逐项对齐**（对拍见 `_tgn_gate.gd`）：
##   · 静态通道：deg/deg_max、rim(=deg<deg_max)、d_rim/max、radial、area/mean/4
##   · 局面通道：own/opp/empty、块气块大小与打吃、逐空点落子后气数/提子/自杀式/连接/劫点、
##     到最近己方/对方子的跳数、两个调和场（16 次与 64 次 Jacobi）、1 跳与 2 跳的同色占比
##   · 全局量：手数比、空点比、子差、贴目、执色、双方打吃子数
##
## ★ 为什么特征要在 GDScript 里重算而不是"让网络自己去学"：本项目实测过（FlowNet 报告），
##   「让网络算场」打不过 8 次迭代的求解器；这些量能精确算，就该精确算完当通道喂进去。
##
## ★ 提速要点：`adj` 存成扁平 `PackedInt32Array` + 每点偏移，热循环里不碰 Array 的装箱。

const F_IN := 28
const G_IN := 7
const LIB_CAP := 8.0
const DCAP := 9.0
const BFS_STEPS := 9
## 调和场迭代次数：**必须取 `tg_fast.PHI1/PHI2`（12/40）**，不是 `tg_feat.batch_from` 的默认 (16,64)。
## 训练数据由 `tg_fast.features` 产出，两者差 4/24 次迭代，实测 phi 通道差到 1.3e-1。
const PHI1 := 12
const PHI2 := 40

## 几何通道是否照训练口径置零（详见 `setup()` 里那段说明；重训后可关掉）。
const ZERO_GEOM := true

var n: int = 0
var deg_max: int = 0
var adj := PackedInt32Array()       # 扁平邻接
var off := PackedInt32Array()       # n+1 偏移
var deg := PackedInt32Array()
var is_rim := PackedFloat32Array()
var d_rim := PackedFloat32Array()   # 已归一
var radial := PackedFloat32Array()
var area := PackedFloat32Array()
var dist := PackedInt32Array()      # n*n 跳数
var dist_bin := PackedInt32Array()  # min(dist,12)
var adj_pad := PackedInt32Array()   # n*deg_max
var nb_mask := PackedByteArray()
var n1 := PackedFloat32Array()      # 1 跳邻居数（≥1）
var n2 := PackedFloat32Array()      # 2 跳邻居数（≥1）
var deg_feat := PackedFloat32Array()

## 建盘（adjacency: Array[Array[int]]；centroids: Array[Vector2]；areas: Array[float]）
func setup(adjacency: Array, centroids: Array, areas: Array) -> void:
	n = adjacency.size()
	deg.resize(n)
	off.resize(n + 1)
	var tot := 0
	for i in n:
		deg[i] = (adjacency[i] as Array).size()
		off[i] = tot
		tot += deg[i]
	off[n] = tot
	adj.resize(tot)
	deg_max = 0
	for i in n:
		var a: Array = adjacency[i]
		for j in a.size():
			adj[off[i] + j] = int(a[j])
		if deg[i] > deg_max:
			deg_max = deg[i]
	# ★★ 2026-12-01 实测结论：**radial 与 area 两通道必须喂 0**，不能喂"正确几何"。
	#
	#   缘由：`bohrium/tilego2/dump_boards.gd` 把 `g.tiles[i]`（**顶点下标**，Array[int]）
	#   当成 `PackedVector2Array` 读，取到的是全 0 坐标 ⇒ 当年生成 `boards/dump_*.json` 时
	#   `polys` / `centroids` / `areas` **全是 0**。对拍实测：训练数据里通道 20（radial）
	#   与 21（area）**恒为 0**（`tgn_golden.json` 里 170 个点无一非零）。
	#   ⇒ 这份权重是在"这两个通道不提供信息"的条件下训练出来的。推理时喂真实几何，
	#     等于把输入推到分布外：实测 logits 最大差 1.6e1、value 差 0.4 —— 完全不是同一个网络行为了。
	#
	#   ⇒ 现在照训练时的口径喂 0，保证「同一份权重、同一套特征」；同时把这条**缺陷**记录在案：
	#     修 `dump_boards.gd` → 重新导盘 → 重训之后，把下面 `ZERO_GEOM` 改成 false 即可启用真几何。
	#     （不改判据：`_tgn_gate.gd` 的 1e-4/1e-3 门禁就是靠"照训练口径"才成立。）
	is_rim.resize(n)
	deg_feat.resize(n)
	for i in n:
		is_rim[i] = 1.0 if deg[i] < deg_max else 0.0
		deg_feat[i] = float(deg[i]) / float(maxi(deg_max, 1))
	var rim := PackedInt32Array()
	for i in n:
		if is_rim[i] > 0.0:
			rim.append(i)
	var dr := _bfs_multi(rim)
	var drmax := 1.0
	for i in n:
		if float(dr[i]) > drmax:
			drmax = float(dr[i])
	d_rim.resize(n)
	for i in n:
		d_rim[i] = float(dr[i]) / drmax
	# 面积与径向（见上面那段：训练时恒为 0，这里照训练口径给 0）
	var amean := 0.0
	for i in n:
		amean += float(areas[i])
	amean = maxf(amean / float(maxi(n, 1)), 1e-6)
	area.resize(n)
	for i in n:
		area[i] = float(areas[i]) / amean / 4.0
	var cx := 0.0
	var cy := 0.0
	for i in n:
		cx += (centroids[i] as Vector2).x
		cy += (centroids[i] as Vector2).y
	cx /= float(maxi(n, 1))
	cy /= float(maxi(n, 1))
	var rmax := 1e-9
	radial.resize(n)
	for i in n:
		var c: Vector2 = centroids[i]
		radial[i] = sqrt(pow(c.x - cx, 2.0) + pow(c.y - cy, 2.0))
		if radial[i] > rmax:
			rmax = radial[i]
	for i in n:
		radial[i] = radial[i] / rmax
	if ZERO_GEOM:
		for i in n:
			area[i] = 0.0
			radial[i] = 0.0
	# 全对跳数 + 分箱 + 1/2 跳邻居数
	dist.resize(n * n)
	dist_bin.resize(n * n)
	n1.resize(n)
	n2.resize(n)
	for i in n:
		var d := _bfs_multi(PackedInt32Array([i]))
		var c1 := 0
		var c2 := 0
		for j in n:
			var dj: int = d[j]
			dist[i * n + j] = dj
			dist_bin[i * n + j] = mini(dj, 12)
			if dj == 1:
				c1 += 1
			elif dj == 2:
				c2 += 1
		n1[i] = float(maxi(c1, 1))
		n2[i] = float(maxi(c2, 1))
	# padded 邻接（自环填充 + 邻居掩码）
	adj_pad.resize(n * deg_max)
	nb_mask.resize(n * deg_max)
	for i in n:
		for j in deg_max:
			if j < deg[i]:
				adj_pad[i * deg_max + j] = adj[off[i] + j]
				nb_mask[i * deg_max + j] = 1
			else:
				adj_pad[i * deg_max + j] = i
				nb_mask[i * deg_max + j] = 0

func _bfs_multi(srcs: PackedInt32Array) -> PackedInt32Array:
	var d := PackedInt32Array()
	d.resize(n)
	for i in n:
		d[i] = 1 << 20
	var q := PackedInt32Array()
	for s in srcs:
		d[s] = 0
		q.append(s)
	var qi := 0
	while qi < q.size():
		var cur: int = q[qi]
		qi += 1
		var d1 := d[cur] + 1
		for k in range(off[cur], off[cur + 1]):
			var u: int = adj[k]
			if d[u] > d1:
				d[u] = d1
				q.append(u)
	return d

# ---------------------------------------------------------------- 局面特征
## board: Dictionary {idx: 1|2}（游戏侧口径）；返回 {X, G, legal, caps, sum_libs}
func build(board: Dictionary, side: int, ko: int, komi: float, ply: int) -> Dictionary:
	var b := PackedByteArray()
	b.resize(n)
	for k in board.keys():
		var i := int(k)
		if i >= 0 and i < n:
			b[i] = int(board[k])
	var opp := 3 - side
	# ---- 连通块（gid / 大小 / 气数）
	var gid := PackedInt32Array()
	gid.resize(n)
	for i in n:
		gid[i] = -1
	var gsize := PackedInt32Array()
	var glib := PackedInt32Array()
	var gstones := []
	var gsets := []          # 每块的**气集合**（Dictionary，键=空点号）
	var stack := PackedInt32Array()
	var mark := PackedByteArray()
	mark.resize(n)
	for s in n:
		if b[s] == 0 or gid[s] >= 0:
			continue
		var g := gsize.size()
		gid[s] = g
		stack.resize(1)
		stack[0] = s
		var sp := 0
		var cells := PackedInt32Array()
		var libs := {}
		var c := b[s]
		while sp < stack.size():
			var cur: int = stack[sp]
			sp += 1
			cells.append(cur)
			for k in range(off[cur], off[cur + 1]):
				var u: int = adj[k]
				if b[u] == 0:
					libs[u] = true
				elif b[u] == c and gid[u] < 0:
					gid[u] = g
					stack.append(u)
		gsize.append(cells.size())
		glib.append(libs.size())
		gstones.append(cells)
		gsets.append(libs)
	# ---- 逐空点着法信息
	var X := PackedFloat32Array()
	X.resize(n * F_IN)
	var legal := PackedInt32Array()
	var caps_by_v := {}
	var atari_own := 0
	var atari_opp := 0
	for i in n:
		var po := 1.0 if b[i] == side else 0.0
		var pp := 1.0 if b[i] == opp else 0.0
		X[i * F_IN + 0] = po
		X[i * F_IN + 1] = pp
		X[i * F_IN + 2] = 1.0 if b[i] == 0 else 0.0
		if b[i] != 0:
			var g2: int = gid[i]
			var l2: float = float(mini(glib[g2], int(LIB_CAP))) / LIB_CAP
			var s2: float = minf(float(gsize[g2]) / float(n) * 4.0, 1.0)
			if b[i] == side:
				X[i * F_IN + 3] = l2
				X[i * F_IN + 4] = s2
				if glib[g2] == 1:
					X[i * F_IN + 5] = 1.0
					atari_own += 1
			else:
				X[i * F_IN + 6] = l2
				X[i * F_IN + 7] = s2
				if glib[g2] == 1:
					X[i * F_IN + 8] = 1.0
					atari_opp += 1
			continue
		# 空点：落子会怎样
		if i == ko:
			X[i * F_IN + 13] = 1.0
			continue
		var libset := {}
		var caps := PackedInt32Array()
		var seen_g := {}
		for k in range(off[i], off[i + 1]):
			var u2: int = adj[k]
			var cu: int = b[u2]
			if cu == 0:
				libset[u2] = true
			elif cu == side:
				var gg: int = gid[u2]
				if gg >= 0 and glib[gg] > 1:
					# ★ 并入的是该块的**气**（`gsets`），不是它的子 —— 这一点写错时不会报错，
					#   只会让"落子后气数"恒偏小、把正常手判成自杀式（本轮实测：点 167 的气 4 被判成 1）。
					var ls: Dictionary = gsets[gg]
					for j in ls.keys():
						libset[j] = true
			else:
				var gg2: int = gid[u2]
				if gg2 >= 0 and not seen_g.has(gg2):
					seen_g[gg2] = true
					if glib[gg2] == 1:
						for j in gstones[gg2]:
							caps.append(j)
		libset.erase(i)
		var extra := 0
		for p in caps:
			for k in range(off[i], off[i + 1]):
				if adj[k] == p:
					extra += 1
					break
		var nlibs: int = libset.size() + extra
		X[i * F_IN + 9] = float(mini(nlibs, int(LIB_CAP))) / LIB_CAP
		if nlibs <= 0:
			continue
		legal.append(i)
		X[i * F_IN + 14] = 1.0
		if caps.size() > 0:
			caps_by_v[i] = caps
			X[i * F_IN + 10] = minf(float(caps.size()) * 2.0, 4.0) / 4.0
		if nlibs == 1 and caps.size() == 0:
			X[i * F_IN + 11] = 1.0
		if nlibs > 1:
			for k in range(off[i], off[i + 1]):
				var u3: int = adj[k]
				if b[u3] == side and glib[gid[u3]] > 1:
					X[i * F_IN + 12] = 1.0
					break
	# ---- 跳数（到最近己方/对方子的 BFS 跳数，截断 9）
	var src_o := PackedInt32Array()
	var src_p := PackedInt32Array()
	for i in n:
		if b[i] == side:
			src_o.append(i)
		elif b[i] == opp:
			src_p.append(i)
	var do_ := _bfs_multi(src_o) if src_o.size() > 0 else _fill(BFS_STEPS)
	var dp_ := _bfs_multi(src_p) if src_p.size() > 0 else _fill(BFS_STEPS)
	for i in n:
		X[i * F_IN + 15] = float(mini(do_[i], BFS_STEPS)) / DCAP
		X[i * F_IN + 16] = float(mini(dp_[i], BFS_STEPS)) / DCAP
		X[i * F_IN + 17] = deg_feat[i]
		X[i * F_IN + 18] = is_rim[i]
		X[i * F_IN + 19] = d_rim[i]
		X[i * F_IN + 20] = radial[i]
		X[i * F_IN + 21] = area[i]
	# ---- 两个调和场（16 / 64 次 Jacobi）+ 1/2 跳同色占比
	var phi16 := _phi(b, PHI1)
	var phi64 := _phi(b, PHI2)
	var sgn := 1.0 if side == 1 else -1.0
	for i in n:
		X[i * F_IN + 22] = (2.0 * phi16[i] - 1.0) * sgn
		X[i * F_IN + 23] = (2.0 * phi64[i] - 1.0) * sgn
	for i in n:
		var s1o := 0.0
		var s1p := 0.0
		var s2o := 0.0
		var s2p := 0.0
		for j in n:
			var dj: int = dist[i * n + j]
			if dj == 1:
				if b[j] == side:
					s1o += 1.0
				elif b[j] == opp:
					s1p += 1.0
			elif dj == 2:
				if b[j] == side:
					s2o += 1.0
				elif b[j] == opp:
					s2p += 1.0
		X[i * F_IN + 24] = s1o / n1[i]
		X[i * F_IN + 25] = s1p / n1[i]
		X[i * F_IN + 26] = s2o / n2[i]
		X[i * F_IN + 27] = s2p / n2[i]
	# ---- 全局量
	var empty_cnt := 0
	var stones_o := 0
	var stones_p := 0
	for i in n:
		if b[i] == 0:
			empty_cnt += 1
		elif b[i] == side:
			stones_o += 1
		else:
			stones_p += 1
	var G := PackedFloat32Array()
	G.resize(G_IN)
	G[0] = float(ply) / float(maxi(n, 1))
	G[1] = float(empty_cnt) / float(maxi(n, 1))
	G[2] = float(stones_o - stones_p) / float(maxi(n, 1))
	G[3] = komi / 10.0
	G[4] = 1.0 if side == 1 else -1.0
	G[5] = float(atari_own) / float(maxi(n, 1)) * 4.0
	G[6] = float(atari_opp) / float(maxi(n, 1)) * 4.0
	return {"X": X, "G": G, "legal": legal, "caps": caps_by_v, "b": b,
			"gid": gid, "gsize": gsize, "glib": glib}

func _fill(v: int) -> PackedInt32Array:
	var d := PackedInt32Array()
	d.resize(n)
	for i in n:
		d[i] = v
	return d

## 调和场：黑=1/白=0/空=0.5，空点取邻域均值（Jacobi，权重 1/度）
func _phi(b: PackedByteArray, iters: int) -> PackedFloat32Array:
	var phi := PackedFloat32Array()
	phi.resize(n)
	var free := PackedByteArray()
	free.resize(n)
	for i in n:
		phi[i] = 1.0 if b[i] == 1 else (0.0 if b[i] == 2 else 0.5)
		free[i] = 1 if b[i] == 0 else 0
	var nxt := PackedFloat32Array()
	nxt.resize(n)
	for _it in iters:
		for i in n:
			if free[i] == 0:
				nxt[i] = phi[i]
				continue
			var d: int = deg[i]
			if d == 0:
				nxt[i] = phi[i]
				continue
			var s := 0.0
			for k in range(off[i], off[i + 1]):
				s += phi[adj[k]]
			nxt[i] = s / float(d)
		for i in n:
			phi[i] = nxt[i]
	return phi
