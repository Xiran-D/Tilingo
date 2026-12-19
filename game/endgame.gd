class_name EndGame
extends RefCounted
## 死活题库（2026-11-14 建，2026-11-16 从「残局 · 目差目标」改成「死活题」）。
##
## 一道题 = **一盘棋的前 N 手** + 玩家执哪色 + 攻/守 + 目标块 + 还能下几手。
## 开局方式：对局侧把内联手顺在真实盘面上静默重放一遍（走 `place_stone()` 真实路径，
##   气/提子/劫/superko 全部由规则内核给出）⇒ 落到的局面就是题目起点，之后当普通对局下。
##
## ★★ 为什么从"目差目标"改成"死活目标"（用户口令「经典围棋的死活题都是怎么做的？把残局改成死活题吧」）：
##   经典死活题（tsumego）**不数子、不算目**，它问的是一句话：
##     「这块棋，先手方能不能杀掉 / 后手方能不能做活」。
##   判定因此只看**目标块的存亡**（`target` 这些格上还有没有守方的子），
##   与盘面大局、贴目、官子全都无关 —— 这才是死活题的口径。
##   ⚰️ 旧口径（`target_margin` 目差 ≥ N 目算过）随之作废：那样一道"杀棋"题会被
##     "黑墙围出的空区有多大"左右（实测曾有 +142 目的失真），与死活无关。
##
## ★★★ 经典死活题的构成（出题时必须同时满足，缺一条就不是合格的题）：
##   ① **一个明确的目标块**：被围住的那一块（攻击对象）或自己要活的那一块。
##   ② **一个先手方**：黑先 / 白先。题面上必须标出来（`attack_color`），否则同一局面两种题。
##   ③ **唯一或接近唯一的正解**：正解手（"急所"）通常只有一手 —— 点眼、扑、提、接不归的扑。
##      这也是本题库只收 |眼位| ≤ 3 的原因（眼位越多、正解越多，越不像题）。
##   ④ **判定层次**：净杀 / 打劫杀 / 净活 / 打劫活 / 双活（seki）。
##      初级题只收**净杀**：目标块被提干净，没有二手结论。`|E| = 4` 起在彭罗斯盘上
##      一律是打劫（见 `MEMORY.md` 的封轴结论）⇒ 那种题不进初级库。
##   ⑤ **手数上限**：死活题的"手数"是给玩家的容错预算，不是官子长度。
##      守方的唯一活路是反吃外围（攻方的墙），所以上限 ≈ 目标块的气数 + 几手余量。
##
## ★★ 为什么题目**内联手顺**而不是"存源谱 id + 手数"：
##   题库是从复盘里截出来的。若题只存 `源谱 id`，玩家一删那份棋谱，题目就变成打不开的死题，
##   而列表里它看着还好好的（本工程"两处都记得不是不变量"的老坑）。
##   内联的代价只是文件大一点：一道 60 手的题约 3~4KB。
##
## ★ 为什么不用 Resource / 每题一文件：
##   题量是几十道（不是几百份棋谱），单文件 JSON 数组读写一次到位，不需要索引层。
##   棋谱那套"索引 + 每题一文件"是为**运行期持续增长**的对局库设计的，题库不是那种数据。
##
## ⚠️ 与 `record.gd` 的两条纪律**逐字一致**，改动时两边一起看：
##   ① 落盘只有 `save()` 一个写点（目录/文件/索引都在里面）；
##   ② 自动化运行（`GameConfig.is_automated_run()`）改道 `user://endgames_selftest/`
##      ⇒ 判据永远不碰玩家的题库。

const FORMAT_VERSION: int = 2

const DIR_ENDGAMES: String = "user://endgames"
const DIR_SELFTEST: String = "user://endgames_selftest"
const INDEX_NAME: String = "index.json"

## 手顺里的执色标签与 `record.gd` 同口径（字符串 "b"/"w"）。
##   ★ 同样不能引用 `game.gd` 的 `enum Stone`（game.gd 没有 class_name，引用会成环）。
const STONE_BLACK: int = 1
const STONE_WHITE: int = 2

