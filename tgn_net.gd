class_name TGNNet
extends RefCounted

## ============================================================================
## TGN（Tile Graph Net）的**纯 GDScript 前向**（2026-12-01）
## ============================================================================
##
## 【为什么不用 Python 了】用户口令：「这次不起 python 直接用 GDScript」。
##   之前那版把前向放在本机 Python 服务里（`bohrium/tilego2/tgn_server.py`），
##   好处是训练/评估/对局共用一个实现，坏处是"选一档 AI 还要先有外部进程"这件事
##   在实战里反复咬人。现在前向搬进引擎进程，代价是速度（见下），收益是**不再有外部依赖**。
##
## 【速度这笔账（本机实测，不是估算）】
##   GDScript 稠密乘加约 **14.9 M/s**（`_bench_gd.gd`：170×96×96 用时 105 ms）。
##   整网一次前向约 **82 M 乘加** ⇒ 单线程 ~5.5 s。多线程可压到 0.4~0.7 s。
##   **2026-12-14 起优先走 ONNX Runtime 原生后端**（`res://ai/tgn.onnx` +
##   `addons/tgn_native`，C++ GDExtension）：同一盘面实测 **2~4 ms/次**，
##   是 GDScript 的 ~1000 倍；原生后端缺失时自动回退本文件 GDScript 实现。
##   ONNX 的拓扑输入是动态的（adj/nb/dist 按当前 n 传入），170 与 360 点共用同一份模型。
##   因此每手一次前向不再是瓶颈，32 sims 搜索约 80 ms，已可讨论游戏内搜索。
##
## 【与训练侧的一致性（唯一真源）】
##   权重由 `bohrium/tilego2/_export_tgn_for_gd.py` 从 `tgn_penrose_m.pt` 导出成
##   `res://ai/tgn_weights.bin`（float32 小端，89 个张量顺序拼接）+ `tgn_weights.json`（索引）。
##   **对拍判据**：`bohrium/tilego2/_tgn_gate.gd` 用同一批 6 个局面，要求
##   ① 特征 X/G 与 Python 版逐项一致（1e-4）；② logits/value/own 与 PyTorch 一致（1e-3）。
##   没有这条对拍，任何"能下棋"都不算数 —— 结构错一处，输出会静默退化成一盘乱下。
##
## 【数值约定（必须与 PyTorch 对齐）】
##   · LayerNorm：`(x-mean)/sqrt(var+1e-5)`，var 为**有偏**方差（`nn.LayerNorm` 的口径）；
##   · GELU：**精确式** `0.5x(1+erf(x/√2))`（PyTorch `nn.GELU()` 默认不是 tanh 近似，
##     两者最大差 ~3e-3，超过本文允许的 1e-3 判据 ⇒ 必须用 erf，下面的多项式近似精度 1e-7）；
##   · softmax：先减最大值，再 exp、归一；被屏蔽项置 -1e9；
##   · 权重布局：`nn.Linear.weight` 是 (out, in) 行主序 ⇒ `y[o] = Σ_i x[i]·W[o·in+i]`。

const D := 96
const F_IN := 28
const G_IN := 7
const FFN := 192
const N_HEADS := 4
const HD := D / N_HEADS          # 24
const N_GH := 2                  # 全图注意力头数（max(2, heads//2)）
const GHD := D / N_GH            # 48
const N_BINS := 13
const LN_EPS := 1e-5

var n: int = 0
var deg_max: int = 0
var n_local: int = 5
var n_global: int = 1

var _blob := PackedFloat32Array()
var _idx := {}
var meta := {}

# 拓扑（与盘绑定，换盘重建）
var adj_pad := PackedInt32Array()      # n*deg_max
var nb_mask := PackedByteArray()       # n*deg_max（1 = 真邻居）
var dist_bin := PackedInt32Array()     # n*n

# 张量缓存（一次性从 _blob 切片）
var _T := {}

# ---- 原生推理后端（ONNX Runtime + GDExtension）----
# GDScript 前向单线程约 5.5 s；ORT 在 0.47M 网络上通常到毫秒级。
# 后端缺失/模型缺失/形状不符时自动回退到 GDScript，不影响无扩展环境。
var _native = null
var native_enabled := true
var native_threads := 0
var last_backend := "gdscript"

