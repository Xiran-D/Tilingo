class_name BoardPanel
extends RefCounted

## ═══════════════════════════════════════════════════════════════════════════
## 棋盘「盘」—— 托住棋盘的实体托盘：**几何 + 画法的唯一实现**
## ═══════════════════════════════════════════════════════════════════════════
##
## 用户 2026-10-20 两条口令：
##   ·「给棋盘一个"盘"的效果（图与面共用），记得采用主题色」
##   ·「别忘了同步设置页预览效果」
##
## 为什么要收成一份实现：设置页预览存在的意义就是"**所见即对局所得**"。
## 它跟对局盘各写一套画法，迟早长歪（本工程"两处同口径、只改一处"的坑踩过多次）。
##
## ★ 但**参数不共用**：两个盘尺度差一个数量级（对局盘整宽 ~660px，预览盘只有 ~260px）。
##   直接用绝对像素会把预览的格子吃掉一半 ⇒ pad / 厚度 / 线宽一律由调用方按自己的尺度算好传进来。
## ★ 调用方只有两个：
##     `game.gd::_draw_board_panel()`      —— 对局盘（面模式 + 图模式共用同一个函数）
##     `menu.gd::PreviewBoard._draw()`     —— 设置页预览（五角星形小盘）


## ═══════════════════════════════════════════════════════════════════════════
## 「盘」的材质参数（2026-12-02 本轮：盘要有厚度之外的**立体感**）
## ═══════════════════════════════════════════════════════════════════════════
##
## 用户观察：「盘是一张平的大色块，压在纸上没有重量」。
## 补齐两件事 —— ① 盘**投在纸上的影子**；② 盘面的**内倒角**（受光的那一圈亮边）。
## ★ 这些是 RefCounted 静态工具（没有 Node），拿不到 `@export` ⇒ 数值收成具名常量，
##   运行期的"关/开 + 强弱"由调用方传 `shadow_gain` / `bevel_gain`（对局侧是 @export）。
## ★ 三层投影的 alpha 是**递减**的（0.10 / 0.07 / 0.05）：外扩越大离盘越远 ⇒ 越淡，
##   三层叠起来才有"影子边缘是软的"这个观感；同一个 alpha 叠三层会得到一块硬边灰斑。
const SHADOW_ALPHAS := [0.10, 0.07, 0.05]
## 每层的外扩步长 px（第 i 层外扩 `SHADOW_SPREAD_STEP × (i+1)` = 2 / 4 / 6）。
const SHADOW_SPREAD_STEP: float = 2.0
## 每层相对投影基线的额外下移 px（越外扩的影子越"沉"下去）。
const SHADOW_DROP_STEP: float = 2.0
## 投影基线 = `盘厚 × 它`：影子从"厚度再往下一点"起算，盘才像**坐在**纸上而不是浮着。
const SHADOW_LIFT: float = 0.8
## 投影色 = 盘面压暗这么多（用盘面派生而不是写死黑：深色主题的盘影不能比盘还亮）。
const SHADOW_DARKEN: float = 0.62
## 内倒角：盘面内缩多少 px（= 倒角宽度）。
const BEVEL_INSET: float = 3.0
## 内倒角：盘面提亮多少（1px 亮线，太亮会读成"描边"而不是"受光"）。
const BEVEL_LIGHTEN: float = 0.22
## 内倒角亮线的不透明度。
const BEVEL_ALPHA: float = 0.55


## 取「盘」的形状：所有顶点 → **凸包** → 沿法向外扩 `pad`（圆角转折）。
##
## ★ 为什么是凸包，而不是"把原多边形直接外扩"：
##   · 对局盘是车轮形密铺（六瓣），外边界在凹口处**不连成单环**；
##   · 预览盘是**五角星（凹多边形）**，直接外扩只会得到"描粗的星形"，不是托盘。
##   而"盘"在物理上就是**托在底下的容器** ⇒ 凸包把凹口填平，得到的才是盘。
## ★ `JOIN_ROUND`：两个盘的外缘全是尖角，硬转折看起来像"削出来的木片"。
## ★ 早退路径都给全了：点不足 3 个 / 凸包退化 ⇒ 返回空数组，`draw()` 会直接不画。
static func shape(points: PackedVector2Array, pad: float) -> PackedVector2Array:
	if points.size() < 3:
		return PackedVector2Array()
	var hull: PackedVector2Array = Geometry2D.convex_hull(points)
	if hull.size() < 3:
		return PackedVector2Array()
	if pad <= 0.5:
		return hull
	var grown: Array = Geometry2D.offset_polygon(hull, pad, Geometry2D.JOIN_ROUND)
	if grown.size() > 0 and (grown[0] as PackedVector2Array).size() >= 3:
		return grown[0]
	return hull