## 默认手数上限（**双方合计**，不是每人）。
##   为什么默认 60：中档盘 170 格，60 手足够打完一场中盘收官，又短到能在一次练习里下完。
##   ★ 初级死活题实测只需 30（目标块的气数 + 余量，见文件头 ⑤）。
const DEFAULT_MOVE_LIMIT: int = 60
## 手数上限的可选档（UI 只给这几档，避免玩家填一个下不完的数）。
const MOVE_LIMITS: PackedInt32Array = [30, 40, 60, 80, 120]

## ====== 死活目标（2026-11-16 取代旧的「目差目标」）======
## `kill` = 先手方杀棋（把目标块提净）；`live` = 先手方做活（守住目标块到限手）。
## ★ 判定只看 `target` 那些格上还有没有守方的子 —— **不数子、不算目**（见文件头）。
const GOAL_KILL: String = "kill"
const GOAL_LIVE: String = "live"
const DEFAULT_GOAL: String = GOAL_KILL
## ⚰️ 2026-11-16：`DEFAULT_TARGET_MARGIN` / `TARGET_MARGINS`（目标目差与其可选档）随
##   「残局 → 死活题」整族删除。别回收这两个名字：它们描述的是一个**已经不存在的口径**
##   （目差 ≥ N 算过），捡回来只会让下一个人去修一道"其实不按目差判"的题。


# ====== 构造 ======

## 从一份棋谱的前 `ply` 手造一道死活题。`rec` 是 `GameRecord.load_by_id()` 的返回值。
## 返回空字典 = 造不出来（谱为空 / ply 越界）—— 调用方必须检查，别存一道空题。
##
## ★ 2026-11-16：`target_margin` 换成 `goal` + `target`。
##   `target` 可以留空：对局侧重放完题面后会按"守方最大连通块"兜底解析一次
##   （见 `game.gd::_eg_resolve_target()`）。所以「复盘 → 存为残局」那条路**不需要**
##   先选目标块也能出一道具名有实的题；将来若加了"点一块棋当目标"的 UI，把 `target` 传进来即可。
static func new_from_record(rec: Dictionary, ply: int, human_color: int,
		move_limit: int = DEFAULT_MOVE_LIMIT,
		goal: String = DEFAULT_GOAL, target: Array = []) -> Dictionary:
	if rec.is_empty():
		return {}
	var src: Array = rec.get("moves", []) as Array
	if src.is_empty():
		return {}
	var keep: int = clampi(ply, 1, src.size())
	var moves: Array = []
	for i in range(keep):
		var mv: Dictionary = src[i]
		# 只留重放要用的三个字段（重放只读 tile / color）—— 别把整条手顺原样搬进来，
		# 那会让题目文件跟着源谱的字段增长而膨胀（`ply` 序号按新数组重排，因为题目的第 1 手
		# 未必是源谱的第 1 手）。
		# ★★ 颜色走 `color_of()`，**不要** `int(mv["color"])`：棋谱里存的是 `"B"/"W"` 字符串，
		#   `int("W")` = 0 ⇒ 每一手都被当成黑棋（盘面照样"有子"，颜色全反）。
		moves.append({
			"ply": i + 1,
			"tile": int(mv.get("tile", -1)),
			"color": color_tag(color_of(mv.get("color", STONE_BLACK))),
		})
	var human: int = human_color if human_color == STONE_WHITE else STONE_BLACK
	var tgt: Array = []
	for t in target:
		tgt.append(int(t))
	var p: Dictionary = {
		"format_version": FORMAT_VERSION,
		"id": "",
		"name": "",
		"created_at": Time.get_datetime_string_from_system(),
		# ── 盘面来源：与棋谱头同名字段，对局侧直接喂 `replay_apply_board_spec()` ──
		"board_type": int(rec.get("board_type", 0)),
		"board_size": int(rec.get("board_size", 1)),
		"board_seed": int(rec.get("board_seed", 0)),
		"board_random": bool(rec.get("board_random", false)),
		"komi": int(rec.get("komi", 0)),
		"moves": moves,
		"start_ply": keep,
		# ── 玩法参数（死活口径）──
		"human_color": human,
		"attack_color": human,                       # 出题的人先下 = 先手方
		"defend_color": STONE_WHITE if human == STONE_BLACK else STONE_BLACK,
		"goal": (GOAL_LIVE if goal == GOAL_LIVE else GOAL_KILL),
		"target": tgt,                               # 空 = 由对局侧兜底解析
		"move_limit": maxi(move_limit, 2),
		"source_record": str(rec.get("id", "")),
	}
	p["name"] = default_name(p)
	p["id"] = make_id(p)
	return p