func _try_native() -> void:
	_native = null
	if not native_enabled:
		return
	if not ClassDB.class_exists("TGNBackend"):
		return
	if not FileAccess.file_exists("res://ai/tgn.onnx"):
		return
	var obj = ClassDB.instantiate("TGNBackend")
	if obj == null:
		return
	var nt := native_threads
	if nt <= 0:
		nt = maxi(1, mini(OS.get_processor_count() - 2, 8))
	if bool(obj.load_model(ProjectSettings.globalize_path("res://ai/tgn.onnx"), nt)):
		_native = obj
		last_backend = "onnxruntime"
		print("[TGNNet] 原生后端就绪：ONNX Runtime，线程 %d" % nt)
	else:
		push_warning("[TGNNet] 原生后端装载失败，回退 GDScript：%s" % str(obj.get_last_error()))

func load_weights(bin_path: String, json_path: String) -> bool:
	var f := FileAccess.open(bin_path, FileAccess.READ)
	if f == null:
		push_error("[TGNNet] 读不到权重 %s" % bin_path)
		return false
	var raw := f.get_buffer(f.get_length())
	f.close()
	_blob = raw.to_float32_array()
	var jf := FileAccess.open(json_path, FileAccess.READ)
	if jf == null:
		push_error("[TGNNet] 读不到索引 %s" % json_path)
		return false
	var j = JSON.parse_string(jf.get_as_text())
	jf.close()
	if typeof(j) != TYPE_DICTIONARY:
		push_error("[TGNNet] 权重索引不是 JSON 字典")
		return false
	meta = j.get("meta", {})
	n_local = int(meta.get("local_layers", 5))
	n_global = int(meta.get("global_layers", 1))
	_idx = j.get("index", {})
	_T.clear()
	for k in _idx.keys():
		var e: Dictionary = _idx[k]
		var off := int(e["offset"])
		var cnt := int(e["n"])
		_T[k] = _blob.slice(off, off + cnt)
	_try_native()
	return true

## 绑定盘面拓扑（`adj_pad`/`nb_mask`/`dist_bin` 由引擎算好传进来）。
func set_topology(p_adj_pad: PackedInt32Array, p_nb_mask: PackedByteArray,
		p_dist_bin: PackedInt32Array, p_n: int, p_deg_max: int) -> void:
	adj_pad = p_adj_pad
	nb_mask = p_nb_mask
	dist_bin = p_dist_bin
	n = p_n
	deg_max = p_deg_max
	if n <= 0:
		return
	if _native != null:
		# ONNX 的拓扑输入是动态的（x/adj/nb/dist 都按当前 n 传入）；
		# 170 点与 360 点共用同一份模型，不再因换盘退回 GDScript。
		var ok_top: bool = bool(_native.set_topology(adj_pad, nb_mask, dist_bin, n, deg_max))
		if not ok_top:
			push_warning("[TGNNet] 原生拓扑绑定失败，回退 GDScript：%s" % str(_native.get_last_error()))
			_native = null
			last_backend = "gdscript"

# ---------------------------------------------------------------- 基础算子
## 多线程配置：`threads<=1` 或不划算时走单线程原路（数值完全一致，只影响耗时）。
## 为什么能这么切：矩阵乘的**行彼此独立**，且每行内部循环次序不变 ⇒ 逐位相同，
## 不会因为并发引入浮点求和次序差异（这一点由 `_tgn_gate.tscn` 的对拍守着）。
var threads: int = 1
## 单线程工作量阈值（乘加次数）：低于它开线程的开销比算的还多。
const MM_MT_MIN := 40000
var _mm_x := PackedFloat32Array()
var _mm_w := PackedFloat32Array()
var _mm_b := PackedFloat32Array()
var _mm_out: Array = []          # ★ 用 Array 承受并发写：Array 是引用类型、槽位是 Variant，
                                 #   不会像 Packed 数组那样因写时复制把写入落到副本上（那样是静默错）
var _mm_in := 0
var _mm_outf := 0

## y[o] = Σ_i x[i]·W[o·in+i] + b[o]，行主序；`rows` 个输出行，每行 `in_f` 个输入。
func _linear_x(x: PackedFloat32Array, w: PackedFloat32Array, b: PackedFloat32Array,
		rows: int, in_f: int, out_f: int) -> PackedFloat32Array:
	if threads > 1 and rows >= threads and rows * in_f * out_f >= MM_MT_MIN:
		return _linear_mt(x, w, b, rows, in_f, out_f)
	return _linear_st(x, w, b, rows, in_f, out_f)