## 取「盘」的形状（**圆润版**）：凸包 → 外扩 `pad` → Chaikin 细分 `iters` 轮。
##
## ★ 为什么需要这一档（2026-11-08 用户报「爱因斯坦盘的裁切不规整」）：
##   爱因斯坦盘的选区是一堆瓦片拼出来的，顶点凸包只剩**十几段长短不一的直线**，
##   硬转折全在，画出来读成「一块被随手切开的多边形」，跟盘内细密的密铺肌理打架。
##   彭罗斯是圆窗、雪花/立方体是规则多边形 —— 它们的凸包本来就该是那样，不用碰。
## ★ 顺序不能倒：**先外扩、再平滑**。Chaikin 每轮把折线往内收（收敛到内切曲线），
##   先平滑再外扩会把最外的顶点切掉 ⇒ 边缘瓦片露到盘外（背景从缝里透出来）。
##   先外扩 `pad` 再平滑，内收量远小于 `pad`（实测 2 轮 ≈ 4px < 13）⇒ 盘边恒在瓦片之外。
static func shape_round(points: PackedVector2Array, pad: float, iters: int = 2) -> PackedVector2Array:
	var poly: PackedVector2Array = shape(points, pad)
	if poly.size() < 3 or iters <= 0:
		return poly
	for _i in iters:
		poly = _chaikin(poly)
	return poly


## 取「盘」的形状（**贴合棋盘真实外轮廓**版）：给一条已经算好的闭合环，沿法向外扩 `pad`。
##
## ★ 为什么不走凸包（用户 2026-11-08 报的「裁切不规整」就是这条）：
##   凸包会把选区边缘的**凹口填平**成一大片没有格子的实心底色 —— 帽子的选区边缘本来就
##   凹凸错落，填完之后左上角能出现 2 格深的空白块，读起来像"棋盘被谁切了一刀"。
##   贴合版让盘边沿真实边界走，凹口保留 ⇒ 盘与棋盘是同一个形状，只是外面多一圈 pad。
## ★ `offset_polygon` 对凹多边形可能返回多块（凹口的角被圆化时可能断开）⇒ 取面积最大的一块。
static func shape_from_ring(ring: PackedVector2Array, pad: float, iters: int = 1) -> PackedVector2Array:
	if ring.size() < 3:
		return PackedVector2Array()
	var grown: Array = Geometry2D.offset_polygon(ring, pad, Geometry2D.JOIN_ROUND)
	var best: PackedVector2Array = _largest(grown)
	if best.size() < 3:
		best = ring
	for _i in iters:
		best = _chaikin(best)
	return best


## 取 `offset_polygon()` 结果里**面积最大的一块**（凹多边形的凹口被圆化时可能断成几块）。
## ★ 内缩/外扩两个方向都要用它：拿错块就会画出"半块盘"。
static func _largest(polys: Array) -> PackedVector2Array:
	var best := PackedVector2Array()
	var best_area := -1.0
	for g in polys:
		var poly: PackedVector2Array = g
		if poly.size() < 3:
			continue
		var a: float = absf(_poly_area(poly))
		if a > best_area:
			best_area = a
			best = poly
	return best


## 多边形有向面积的绝对值（鞋带公式；`shape_from_ring()` 挑最大块用）。
static func _poly_area(poly: PackedVector2Array) -> float:
	var a := 0.0
	var n: int = poly.size()
	for i in n:
		a += poly[i].cross(poly[(i + 1) % n])
	return a * 0.5


## Chaikin 角切割：每段取 1/4、3/4 两点（闭合折线首尾相连）。
## 新点**逐点落在原折线上的段内** ⇒ 曲线恒在原多边形内侧、且逐轮收敛到二次 B 样条，
## 不会像 Catmull-Rom 那样在尖角处往外鼓出（鼓出就会盖住相邻瓦片）。
static func _chaikin(pts: PackedVector2Array) -> PackedVector2Array:
	var n: int = pts.size()
	if n < 3:
		return pts
	var out := PackedVector2Array()
	for i in n:
		var a: Vector2 = pts[i]
		var b: Vector2 = pts[(i + 1) % n]
		out.push_back(a.lerp(b, 0.25))
		out.push_back(a.lerp(b, 0.75))
	return out