## 题目默认名：**起手数 + 盘型尺寸档**，用户不用起名（起名会让"一键出题"多一步）。
static func default_name(p: Dictionary) -> String:
	return "第 %d 手局面 · %d 格盘" % [
		int(p.get("start_ply", 0)), (p.get("moves", []) as Array).size()]


static func make_id(p: Dictionary) -> String:
	var stamp: String = Time.get_datetime_string_from_system() \
		.replace("-", "").replace(":", "").replace("T", "-").replace(" ", "_")
	# ★ 尾巴带起手数与种子：同一秒连存两道题不能撞名（撞名 = 后者**静默覆盖**前者，
	#   而覆盖在判据里表现为"两道题一样"，看着像通过）。与 `GameRecord.make_id()` 同一条理由。
	return "eg_%s_p%d_s%d" % [stamp, int(p.get("start_ply", 0)), int(p.get("board_seed", 0))]


## 颜色整数 → 手顺标签。
##
## ★★ 必须与 `record.gd::color_tag()` **逐字一致**（大写 `"B"` / `"W"` / 未知 `"?"`）。
##   第一版写的是小写 `"b"/"w"`，而棋谱里存的是大写 —— 于是 `new_from_record()` 里
##   `int(mv["color"])` 对 "B" 与 "W" **都返回 0** ⇒ 题面每一手都被当成黑棋
##   （`--endgametest` 当时只数"盘上有几子"，颜色全反也照样绿）。
##   ⇒ ① 标签口径只认 `record.gd` 那一份；② 读入一律走 `_tag_of()`，不直接 `int()`。
static func color_tag(color: int) -> String:
	return "B" if color == STONE_BLACK else ("W" if color == STONE_WHITE else "?")


## 手顺里的颜色字段 → 整数。**兼容两种存量写法**（字符串标签 / 整数），因为
##   题目可能来自棋谱（`"B"/"W"`）或来自旧题库（整数 1/2）。
## ★ 别写成 `int(v)`：`int("W")` = 0（不是 2，也不报错）⇒ 黑白全反，而盘面照样"有子"。
static func color_of(v: Variant) -> int:
	if typeof(v) == TYPE_STRING or typeof(v) == TYPE_STRING_NAME:
		var s: String = str(v).strip_edges().to_upper()
		return STONE_WHITE if s == "W" else STONE_BLACK
	return STONE_WHITE if int(v) == STONE_WHITE else STONE_BLACK


# ====== 判定 ======