func _linear_mt(x: PackedFloat32Array, w: PackedFloat32Array, b: PackedFloat32Array,
		rows: int, in_f: int, out_f: int) -> PackedFloat32Array:
	_mm_x = x
	_mm_w = w
	_mm_b = b
	_mm_in = in_f
	_mm_outf = out_f
	_mm_out.resize(rows * out_f)
	var gid := WorkerThreadPool.add_group_task(_mm_rows, rows, threads, true, "tgn-mm")
	WorkerThreadPool.wait_for_group_task_completion(gid)
	var y := PackedFloat32Array()
	y.resize(rows * out_f)
	for i in y.size():
		y[i] = _mm_out[i]
	return y

func _mm_rows(r: int) -> void:
	var x := _mm_x
	var w := _mm_w
	var bl := _mm_b
	var in_f := _mm_in
	var out_f := _mm_outf
	var xb := r * in_f
	var yb := r * out_f
	for o in out_f:
		var wb := o * in_f
		var s := bl[o]
		var i := 0
		while i + 3 < in_f:
			s += x[xb + i] * w[wb + i]
			s += x[xb + i + 1] * w[wb + i + 1]
			s += x[xb + i + 2] * w[wb + i + 2]
			s += x[xb + i + 3] * w[wb + i + 3]
			i += 4
		while i < in_f:
			s += x[xb + i] * w[wb + i]
			i += 1
		_mm_out[yb + o] = s

func _linear_st(x: PackedFloat32Array, w: PackedFloat32Array, b: PackedFloat32Array,
		rows: int, in_f: int, out_f: int) -> PackedFloat32Array:
	var y := PackedFloat32Array()
	y.resize(rows * out_f)
	var wl := w
	var bl := b
	for r in rows:
		var xb := r * in_f
		var yb := r * out_f
		for o in out_f:
			var wb := o * in_f
			var s := bl[o]
			var i := 0
			while i + 3 < in_f:
				s += x[xb + i] * wl[wb + i]
				s += x[xb + i + 1] * wl[wb + i + 1]
				s += x[xb + i + 2] * wl[wb + i + 2]
				s += x[xb + i + 3] * wl[wb + i + 3]
				i += 4
			while i < in_f:
				s += x[xb + i] * wl[wb + i]
				i += 1
			y[yb + o] = s
	return y

## 逐行 LayerNorm（原地返回新数组）
func _ln(x: PackedFloat32Array, g: PackedFloat32Array, b: PackedFloat32Array, rows: int) -> PackedFloat32Array:
	var y := PackedFloat32Array()
	y.resize(rows * D)
	for r in rows:
		var base := r * D
		var s := 0.0
		for c in D:
			s += x[base + c]
		var m := s / float(D)
		var v := 0.0
		for c in D:
			var dv := x[base + c] - m
			v += dv * dv
		v = v / float(D)
		var inv := 1.0 / sqrt(v + LN_EPS)
		for c in D:
			y[base + c] = (x[base + c] - m) * inv * g[c] + b[c]
	return y

## 精确 GELU：0.5x(1+erf(x/√2))。erf 用 Abramowitz–Stegun 7.1.26（|误差| < 1.5e-7）。
func _gelu(x: PackedFloat32Array) -> PackedFloat32Array:
	var y := PackedFloat32Array()
	y.resize(x.size())
	var inv_sqrt2 := 1.0 / sqrt(2.0)
	for i in x.size():
		var v := x[i]
		y[i] = 0.5 * v * (1.0 + _erf(v * inv_sqrt2))
	return y

func _erf(x: float) -> float:
	var s := signf(x)
	var a := absf(x)
	if a > 4.0:
		return s
	var t := 1.0 / (1.0 + 0.3275911 * a)
	var y := 1.0 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t
		+ 0.254829592) * t * exp(-a * a)
	return s * y