## 「盘投在纸上的影子」的**几何**：逐层外扩 + 逐层下移的闭合多边形数组。
##
## ★ 只吐**几何**，颜色留给 `draw()` 按当时的 `face` 现算 —— 于是调用方可以安全缓存
##   （换主题 / 改 `board_panel_tint` 都不必重建缓存）。
## ★ 拿不到层时**保留占位**（推一个空数组）而不是跳过：跳过了第 i 层就会让第 i+1 层
##   顶到 `SHADOW_ALPHAS[i]` 的位置上，外扩越大反而越深 —— 影子会读成"两圈硬边"。
static func shadow_shapes(poly: PackedVector2Array, thickness: float) -> Array:
	var out: Array = []
	if poly.size() < 3:
		return out
	for i in SHADOW_ALPHAS.size():
		var spread: float = SHADOW_SPREAD_STEP * float(i + 1)
		var grown: PackedVector2Array = _largest(
				Geometry2D.offset_polygon(poly, spread, Geometry2D.JOIN_ROUND))
		if grown.size() < 3:
			out.push_back(PackedVector2Array())
			continue
		var drop: float = thickness * SHADOW_LIFT + SHADOW_DROP_STEP * float(i + 1)
		var shifted := PackedVector2Array()
		for p in grown:
			shifted.push_back(p + Vector2(0.0, drop))
		out.push_back(shifted)
	return out


## 「盘面内倒角」的**几何**：盘面内缩 `BEVEL_INSET` 后的**闭合**环（首点补在末尾）。
## ★ `draw_polyline` 不会自己闭合 ⇒ 不补首点会缺最后一段，倒角在那一处断成豁口。
static func bevel_ring(poly: PackedVector2Array) -> PackedVector2Array:
	if poly.size() < 3:
		return PackedVector2Array()
	var ring: PackedVector2Array = _largest(
			Geometry2D.offset_polygon(poly, -BEVEL_INSET, Geometry2D.JOIN_ROUND))
	if ring.size() < 3:
		return PackedVector2Array()
	ring.push_back(ring[0])
	return ring


## 画这块盘。五段，**顺序不能换**：
##   ① **投影** —— 「盘坐在纸上有影子」。`layers` 层外扩 + 逐层下移的深色多边形
##      （外扩越大越淡 ⇒ 读作"盘与纸之间那层空气"）。必须画在厚度之前：
##      影子是压在盘底下的，画在后面就成了盖在盘面上的一块脏斑。
##   ② **厚度** —— 整块下移 `thickness`，用 `face.darkened(0.38)` 铺一层。
##      凸多边形下移后只有**下侧**露出这一条，上方被盘面自己盖住 ⇒ 不需要任何裁剪，
##      这就是 2.5D 板的标准画法（本工程 `_block_side_walls()` 同一个思路）。
##   ③ **盘面** —— 颜色由调用方给（对局盘 = 主题棋盘色 × `board_panel_tint`）。
##   ④ **内沿受光** —— 盘面内缩 `BEVEL_INSET` 画 1px 提亮折线，读作托盘的**内倒角**
##      （没有它，盘面是一整块平涂，厚度那条只剩"下面多一条深边"）。
##   ⑤ **外轮廓** —— 让盘边"收得住"：没有它，深色棋子压在木色盘上会显得没有边界。
##
## ★ 传 `ci`：`draw_*` 系列必须落在**一个正在 `_draw()` 的 CanvasItem 实例**上，
##   静态工具自己没法画。调用方一律传 `self`。
## ★ `poly` 必须闭合吗？不用 —— 这里自己补首点成环（`draw_polyline` 不会自动闭合）。
## ★★ `shadow` / `bevel` 是**预热口**：① ④ 两段的几何都要跑 `Geometry2D.offset_polygon`，
##   而 `_draw()` 每帧都跑 ⇒ 对局盘（`_panel_poly` 平滑后可达数百点）不能每帧重算。
##   调用方有缓存就走这里传进来（`game.gd::_rebuild_panel_derived()`）；
##   传空（默认）时下面就地算 —— 小盘（设置页预览那种十几个点）代价可忽略。
##   ⚠️ 缓存的只有**几何**，颜色在这里按 `face` 现算 ⇒ 换主题/改 `board_panel_tint`
##     不需要重建缓存（否则换一次主题盘边颜色会过期，是"两处同口径只改一处"的经典坏法）。
## ★ `shadow_gain` / `bevel_gain` 是**运行期旋钮**（0 = 关掉那一段，回到旧的三段画法）。
static func draw(ci: CanvasItem, poly: PackedVector2Array, face: Color,
		thickness: float, edge: Color, edge_w: float,
		shadow: Array = [], bevel: PackedVector2Array = PackedVector2Array(),
		shadow_gain: float = 1.0, bevel_gain: float = 1.0) -> void:
	if poly.size() < 3:
		return
	# ① 投影
	if shadow_gain > 0.001:
		var layers: Array = shadow
		if layers.is_empty():
			layers = shadow_shapes(poly, thickness)
		var shadow_col: Color = face.darkened(SHADOW_DARKEN)
		for i in layers.size():
			var layer: PackedVector2Array = layers[i]
			if layer.size() < 3:
				continue      # 该层 offset 拿不到（退化形状）⇒ 跳过，不影响其它层
			var sc: Color = shadow_col
			sc.a = float(SHADOW_ALPHAS[mini(i, SHADOW_ALPHAS.size() - 1)]) * shadow_gain
			ci.draw_colored_polygon(layer, sc)
	# ② 厚度
	if thickness > 0.5:
		var low := PackedVector2Array()
		for p in poly:
			low.push_back(p + Vector2(0.0, thickness))
		ci.draw_colored_polygon(low, face.darkened(0.38))
	# ③ 盘面
	ci.draw_colored_polygon(poly, face)
	# ④ 内沿受光（内倒角）
	if bevel_gain > 0.001:
		var ring_bevel: PackedVector2Array = bevel
		if ring_bevel.size() < 3:
			ring_bevel = bevel_ring(poly)
		if ring_bevel.size() >= 3:
			var bl: Color = face.lightened(BEVEL_LIGHTEN)
			bl.a = BEVEL_ALPHA * bevel_gain
			ci.draw_polyline(ring_bevel, bl, 1.0, true)
	# ⑤ 外轮廓
	var ring := poly.duplicate()
	ring.push_back(poly[0])
	ci.draw_polyline(ring, edge, maxf(edge_w, 1.0), true)


