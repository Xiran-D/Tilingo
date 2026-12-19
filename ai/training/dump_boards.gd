extends Node

# ====== 一次性探针：把各棋盘类型 × 尺寸档的邻接图 dump 成 JSON ======
## 目的：训练侧（Python）必须拿到**游戏真源**生成的瓷砖邻接图，而不是在 Python 里
##   重写一遍密铺算法（那样必然与工程分家）。本探针只读：实例化 game.tscn 但**不入树**
##   （因此不触发 _ready、不碰 UI/联机/音乐），只调用 `_apply_board_size()` + `generate_board()`，
##   然后把 tiles / adjacency / board 读出来写 JSON。不改游戏工程任何文件。
##
## 跑法（Godot 4.7 headless，见 README_en.md 里那条二进制路径）：
##   godot --headless --path <工程根> res://ai/training/dump_boards.tscn \
##         -- --outdir=<绝对目录>
##
## 输出每个盘一个文件 dump_<board>_<tier>.json：
##   {name, board_type, size_id, n, adj, centroids, polys, areas, rim_deg}
##   adj      : n × deg（邻居 id）
##   polys    : n × k × 2（瓷砖多边形，仅用于算质心/画图，规则不用）
##   centroids: n × 2（多边形质心，供几何特征与可视化）

const CASES := [
	# [board_type, size_id, 文件标签]
	[GameConfig.BOARD_PENROSE, GameConfig.SMALL, "penrose_s"],
	[GameConfig.BOARD_PENROSE, GameConfig.STANDARD, "penrose_m"],
	[GameConfig.BOARD_PENROSE, GameConfig.ENHANCED, "penrose_l"],
	[GameConfig.BOARD_CUBE, GameConfig.SMALL, "cube_s"],
	[GameConfig.BOARD_CUBE, GameConfig.STANDARD, "cube_m"],
	[GameConfig.BOARD_CUBE, GameConfig.ENHANCED, "cube_l"],
	[GameConfig.BOARD_KITE, GameConfig.SMALL, "kite_s"],
	[GameConfig.BOARD_KITE, GameConfig.STANDARD, "kite_m"],
	[GameConfig.BOARD_KITE, GameConfig.ENHANCED, "kite_l"],
	[GameConfig.BOARD_SNOWFLAKE, GameConfig.SMALL, "snow_s"],
	[GameConfig.BOARD_SNOWFLAKE, GameConfig.STANDARD, "snow_m"],
	[GameConfig.BOARD_SNOWFLAKE, GameConfig.ENHANCED, "snow_l"],
	[GameConfig.BOARD_HEPTA, GameConfig.SMALL, "hepta_s"],
	[GameConfig.BOARD_HEPTA, GameConfig.STANDARD, "hepta_m"],
	[GameConfig.BOARD_HEPTA, GameConfig.ENHANCED, "hepta_l"],
	[GameConfig.BOARD_NONA, GameConfig.SMALL, "nona_s"],
	[GameConfig.BOARD_NONA, GameConfig.STANDARD, "nona_m"],
	[GameConfig.BOARD_HAT, GameConfig.SMALL, "hat_s"],
	[GameConfig.BOARD_HAT, GameConfig.STANDARD, "hat_m"],
	[GameConfig.BOARD_HAT, GameConfig.ENHANCED, "hat_l"],
]

func _ready() -> void:
	var outdir := "res://ai/training/boards"
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--outdir="):
			outdir = a.substr(9)
	DirAccess.make_dir_recursive_absolute(outdir)
	var scene: PackedScene = load("res://game/game.tscn")
	if scene == null:
		print("[dump] ✗ 载不进 game.tscn")
		get_tree().quit(1)
		return
	var made := 0
	for c in CASES:
		var g: Node = scene.instantiate()
		GameConfig.board_random_shape = false
		GameConfig.board_type = c[0]
		GameConfig.board_size = c[1]
		g._apply_board_size(c[1])
		g.generate_board()
		var n: int = g.tiles.size()
		if n <= 0:
			print("[dump] ✗ %s 生成失败（n=0）" % c[2])
			g.free()
			continue
		var adj := []
		var centroids := []
		var polys := []
		var areas := []
		for i in n:
			var nb: Array = g.adjacency[i]
			adj.append(Array(nb))
			var poly: PackedVector2Array = g.tiles[i]
			var pl := []
			var cx := 0.0
			var cy := 0.0
			for k in poly.size():
				pl.append([snappedf(poly[k].x, 0.0001), snappedf(poly[k].y, 0.0001)])
				cx += poly[k].x
				cy += poly[k].y
			cx /= float(poly.size())
			cy /= float(poly.size())
			polys.append(pl)
			centroids.append([snappedf(cx, 0.0001), snappedf(cy, 0.0001)])
			areas.append(snappedf(_poly_area(poly), 0.000001))
		var rec := {
			"tag": c[2],
			"name": _board_label(c[0]),
			"board_type": c[0],
			"size_id": c[1],
			"n": n,
			"edges": _count_edges(adj),
			"adj": adj,
			"centroids": centroids,
			"polys": polys,
			"areas": areas,
			"vertices": g.vertices.size(),
		}
		var path := "%s/dump_%s.json" % [outdir, c[2]]
		var f := FileAccess.open(path, FileAccess.WRITE)
		if f == null:
			print("[dump] ✗ 写不进 %s" % path)
			g.free()
			continue
		f.store_string(JSON.stringify(rec))
		f.close()
		made += 1
		print("[dump] %s %s → n=%d 边=%d 顶点=%d 度数谱=%s" % [
			c[2], rec["name"], n, rec["edges"], g.vertices.size(), _deg_hist(adj)])
		g.free()
	print("[dump] 完成 %d 张盘 → %s" % [made, outdir])
	get_tree().quit(0)

func _board_label(bt: int) -> String:
	match bt:
		GameConfig.BOARD_PENROSE: return "彭罗斯"
		GameConfig.BOARD_CUBE: return "立方体"
		GameConfig.BOARD_KITE: return "筝形"
		GameConfig.BOARD_SNOWFLAKE: return "雪花"
		GameConfig.BOARD_HEPTA: return "七曜"
		GameConfig.BOARD_NONA: return "向日葵"
		GameConfig.BOARD_HAT: return "爱因斯坦"
	return "?"

func _poly_area(p: PackedVector2Array) -> float:
	var a := 0.0
	for i in p.size():
		var q: Vector2 = p[(i + 1) % p.size()]
		a += p[i].x * q.y - q.x * p[i].y
	return absf(a) * 0.5

func _count_edges(adj: Array) -> int:
	var s := 0
	for a in adj:
		s += (a as Array).size()
	return s / 2

func _deg_hist(adj: Array) -> String:
	var h := {}
	for a in adj:
		var d: int = (a as Array).size()
		h[d] = int(h.get(d, 0)) + 1
	var keys: Array = h.keys()
	keys.sort()
	var out := ""
	for k in keys:
		out += "%d:%d " % [k, h[k]]
	return out.strip_edges()