## 死活判定。**唯一判定入口**（对局侧只调它，不许在 game.gd 里另写一份"块还在不在"的比较）。
##
## `alive` = 目标块上**还剩几格是守方的子** —— 由对局侧算好传进来
##   （`game.gd::_eg_target_alive()`：遍历 `target` 看那几格上还有没有守方颜色）。
##   ★ 为什么不让本函数直接读棋盘：`EndGame` 是纯静态数据层，拿不到对局盘；
##     而"传一个数进来"能让判定**在自检里可复现**（不必造盘就能测四态）。
## `plies_played` = 题目起点之后双方合计下了几手（不含题面自带的那 N 手）。
##
## 返回 `{state, alive, dead, plies_left, goal}`：
##   · `state` = "open"（继续）/ "win" / "loss"
##   · `dead`  = 目标块已提净（`alive == 0`）
##
## ★★ 死活题与旧「残局」的**根本区别**：这里没有目、没有贴目、没有官子 ——
##   只有"目标块还在不在"。`kill` 题提净即胜（**不必等下满手数**），
##   `live` 题守到限手即胜、中途被提即负。
## ⚠️ 两种终结（手数耗尽 / 停手认输）走**同一条**判据，不许各写一份 ——
##   否则会出现"手数到了算赢、停手算输"这种同一局面两种结论。
static func judge(p: Dictionary, alive: int, plies_played: int,
		finish: bool = false) -> Dictionary:
	var goal: String = str(p.get("goal", DEFAULT_GOAL))
	var limit: int = int(p.get("move_limit", DEFAULT_MOVE_LIMIT))
	var left: int = maxi(limit - plies_played, 0)
	var n_alive: int = maxi(alive, 0)
	var dead: bool = n_alive <= 0
	var state: String = "open"
	if goal == GOAL_LIVE:
		# 做活：守方要守到限手。中途被提净 = 立刻负。
		if dead:
			state = "loss"
		elif finish or left <= 0:
			state = "win"
	else:
		# 杀棋：提净 = 立刻胜（死活题的标准口径 —— 杀成了就不必再把官子走完）。
		if dead:
			state = "win"
		elif finish or left <= 0:
			state = "loss"
	return {
		"state": state,
		"alive": n_alive,
		"dead": dead,
		"plies_left": left,
		"goal": goal,
	}


static func is_live_goal(p: Dictionary) -> bool:
	return str(p.get("goal", DEFAULT_GOAL)) == GOAL_LIVE


## 色名（黑/白）—— 与 `describe()` 共用一份字面。
static func _color_cn(c: int) -> String:
	return "黑" if c == STONE_BLACK else "白"


## 目标块的大小（格数）。空 target（还没解析出来）返回 0。
static func target_size(p: Dictionary) -> int:
	return (p.get("target", []) as Array).size()


## 一句话说清这题要干什么：「黑先杀白」/「白先活」。
## ★ 死活题的题面**必须**能读出三件事：先手方 / 要杀还是要活 / 对象是哪色 ——
##   缺任何一件，同一局面就能被读成两道不同的题。
static func goal_label(p: Dictionary) -> String:
	var atk: int = int(p.get("attack_color", p.get("human_color", STONE_BLACK)))
	var dfd: int = int(p.get("defend_color",
		STONE_WHITE if atk == STONE_BLACK else STONE_BLACK))
	if is_live_goal(p):
		return "%s先活" % _color_cn(atk)
	return "%s先杀%s" % [_color_cn(atk), _color_cn(dfd)]


## UI 短描述（题库列表、结算浮层共用一份字面）。
static func describe(p: Dictionary) -> String:
	if p.is_empty():
		return "（无题目）"
	var base: String = "%s · 限 %d 手" % [goal_label(p),
		int(p.get("move_limit", DEFAULT_MOVE_LIMIT))]
	var n: int = target_size(p)
	if n <= 0:
		return base
	return "%s · 目标 %d 子" % [base, n]