## 画一颗**圆棋子**（立体球面：受光 + 边缘压暗 + 高光）—— 图模式下**对局盘与设置页预览共用**的唯一实现。
##
## ★ 2026-12-19 用户口令「你做的圆形棋子还挺好看，把它做成纹路-圆的棋子吧」：
##   原先是「平涂圆 + 同色压暗描边」，现改成商店贴图那套**立体圆子** ——
##   左上受光的球面明暗、边缘压暗、左上椭圆高光（暗子另带右下柔反光；亮子不加）。
##   受光参数真源 = `GameConfig.round_stone_*`，逐项对齐 `store_art.py::stone_sprite`。
## ★ 为什么走**贴图**而不是 `draw_circle/draw_arc` 叠层：球面明暗是逐像素的（法线·光向），
##   矢量叠层的色带在亮底（白子）上会露成同心圆；贴图一色一张、只生成一次，之后
##   `draw_texture_rect` 一算完事。半径任意缩放（领地小圆点 / 悬浮预览 / 卡片小图同一张）。
## ★ 透明/渐隐：贴图自带抗锯齿 alpha，棋子 alpha 由 modulate 透传 ⇒ 提子渐隐不留空壳。
## ★ 与 `_draw_cell()`（面模式：整块菱形染色 + 轮廓）是两套并列的画法，
##   由调用方那一侧分叉 —— 本函数只管"一颗圆棋子长什么样"，不管谁该画。
static var _round_stone_tex_cache: Dictionary = {}

## 改完 `GameConfig.round_stone_*` 后调用；否则仍画缓存里的旧贴图。
static func round_stone_clear_cache() -> void:
	_round_stone_tex_cache.clear()

static func round_stone(ci: CanvasItem, center: Vector2, col: Color, r: float) -> void:
	if r <= 0.5:
		return
	var tex: Texture2D = _round_stone_texture(col)
	ci.draw_texture_rect(tex, Rect2(center.x - r, center.y - r, r * 2.0, r * 2.0), false,
		Color(1.0, 1.0, 1.0, col.a))

## 读一个 `GameConfig.round_stone_*` 参数。
## ★ 为什么不能直接写 `GameConfig.xxx`：BoardPanel 全是 static 函数，GDScript 的静态上下文
##   解析不到 autoload 名（实测 Compile Error: Identifier not found: GameConfig）⇒ 只能经
##   场景树取节点。只在生成贴图时读一次（不在每帧路径上），所以开销无所谓。
static func _rs_param(key: String, fallback: Variant) -> Variant:
	var ml: MainLoop = Engine.get_main_loop()
	if ml is SceneTree:
		var root: Window = (ml as SceneTree).root
		if root != null:
			var cfg: Node = root.get_node_or_null("GameConfig")
			if cfg != null:
				var v: Variant = cfg.get("round_stone_" + key)
				if v != null:
					return v
	return fallback

