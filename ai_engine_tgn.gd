class_name TGNAI
extends RefCounted

## ============================================================================
## 「天工」—— 图神经网络 TGN 对手（**纯 GDScript 推理**，2026-12-01 重写）
## ============================================================================
##
## 【这一版与上一版的区别】上一版把前向放在本机 Python 服务里（外部进程 + HTTP），
##   实战中反复因为"服务没起来/连不上"而**静默停手**。用户口令「这次不起 python 直接用 GDScript」
##   ⇒ 前向、特征、决策全部搬进本进程，零外部依赖。
##
## 【算力这笔账（实测，不是估算）】
##   GDScript 约 14.9 M 乘加/秒；整网一次前向 ≈ 2.7 s（`_tgn_gate.tscn` 实测），
##   特征 ≈ 2.8 ms。48 次模拟的树搜索在此语言里是分钟级 ⇒ **本档每手只做一次前向**
##   （策略头取 argmax + 停手门），不做搜索。
##   ★ 2026-12-07 起决策层多一道**规则掩码**：跳过"四邻皆己色"的单点眼位。
##     第 39 代训练已把自填眼率从 16.5% 降到 10.4%，但仍不是 0；掩码是兜底，
##     只在还有别的合法着法时生效，全盘只剩眼位时退回最佳眼位。
##   ⚠️ 因此本档棋力**弱于**《TGN对战流水》里那个"48 次模拟"的版本（那份战绩是对局的真源），
##     不要把两者混为一谈 —— 前向放线程里跑（`WorkerThreadPool`），主线程照常渲染，
##     玩家看到的只是"思考约 2~3 秒"。
##
## 【口径（唯一真源仍然在 Python 侧）】
##   · 权重：`res://ai/tgn_weights.bin` + `.json`，由 `_export_tgn_for_gd.py` 从
##     `bohrium/tgn_penrose_m.pt`（第 41 代，2026-12-10 接入；源权重
##     `bohrium/p4b/model_p4b.pt`）导出；
##   · 特征与拓扑：`tgn_feat_gd.gd`（对齐 `tg_fast`，含 PHI1=12/PHI2=40 这两个易错常数）；
##   · 对拍：`bohrium/tilego2/_tgn_gate.gd` 要求特征 ≤1e-4、输出 ≤1e-3 —— 现在全绿。
##     **没有这条对拍，这次移植不算数**：本轮就是靠它逮到 qkv 行步长写成 96（应为 288）
##     与"块的气"写成"块的子"两个静默错误。
##
## 【规则纪律】合法性与超级劫由游戏侧裁决：`host.can_place_at()` 与
##   `host._rk._superko_blocks()` 判否的点直接不参与 argmax；停手受停手门约束。

@export var sims: int = 1              # 接口兼容（本档实际只做一次前向）
@export var time_budget_ms: int = 3000
@export var root_width: int = 10
@export var max_playouts: int = 300
@export var threads: int = 1
## 前向使用的线程数（0 = 自动：留两核给游戏与渲染）
@export var net_threads: int = 0
@export var komi: float = 0.0
## 停手门：空点 ≤ max(floor, frac·n) 时才允许停手（与训练同口径）
@export var pass_frac: float = 0.08
@export var pass_floor: int = 4
## 等盘上限（秒）：GUI 选盘流程下盘会在玩家选完之后才建
@export var wait_board_s: float = 20.0
## 每手一行的调试打印（2026-12-05）。对打/轮转赛一局两百多手，几十局就是上万行，
## 会把总账挤出批处理日志的尾部；仪器侧置真，游戏内保持默认假。
@export var quiet: bool = false

var adj: Array = []
var n: int = 0
var ai_color: int = 1
var rng := RandomNumberGenerator.new()
## 由 `game.gd` 注入（用于取规则裁决 + 挂定时器）
var host: Node = null

var last_ms: float = 0.0
var last_value: float = 0.0
var last_top: Array = []          # 前三个候选 [点号, 概率]
var last_error: String = ""

var _tk: TGNTile = null
var _net: TGNNet = null
var _ready_net: bool = false
var _last_move: int = -1
var _job: int = -1
var _job_result: Dictionary = {}

func setup(adjacency: Array, ai: int, seed: int = 0) -> void:
	ai_color = ai
	rng.seed = seed if seed != 0 else int(Time.get_ticks_usec())
	_build_topology(adjacency)

func _build_topology(adjacency: Array) -> void:
	adj = adjacency
	n = adjacency.size()
	_tk = TGNTile.new()
	# 几何通道照训练口径置零（原因见 `tgn_feat_gd.gd` 的 `ZERO_GEOM`），
	# 所以这里不依赖多边形：给统一面积/质心即可。
	var cents: Array = []
	var areas: Array = []
	for i in n:
		cents.append(Vector2.ZERO)
		areas.append(1.0)
	_tk.setup(adjacency, cents, areas)
	_ready_net = false
	_last_move = -1