# ---------------------------------------------------------------- 前向
## x: [n*F_IN]，g: [G_IN]。返回 {logits: [n+1], value: float, own: [n]}
func forward(x: PackedFloat32Array, g: PackedFloat32Array) -> Dictionary:
	if _native != null:
		var nr = _native.forward(x, g)
		if not nr.has("error"):
			last_backend = "onnxruntime"
			last_usec = int(float(nr["ms"]) * 1000.0)
			var nv = nr["value"]
			return {"logits": nr["logits"], "value": float(nv[0]), "own": nr["own"]}
		push_warning("[TGNNet] 原生前向失败，回退 GDScript：%s" % str(nr["error"]))
		_native = null
		last_backend = "gdscript"
	var t_start := Time.get_ticks_usec()
	# h = inp(x) + ginp(g)
	var h := _linear_x(x, _T["inp.weight"], _T["inp.bias"], n, F_IN, D)
	var hg := _linear_x(g, _T["ginp.weight"], _T["ginp.bias"], 1, G_IN, D)
	for i in n:
		var base := i * D
		for c in D:
			h[base + c] += hg[c]
	for li in n_local:
		h = _local_block(h, li)
	for gi in n_global:
		h = _global_block(h, gi)
	h = _ln(h, _T["norm.weight"], _T["norm.bias"], n)
	# pool = cat(mean, max) → 192
	var pool := PackedFloat32Array()
	pool.resize(2 * D)
	for c in D:
		var s := 0.0
		var mx := -1.0e30
		for i in n:
			var v := h[i * D + c]
			s += v
			if v > mx:
				mx = v
		pool[c] = s / float(n)
		pool[D + c] = mx
	# 策略头：逐点 logit
	var pol := _linear_x(h, _T["pol.weight"], _T["pol.bias"], n, D, 1)
	var logits := PackedFloat32Array()
	logits.resize(n + 1)
	for i in n:
		logits[i] = pol[i]
	logits[n] = _linear_x(pool, _T["pass_head.weight"], _T["pass_head.bias"], 1, 2 * D, 1)[0]
	# 价值头：tanh(val2(gelu(val1(pool))))
	var v1 := _linear_x(pool, _T["val1.weight"], _T["val1.bias"], 1, 2 * D, D)
	var v1g := _gelu(v1)
	var value := tanh(_linear_x(v1g, _T["val2.weight"], _T["val2.bias"], 1, D, 1)[0])
	# 归属头
	var own_l := _linear_x(h, _T["own.weight"], _T["own.bias"], n, D, 1)
	var own := PackedFloat32Array()
	own.resize(n)
	for i in n:
		own[i] = tanh(own_l[i])
	last_usec = Time.get_ticks_usec() - t_start
	return {"logits": logits, "value": value, "own": own}

var last_usec: int = 0

## 分阶段中间结果（仅对拍用；正常路径不调用）
func forward_stages(x: PackedFloat32Array, g: PackedFloat32Array) -> Dictionary:
	var st := {}
	var h := _linear_x(x, _T["inp.weight"], _T["inp.bias"], n, F_IN, D)
	var hg := _linear_x(g, _T["ginp.weight"], _T["ginp.bias"], 1, G_IN, D)
	for i in n:
		for c in D:
			h[i * D + c] += hg[c]
	st["h0"] = h.duplicate()
	for li in n_local:
		h = _local_block(h, li)
		st["h%d" % (li + 1)] = h.duplicate()
	for gi in n_global:
		h = _global_block(h, gi)
		st["g%d" % (gi + 1)] = h.duplicate()
	h = _ln(h, _T["norm.weight"], _T["norm.bias"], n)
	st["norm"] = h.duplicate()
	var pool := PackedFloat32Array()
	pool.resize(2 * D)
	for c in D:
		var s := 0.0
		var mx := -1.0e30
		for i in n:
			var v := h[i * D + c]
			s += v
			if v > mx:
				mx = v
		pool[c] = s / float(n)
		pool[D + c] = mx
	st["pool"] = pool
	var pol := _linear_x(h, _T["pol.weight"], _T["pol.bias"], n, D, 1)
	st["pol"] = pol
	return st