## 对局 HUD 用的一行（含进度）。`plies_played` = 题面之后已下的手数。
## ★ 排版约束：这一行要和「剩余手数 + 目标子数」一起塞进 HUD 那一栏（实测 1152 宽下
##   超过约 20 个字就会折行并压到下面那行）⇒ 用 `30/30 手` 而不是 `剩 30/30 手`。
static func hud_text(p: Dictionary, plies_played: int, alive: int) -> String:
	var limit: int = int(p.get("move_limit", DEFAULT_MOVE_LIMIT))
	var left: int = maxi(limit - plies_played, 0)
	var head: String = "死活 · %s · %d/%d 手" % [goal_label(p), left, limit]
	# 教程关：HUD 这一栏留给**概念名**（玩家一眼知道这一关在讲什么），
	#   限手照旧跟着 —— 长题靠"还剩几手"提醒节奏。
	#   ★ 长度卡在 20 字以内：这一行与「目标 N 子」同栏，超了会折行压到下一行。
	#   ★ 2026-12-12：判据从 `strict` 换成"教程关身份"（`builtin` / `tutorial`）——
	#     内建关默认已不是严格模式，可它照样要显示概念名。
	var concept: String = str(p.get("concept", ""))
	if (bool(p.get("builtin", false)) or bool(p.get("tutorial", false))) and concept != "":
		head = "教程·%s｜%d/%d 手" % [concept, left, limit]
	if alive <= 0:
		return "%s · 目标已提净" % head
	return "%s · 目标 %d 子" % [head, alive]


# ====== 落盘 ======

## 闸② 的唯一真源：所有路径都从这里取。
static func endgames_dir() -> String:
	return DIR_SELFTEST if GameConfig.is_automated_run() else DIR_ENDGAMES


## 题库全量（列表页 / 练习页右栏下拉的唯一读源）。新 → 旧。
static func list_all() -> Array:
	var p: String = "%s/%s" % [endgames_dir(), INDEX_NAME]
	if not FileAccess.file_exists(p):
		return []
	var v: Variant = JSON.parse_string(FileAccess.get_file_as_string(p))
	if typeof(v) != TYPE_ARRAY:
		return []
	var out: Array = []
	for e in (v as Array):
		if typeof(e) == TYPE_DICTIONARY:
			out.append(e)
	return out


static func load_by_id(id: String) -> Dictionary:
	if id == "":
		return {}
	for e in list_all():
		if str((e as Dictionary).get("id", "")) == id:
			return (e as Dictionary).duplicate(true)
	return {}


## 闸① 的唯一写点：整表读 → 替换/追加 → 写回。返回 id；失败返回空串。
##
## ★ 为什么整表重写而不是"索引 upsert"：题库是单文件全量，本来就要读一遍才能改；
##   分两次写（先追加再改索引）只会多一个"写了一半"的中间态。
static func save(p: Dictionary) -> String:
	if p.is_empty():
		return ""
	var rec: Dictionary = p.duplicate(true)
	var id: String = str(rec.get("id", ""))
	if id == "":
		id = make_id(rec)
		rec["id"] = id
	if not _ensure_dir(endgames_dir()):
		push_warning("残局落盘失败：目录建不出来 %s" % endgames_dir())
		return ""
	var all: Array = list_all()
	var kept: Array = []
	var replaced: bool = false
	for e in all:
		if str((e as Dictionary).get("id", "")) == id:
			kept.append(rec)
			replaced = true
		else:
			kept.append(e)
	if not replaced:
		kept.append(rec)
	var f := FileAccess.open("%s/%s" % [endgames_dir(), INDEX_NAME], FileAccess.WRITE)
	if f == null:
		push_warning("残局落盘失败：%s（err %d）"
			% ["%s/%s" % [endgames_dir(), INDEX_NAME], FileAccess.get_open_error()])
		return ""
	f.store_string(JSON.stringify(kept, "\t"))
	f.close()
	return id


static func delete_by_id(id: String) -> bool:
	var all: Array = list_all()
	var kept: Array = []
	var hit: bool = false
	for e in all:
		if str((e as Dictionary).get("id", "")) == id:
			hit = true
		else:
			kept.append(e)
	if not hit:
		return false
	var f := FileAccess.open("%s/%s" % [endgames_dir(), INDEX_NAME], FileAccess.WRITE)
	if f == null:
		return false
	f.store_string(JSON.stringify(kept, "\t"))
	f.close()
	return true


static func _ensure_dir(dir_path: String) -> bool:
	if DirAccess.dir_exists_absolute(dir_path):
		return true
	return DirAccess.make_dir_recursive_absolute(dir_path) == OK