## 按棋子色生成（并缓存）一张球面圆棋子贴图：像素圆心居中、半径 = n/2 - 1（留 1px 抗锯齿边）。
## ★ 每条公式都照 `store_art.py::stone_sprite`：
##   z = √(1-d²)（半球法线）、nd = max(0, n·l)（漫反射）、val = amb + (1-amb)·nd、
##   边缘压暗从 0.80 起线性到 0.38、高光 exp(-((dx-cx)/sx)² - ((dy-cy)/sy)²)。
##   亮/暗按 `col` 亮度分档（不是按黑白语义：霓虹主题的「黑子」可能是荧光亮色）。
static func _round_stone_texture(col: Color) -> Texture2D:
	var key: int = (roundi(col.r * 255.0) << 16) | (roundi(col.g * 255.0) << 8) | roundi(col.b * 255.0)
	if _round_stone_tex_cache.has(key):
		return _round_stone_tex_cache[key] as Texture2D
	var n: int = clampi(int(_rs_param("tex_size", 256)), 32, 512)
	var img: Image = Image.create(n, n, false, Image.FORMAT_RGBA8)
	var c: float = float(n) * 0.5 - 0.5
	var rr: float = float(n) * 0.5 - 1.0
	var light: Vector2 = _rs_param("light", Vector2(-0.45, -0.55))
	var lx: float = light.x
	var ly: float = light.y
	var lz: float = float(_rs_param("light_z", 0.70))
	var ll: float = maxf(sqrt(lx * lx + ly * ly + lz * lz), 0.0001)
	lx /= ll
	ly /= ll
	lz /= ll
	var bright: bool = col.get_luminance() > float(_rs_param("luma_split", 0.50))
	var amb: float = float(_rs_param("ambient_light" if bright else "ambient_dark", 0.62 if bright else 0.50))
	var edge_start: float = clampf(float(_rs_param("edge_start", 0.80)), 0.0, 0.99)
	var edge_span: float = maxf(1.0 - edge_start, 0.0001)
	var edge_k: float = float(_rs_param("edge_darken", 0.38))
	var spec_off: Vector2 = _rs_param("spec_offset", Vector2(-0.36, -0.40))
	var spec_rad: Vector2 = _rs_param("spec_radius", Vector2(0.24, 0.20))
	var scx: float = spec_off.x
	var scy: float = spec_off.y
	var srx: float = maxf(spec_rad.x, 0.001)
	var sry: float = maxf(spec_rad.y, 0.001)
	var spec_a: float = float(_rs_param("spec_light" if bright else "spec_dark", 0.216 if bright else 0.451))
	var glow_off: Vector2 = _rs_param("glow_offset", Vector2(0.30, 0.34))
	var gcx: float = glow_off.x
	var gcy: float = glow_off.y
	var gr: float = maxf(float(_rs_param("glow_radius", 0.30)), 0.001)
	var glow_a: float = 0.0 if bright else float(_rs_param("glow_dark", 0.047))
	for py in n:
		var dy: float = (float(py) - c) / rr
		for px in n:
			var dx: float = (float(px) - c) / rr
			var d2: float = dx * dx + dy * dy
			if d2 >= 1.0:
				continue      # 圆外保持透明（`Image.create` 初始就是透明黑）
			var d: float = sqrt(d2)
			var z: float = sqrt(1.0 - d2)
			var nd: float = maxf(dx * lx + dy * ly + z * lz, 0.0)
			var val: float = amb + (1.0 - amb) * nd
			var es: float = 1.0 - edge_k * clampf((d - edge_start) / edge_span, 0.0, 1.0)
			var su: float = (dx - scx) / srx
			var sv: float = (dy - scy) / sry
			var add: float = exp(-(su * su + sv * sv)) * spec_a
			if glow_a > 0.0:
				var gu: float = (dx - gcx) / gr
				var gv: float = (dy - gcy) / gr
				add += exp(-(gu * gu + gv * gv)) * glow_a
			var alpha: float = clampf((1.0 - d) * rr / 1.5, 0.0, 1.0)
			img.set_pixel(px, py, Color(
				clampf(col.r * val * es + add, 0.0, 1.0),
				clampf(col.g * val * es + add, 0.0, 1.0),
				clampf(col.b * val * es + add, 0.0, 1.0),
				alpha))
	var tex: Texture2D = ImageTexture.create_from_image(img)
	_round_stone_tex_cache[key] = tex
	return tex