## 局部邻域边注意力（每个点只在自己的邻居上 softmax；补位槽屏蔽）
func _local_block(h: PackedFloat32Array, li: int) -> PackedFloat32Array:
	var pre := "locals.%d." % li
	var y := _ln(h, _T[pre + "n1.weight"], _T[pre + "n1.bias"], n)
	var qkv := _linear_x(y, _T[pre + "qkv.weight"], _T[pre + "qkv.bias"], n, D, 3 * D)
	var out := PackedFloat32Array()
	out.resize(n * D)
	var at := PackedFloat32Array()
	at.resize(deg_max)
	var scale := 1.0 / sqrt(float(HD))
	for i in n:
		# ★ qkv 的**行步长是 3·D**（一行 288 个数：q|k|v 三段）。按 D 索引会让第 2 个点起读到上一行，
		#   症状是"h0 对、h1 差 35"这种只有进块之后才崩的错——本轮就是踩在这里。
		var qrow := i * 3 * D
		var dm := deg_max
		for hh in N_HEADS:
			var qo := qrow + hh * HD           # q 在 qkv 的第 0 段
			var mx := -1.0e30
			for j in dm:
				if nb_mask[i * deg_max + j] == 0:
					at[j] = -1.0e30
					continue
				var nb := adj_pad[i * deg_max + j]
				var kb := nb * 3 * D + D + hh * HD
				var s := 0.0
				var c := 0
				while c < HD:
					s += qkv[qo + c] * qkv[kb + c]
					c += 1
				s *= scale
				at[j] = s
				if s > mx:
					mx = s
			var tot := 0.0
			for j in dm:
				if at[j] > -1.0e29:
					var e := exp(at[j] - mx)
					at[j] = e
					tot += e
				else:
					at[j] = 0.0
			var inv := 1.0 / maxf(tot, 1.0e-30)
			var ob := i * D + hh * HD
			for c in HD:
				out[ob + c] = 0.0
			for j in dm:
				var a := at[j] * inv
				if a == 0.0:
					continue
				var nb2 := adj_pad[i * deg_max + j]
				var vb := nb2 * 3 * D + 2 * D + hh * HD     # v 在第 2 段
				for c in HD:
					out[ob + c] += a * qkv[vb + c]
	# h += o(out)
	var o1 := _linear_x(out, _T[pre + "o.weight"], _T[pre + "o.bias"], n, D, D)
	for i in n * D:
		h[i] += o1[i]
	# FFN
	var y2 := _ln(h, _T[pre + "n2.weight"], _T[pre + "n2.bias"], n)
	var f1 := _linear_x(y2, _T[pre + "f1.weight"], _T[pre + "f1.bias"], n, D, FFN)
	var f1g := _gelu(f1)
	var f2 := _linear_x(f1g, _T[pre + "f2.weight"], _T[pre + "f2.bias"], n, FFN, D)
	for i in n * D:
		h[i] += f2[i]
	return h

## 跳数偏置的全图注意力
func _global_block(h: PackedFloat32Array, gi: int) -> PackedFloat32Array:
	var pre := "globals.%d." % gi
	var y := _ln(h, _T[pre + "n1.weight"], _T[pre + "n1.bias"], n)
	var qkv := _linear_x(y, _T[pre + "qkv.weight"], _T[pre + "qkv.bias"], n, D, 3 * D)
	var hb: PackedFloat32Array = _T[pre + "hop_bias"]   # [N_GH * N_BINS]
	var out := PackedFloat32Array()
	out.resize(n * D)
	var at := PackedFloat32Array()
	at.resize(n)
	var scale := 1.0 / sqrt(float(GHD))
	for i in n:
		var qrow := i * 3 * D
		for hh in N_GH:
			var qo := qrow + hh * GHD
			var mx := -1.0e30
			for j in n:
				var kb := j * 3 * D + D + hh * GHD
				var s := 0.0
				var c := 0
				while c < GHD:
					s += qkv[qo + c] * qkv[kb + c]
					c += 1
				s = s * scale + hb[hh * N_BINS + dist_bin[i * n + j]]
				at[j] = s
				if s > mx:
					mx = s
			var tot := 0.0
			for j in n:
				var e := exp(at[j] - mx)
				at[j] = e
				tot += e
			var inv := 1.0 / maxf(tot, 1.0e-30)
			var ob := i * D + hh * GHD
			for c in GHD:
				out[ob + c] = 0.0
			for j in n:
				var a := at[j] * inv
				var vb := j * 3 * D + 2 * D + hh * GHD
				for c in GHD:
					out[ob + c] += a * qkv[vb + c]
	var o1 := _linear_x(out, _T[pre + "o.weight"], _T[pre + "o.bias"], n, D, D)
	for i in n * D:
		h[i] += o1[i]
	var y2 := _ln(h, _T[pre + "n2.weight"], _T[pre + "n2.bias"], n)
	var f1 := _linear_x(y2, _T[pre + "f1.weight"], _T[pre + "f1.bias"], n, D, FFN)
	var f1g := _gelu(f1)
	var f2 := _linear_x(f1g, _T[pre + "f2.weight"], _T[pre + "f2.bias"], n, FFN, D)
	for i in n * D:
		h[i] += f2[i]
	return h