## 接口兼容：本档不再需要多边形（几何通道按训练口径置零）。
func set_geometry(_tile_idx: Array, _verts: Array) -> void:
	pass

## 开局抢跑：**只热权重，不等盘**。
##
## ★ 2026-12-02 修「盘面拓扑为空（n=0）」：GUI 下 `_local_pick_enabled()` 恒为真
##   ⇒ `game.gd` 把 `generate_board()` **推后到玩家选盘之后**，而引擎是在 `_ready()` 里建的。
##   所以抢跑那一刻 `adjacency` 必然是空的 —— 这不是错误，是**正常的时序**。
##   原实现在这里直接判失败并弹窗，于是玩家一进对局就吃一个报错。
##   现在拆成两件事：权重（与盘无关）先载；拓扑（与盘有关）留到第一次真要用时再建，
##   并在 `choose_move_async` 里**等**盘出现（最多 `wait_board_s` 秒）。
func prewarm() -> void:
	if _net == null:
		_net = TGNNet.new()
		if not _net.load_weights("res://ai/tgn_weights.bin", "res://ai/tgn_weights.json"):
			_fail("权重载入失败（res://ai/tgn_weights.bin）")
			return
		print("[天工] 权重就绪：第 %s 代，%d 个张量" % [
			str(_net.meta.get("gen", "?")), _net._T.size()])
	_try_bind_topology()

## 权重是否已载（与盘无关）
func _weights_ready() -> bool:
	return _net != null and not _net._T.is_empty()

## 拓扑是否已绑（与盘有关）
## 三条来源，按"确定性"排序：① `setup()` 已给的；② 从活着的 host 上取的；③ 还没盘。
func _try_bind_topology() -> bool:
	if _ready_net:
		return true
	if _net == null:
		return false
	if n > 0 and _tk != null and _tk.n == n:
		_bind_net()
		return true
	if host == null or not is_instance_valid(host):
		return false
	var live = host.get("adjacency")
	if live == null or (live as Array).size() <= 0:
		return false
	var adj_live: Array = live as Array
	_build_topology(adj_live)
	_bind_net()
	print("[天工] 拓扑就绪（取自盘面）：n=%d，前向线程 %d" % [n, _net.threads])
	return true

func _bind_net() -> void:
	_net.set_topology(_tk.adj_pad, _tk.nb_mask, _tk.dist_bin, _tk.n, _tk.deg_max)
	_net.threads = net_threads if net_threads > 0 else maxi(1, mini(OS.get_processor_count() - 2, 12))
	_ready_net = true

func _ensure_net() -> bool:
	if not _weights_ready():
		prewarm()
		if not _weights_ready():
			return false
	return _try_bind_topology()

func clear_board() -> void:
	pass

func export_board() -> Dictionary:
	return {}

func scramble(_moves: int) -> void:
	pass

## 场景退出前收尾（`game.gd::_exit_tree()` 调）：等掉在飞的 WorkerThreadPool 任务。
## 不等的话任务活过场景销毁，协程醒来还会去碰已释放的 host。
var _closed: bool = false

func join_async_thread() -> void:
	_closed = true
	if _job != -1:
		WorkerThreadPool.wait_for_task_completion(_job)
		_job = -1

## 同步入口：本档会算 2~3 s，必须走异步（否则主线程卡住）。
func choose_move(_board_dict: Dictionary, _ko: int, ai: int = -1) -> int:
	if ai != -1:
		ai_color = ai
	push_error("[天工] 同步 choose_move 不支持；请走 choose_move_async")
	last_error = "sync-not-supported"
	return -1

## 主入口：一次前向 → 合法掩码 → 停手门 → argmax。
func choose_move_async(board_dict: Dictionary, ko: int, ai: int = -1) -> int:
	if ai != -1:
		ai_color = ai
	var t0 := Time.get_ticks_msec()
	var waited := 0
	var tree := Engine.get_main_loop() as SceneTree
	while not _ensure_net():
		if _closed or host == null or not is_instance_valid(host):
			return -1
		if waited >= int(wait_board_s * 1000.0):
			_fail("等了 %.0f 秒仍没有盘面拓扑：adjacency=%d，tiles=%d" % [
				wait_board_s, _host_adj_size(), _host_tiles_size()])
			return -1
		if tree != null:
			await tree.create_timer(0.10).timeout
		else:
			OS.delay_msec(100)
		waited += 100
	if _closed:
		return -1
	# ① 特征（2~3 ms，主线程即可）
	var fb: Dictionary = _tk.build(board_dict, ai_color, ko, komi, _ply_of(board_dict))
	var X: PackedFloat32Array = fb["X"]
	var G: PackedFloat32Array = fb["G"]
	# ③ 前向放线程里（不能占主线程）；不 await host（场景可能已释放）
	_job_result = {}
	_job = WorkerThreadPool.add_task(_run_forward.bind(X, G), false, "tgn-forward")
	while not _closed and not WorkerThreadPool.is_task_completed(_job):
		if tree != null:
			await tree.process_frame
		else:
			OS.delay_msec(4)
	if _job != -1:
		WorkerThreadPool.wait_for_task_completion(_job)
		_job = -1
	if _closed:
		return -1
	if _job_result.is_empty():
		_fail("前向没有返回结果")
		return -1
	var logits: PackedFloat32Array = _job_result["logits"]
	last_value = float(_job_result["value"])
	# ④ 合法掩码 + 停手门
	var legal: PackedInt32Array = fb["legal"]
	var empties := 0
	for i in n:
		if int(board_dict.get(i, 0)) == 0:
			empties += 1
	var pass_ok: bool = empties <= maxi(pass_floor, int(pass_frac * float(n))) or legal.size() == 0
	var best := -1
	var best_v := -1.0e30
	var eye_best := -1
	var eye_best_v := -1.0e30
	var eye_skipped := 0
	var ranked: Array = []
	for v in legal:
		if not _is_playable(v):
			continue
		# 自填单点眼：训练后仍有约 10% 的机会率，规则层再兜一道。
		# 只在还有别的合法着法时跳过；若全盘只剩眼位（且停手门未开），退回最佳眼位。
		if _is_own_eye(v, ai_color, board_dict):
			eye_skipped += 1
			if logits[v] > eye_best_v:
				eye_best_v = logits[v]
				eye_best = v
			continue
		if logits[v] > best_v:
			best_v = logits[v]
			best = v
		ranked.append([float(logits[v]), int(v)])
	if best < 0 and not pass_ok and eye_best >= 0:
		best = eye_best
		best_v = eye_best_v
		ranked.append([float(eye_best_v), int(eye_best)])
	if pass_ok and logits[n] > best_v:
		best = -1
	ranked.sort_custom(func(a, b): return a[0] > b[0])
	last_top = ranked.slice(0, 3)
	last_ms = float(Time.get_ticks_msec() - t0)
	if not quiet and eye_skipped > 0:
		print("[天工] 跳过 %d 个自填眼位" % eye_skipped)
	if not quiet:
		print("[天工] 第 %d 手：%s（%.0f ms，价值 %.3f，前三个 %s）" % [
			_ply_of(board_dict), "停手" if best < 0 else ("t%d" % best), last_ms, last_value, str(last_top)])
	if best < 0 and not pass_ok:
		_fail("有 %d 个空点但全被规则裁掉（这是缺陷，不是停手）" % empties)
		return -1
	return int(best)

func _run_forward(X: PackedFloat32Array, G: PackedFloat32Array) -> void:
	_job_result = _net.forward(X, G)

## 规则裁决（空点/劫/自杀/超级劫由游戏侧决定）。取不到就按"可下"处理，
## 最终仍由 `place_stone()` 兜底 —— 但下面这层能避免网络把访问量花在禁着上。
func _is_playable(v: int) -> bool:
	if host == null or not is_instance_valid(host):
		return true
	if host.has_method("can_place_at") and not bool(host.can_place_at(v, ai_color)):
		return false
	var rk = host.get("_rk")
	if rk != null and rk.has_method("_superko_blocks") and bool(rk._superko_blocks(v, ai_color)):
		return false
	return true

## 单点眼：空点的所有共边邻居都是己方子（与 `ai_engine_liushui.gd::_is_own_eye` 同口径）。
## 这是「四邻皆己色」的保守判据，宁可多跳过一个自家实空点，也不白填真眼。
func _is_own_eye(v: int, color: int, board_dict: Dictionary) -> bool:
	if v < 0 or v >= adj.size():
		return false
	var nb = adj[v]
	if nb == null or nb.size() == 0:
		return false
	for u in nb:
		if int(board_dict.get(int(u), 0)) != color:
			return false
	return true

func _ply_of(board_dict: Dictionary) -> int:
	var stones := 0
	for k in board_dict.keys():
		if int(board_dict[k]) != 0:
			stones += 1
	return stones

var _alerted: bool = false

## 失败必须**让人看见**。写在控制台里的错误在编辑器里等于没有 ——
## 玩家看到的只是"轮到它就不下棋"。所以第一次失败弹一个系统对话框，写明原因。
func _host_adj_size() -> int:
	if host == null or not is_instance_valid(host):
		return -1
	var a = host.get("adjacency")
	return 0 if a == null else (a as Array).size()

func _host_tiles_size() -> int:
	if host == null or not is_instance_valid(host):
		return -1
	var t = host.get("tiles")
	return 0 if t == null else (t as Array).size()

func _fail(msg: String) -> void:
	last_error = msg
	push_error("[天工] " + msg)
	if not _alerted:
		_alerted = true
		OS.alert("天工（TGN）无法出招\n\n%s" % msg, "天工引擎报错")
