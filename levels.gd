# 教程关卡包（2026-12-07）。
#
## 为什么内置而不是只靠玩家题库：
#   题库在 `user://endgames/`，换台机器 / 清存档就没了；教程关是**产品内容**，
#   必须随包发布（`levels.gd` 在 res:// 里，只读、不写盘）。
#
## ★★ 一关只讲一件事（`concept`），讲解走 `teach`（题库页信息行 + 结算浮层）。
#   `strict = true` 的关由对局侧按**严格模式**跑：
#     · 开局把目标块的气收紧到 ≤ 2 ⇒ 一手或两手必能提净（不再是一场 30 手的开放对局）；
#     · 只有目标块的气可以落子，别的点一律拒绝（走 `game.gd::_place_block_reason()`）；
#     · 防守方不应手 —— 题面本来就是「被围死」的局面，回应只会把一手题拖成拉锯。
#
## ⚠️ 题面手顺 / 目标块 / 盘规格是从实机验证过的题库**逐字搬来**的（tile 编号只在
#   同盘型同尺寸同种子下有意义，改一个数就等于换了一张盘）。要加关请照抄结构，
#   别手改 `moves`。
#
## ★ 第 6~9 关（2026-12-07 补）：**同一批题面 + 换目标块**，不新增几何。
#   做法：整块复制某一关，只改 `id` / `name` / `concept` / `teach` / `target` / `move_limit`，
#   `moves`/`start_ply`/盘规格一字不动 ⇒ tile 编号天然成立。
#   约束：新目标必须是**落单的守方子**（本题库里除主目标块外的守方子全是 1 子，见
#   `game.gd::_eg_resolve_target()` 的注释）—— 单格即一个完整连通块，不用重新验连通性。
#   目标改成一整块里的**一部分**才是危险的（会把两块棋当一块判死活）。

class_name Levels
extends RefCounted

## 内置关卡（顺序 = 教学顺序）。每项就是一道完整的死活题字典 + 三个讲解字段：
##   `concept` 概念名 / `teach` 一句话讲解 / `talk` 进关时打进聊天框的两句 /
##   `strict` 严格模式 / `builtin` 只读标记。
## ★ `teach` / `talk` 一律**口语短句**（用户口径：「太生硬，AI 味挺重」）：
#   不写「——」、不写对仗式总结句，像人站在旁边随手说两句。
## ★★ 第 1~6 关从**棋子本身的设计语言**讲起（用户口径：2026-12-10「从我们的棋子设计入手」）：
#   不讲围棋术语，先讲玩家眼前看到的东西 —— 各自对应 `game.gd` 里真实的渲染：
#     · 落子 = 把这一格砖染成你的颜色（瓷砖即棋子，`_stone_paint`）；
#     · 变灰 = 该块气数 < 3 时被**对方色半透明罩住**（`_draw_stone_material` ③，气 2 淡 / 气 1 深）；
#     · 打叉 = 只剩 1 口气时叠的两条对角叉（同上，`lib <= 1`）；
#     · 薄雾 = 同一连通块每颗子盖同一层同色雾，读成「一整片材料」（①②，`stone_group_band`）；
#     · 花纹 = 每颗子砖上有中心点 + 边框槽 + 朝四边的连线，块越大纹路越深（`_draw_tile_motif`）；
#     · 收子 = 提子时被提的子飞向屏幕底边的收子区，那边写着「提 N」（`_draw_capture_trays`）；
#     · 描圈 = 严格教程关给目标块描的 accent 细线（`_draw_eg_target_ring`）。
#   ⚠️ 文案不许写渲染里没有的东西（旋钮默认值变了就会变成谎话）；改这些旋钮请回来同步这一段。
const PACK: Array = [
	{
		"format_version": 2,
		"id": "eg_classic01",
		"name": "第 1 关 · 气",
		"concept": "气",
		"teach": "棋子发灰就是气少了。把它旁边的空点一个个占掉，它整块就掉。",
		"talk": [
				"这盘上的棋子不是圆的，是把格子本身染成你的颜色。",
				"白棋已经发灰了，说明它气不多。但它会还手——你占一口，它就想往外跑。",
			],
		"builtin": true,
		"strict": false,
		"created_at": "",
		"board_type": 0,
		"board_size": 1,
		"board_seed": 0,
		"board_random": false,
		"komi": 0,
		"moves": [
			{"ply": 1, "tile": 69, "color": "B"},
			{"ply": 2, "tile": 70, "color": "W"},
			{"ply": 3, "tile": 40, "color": "B"},
			{"ply": 4, "tile": 57, "color": "W"},
			{"ply": 5, "tile": 54, "color": "B"},
			{"ply": 6, "tile": 58, "color": "W"},
		],
		"start_ply": 6,
		"human_color": 1,
		"move_limit": 30,
		"source_record": "tutorial",
		"goal": "kill",
		"attack_color": 1,
		"defend_color": 2,
		"target": [70, 57, 58],
	},
	{
		"format_version": 2,
		"id": "eg_classic02",
		"name": "第 2 关 · 提子",
		"concept": "提子",
		"teach": "连着的白子算一整块，气也一起算。气占满，整块就从盘上拿下去。",
		"talk": [
				"白棋三颗连在一起，是一块，不是三颗。",
				"它的气要一起数：把最后那口也占上，三颗一起碎。",
			],
		"builtin": true,
		"strict": false,
		"created_at": "",
		"board_type": 0,
		"board_size": 1,
		"board_seed": 0,
		"board_random": false,
		"komi": 0,
		"moves": [
			{"ply": 1, "tile": 95, "color": "B"},
			{"ply": 2, "tile": 80, "color": "W"},
			{"ply": 3, "tile": 81, "color": "B"},
			{"ply": 4, "tile": 93, "color": "W"},
			{"ply": 5, "tile": 111, "color": "B"},
			{"ply": 6, "tile": 96, "color": "W"},
		],
		"start_ply": 6,
		"human_color": 1,
		"move_limit": 30,
		"source_record": "tutorial",
		"goal": "kill",
		"attack_color": 1,
		"defend_color": 2,
		"target": [80, 93, 96],
	},
	{
		"format_version": 2,
		"id": "eg_classic03",
		"name": "第 3 关 · 紧气",
		"concept": "紧气",
		"teach": "每收它一口气，灰就深一档。灰到打叉，下一手它整块就没了。",
		"talk": [
				"灰的深浅不一样，看颜色就知道它还差几口气。",
				"它现在还有两口气，别急。收掉一口，它就更暗一档。",
			],
		"builtin": true,
		"strict": false,
		"created_at": "",
		"board_type": 0,
		"board_size": 1,
		"board_seed": 0,
		"board_random": false,
		"komi": 0,
		"moves": [
			{"ply": 1, "tile": 42, "color": "B"},
			{"ply": 2, "tile": 41, "color": "W"},
			{"ply": 3, "tile": 37, "color": "B"},
			{"ply": 4, "tile": 52, "color": "W"},
			{"ply": 5, "tile": 49, "color": "B"},
			{"ply": 6, "tile": 53, "color": "W"},
		],
		"start_ply": 6,
		"human_color": 1,
		"move_limit": 30,
		"source_record": "tutorial",
		"goal": "kill",
		"attack_color": 1,
		"defend_color": 2,
		"target": [41, 52, 53],
	},
	{
		"format_version": 2,
		"id": "eg_classic04",
		"name": "第 4 关 · 急所",
		"concept": "急所",
		"teach": "你和白棋都想要的那个点，叫急所。先占上，它就动不了。",
		"talk": ["这两颗白子只剩两口气，看着快死了。", "可它也在找那个点。你先占住，它连还手的地方都没有。"],
		"builtin": true,
		"strict": false,
		"created_at": "",
		"board_type": 0,
		"board_size": 1,
		"board_seed": 0,
		"board_random": false,
		"komi": 0,
		"moves": [
			{"ply": 1, "tile": 164, "color": "B"},
			{"ply": 2, "tile": 138, "color": "W"},
			{"ply": 3, "tile": 166, "color": "B"},
			{"ply": 4, "tile": 52, "color": "W"},
			{"ply": 5, "tile": 9, "color": "B"},
			{"ply": 6, "tile": 13, "color": "W"},
			{"ply": 7, "tile": 11, "color": "B"},
			{"ply": 8, "tile": 12, "color": "W"},
		],
		"start_ply": 8,
		"human_color": 1,
		"move_limit": 30,
		"source_record": "tutorial",
		"goal": "kill",
		"attack_color": 1,
		"defend_color": 2,
		"target": [13, 12],
	},
	{
		"format_version": 2,
		"id": "eg_classic05",
		"name": "第 5 关 · 收气",
		"concept": "收气",
		"teach": "灰一档档加深，直到打叉。最后一口收掉，它自己就掉了。",
		"talk": ["从外往里收，一口一口来。每收一口，它身上就灰一档。", "灰到底、打上叉，下一手它就没了。"],
		"builtin": true,
		"strict": false,
		"created_at": "",
		"board_type": 0,
		"board_size": 1,
		"board_seed": 0,
		"board_random": false,
		"komi": 0,
		"moves": [
			{"ply": 1, "tile": 119, "color": "B"},
			{"ply": 2, "tile": 108, "color": "W"},
			{"ply": 3, "tile": 129, "color": "B"},
			{"ply": 4, "tile": 136, "color": "W"},
			{"ply": 5, "tile": 109, "color": "B"},
			{"ply": 6, "tile": 126, "color": "W"},
			{"ply": 7, "tile": 122, "color": "B"},
			{"ply": 8, "tile": 110, "color": "W"},
		],
		"start_ply": 8,
		"human_color": 1,
		"move_limit": 30,
		"source_record": "tutorial",
		"goal": "kill",
		"attack_color": 1,
		"defend_color": 2,
		"target": [108, 136, 126, 110],
	},	{
		"format_version": 2,
		"id": "eg_classic06",
		"name": "第 6 关 · 孤子",
		"concept": "孤子",
		"teach": "单摆的一颗白子也会发灰，气占完照样提走。",
		"talk": ["别光盯着大块白棋。这颗单摆着的，也算一块棋。", "它一样会发灰、打叉。气占住，提得动。"],
		"builtin": true,
		"strict": false,
		"created_at": "",
		"board_type": 0,
		"board_size": 1,
		"board_seed": 0,
		"board_random": false,
		"komi": 0,
		"moves": [
			{"ply": 1, "tile": 20, "color": "B"},
			{"ply": 2, "tile": 114, "color": "W"},
			{"ply": 3, "tile": 9, "color": "B"},
			{"ply": 4, "tile": 63, "color": "W"},
			{"ply": 5, "tile": 25, "color": "B"},
			{"ply": 6, "tile": 27, "color": "W"},
		],
		"start_ply": 6,
		"human_color": 1,
		"move_limit": 30,
		"source_record": "tutorial",
		"goal": "kill",
		"attack_color": 1,
		"defend_color": 2,
		"target": [27],
	},
	{
		"format_version": 2,
		"id": "eg_classic07",
		"name": "第 7 关 · 数气",
		"concept": "数气",
		"teach": "下之前先数气。数错了，第一手就浪费了。",
		"talk": ["先数数它还剩几口气。", "数清楚了，就知道第一手该落在哪。"],
		"builtin": true,
		"strict": false,
		"created_at": "",
		"board_type": 0,
		"board_size": 1,
		"board_seed": 0,
		"board_random": false,
		"komi": 0,
		"moves": [
			{"ply": 1, "tile": 160, "color": "B"},
			{"ply": 2, "tile": 77, "color": "W"},
			{"ply": 3, "tile": 16, "color": "B"},
			{"ply": 4, "tile": 115, "color": "W"},
			{"ply": 5, "tile": 156, "color": "B"},
			{"ply": 6, "tile": 165, "color": "W"},
			{"ply": 7, "tile": 167, "color": "B"},
			{"ply": 8, "tile": 168, "color": "W"},
			{"ply": 9, "tile": 166, "color": "B"},
			{"ply": 10, "tile": 158, "color": "W"},
		],
		"start_ply": 10,
		"human_color": 1,
		"move_limit": 30,
		"source_record": "tutorial",
		"goal": "kill",
		"attack_color": 1,
		"defend_color": 2,
		"target": [165, 168, 158],
	},
	{
		"format_version": 2,
		"id": "eg_classic08",
		"name": "第 8 关 · 目标",
		"concept": "目标",
		"teach": "白棋有好几块，能杀的只有描圈那块。别的别管。",
		"talk": ["白棋不止一块，能杀的不是最扎眼的那个。", "看圈。圈住的那块才是这关要杀的。"],
		"builtin": true,
		"strict": false,
		"created_at": "",
		"board_type": 0,
		"board_size": 1,
		"board_seed": 0,
		"board_random": false,
		"komi": 0,
		"moves": [
			{"ply": 1, "tile": 47, "color": "B"},
			{"ply": 2, "tile": 136, "color": "W"},
			{"ply": 3, "tile": 31, "color": "B"},
			{"ply": 4, "tile": 50, "color": "W"},
			{"ply": 5, "tile": 32, "color": "B"},
			{"ply": 6, "tile": 38, "color": "W"},
			{"ply": 7, "tile": 22, "color": "B"},
			{"ply": 8, "tile": 39, "color": "W"},
			{"ply": 9, "tile": 52, "color": "B"},
			{"ply": 10, "tile": 48, "color": "W"},
			{"ply": 11, "tile": 37, "color": "B"},
			{"ply": 12, "tile": 33, "color": "W"},
		],
		"start_ply": 12,
		"human_color": 1,
		"move_limit": 30,
		"source_record": "tutorial",
		"goal": "kill",
		"attack_color": 1,
		"defend_color": 2,
		"target": [50, 33, 38, 39, 48],
	},
	{
		"format_version": 2,
		"id": "eg_classic09",
		"name": "第 9 关 · 复习",
		"concept": "复习",
		"teach": "看气、紧气、提子，其实是一件事：把气占完。",
		"talk": ["到这儿你已经会三件事：看气、紧气、提子。", "说白了就一句：把它的气占完。"],
		"builtin": true,
		"strict": false,
		"created_at": "",
		"board_type": 0,
		"board_size": 1,
		"board_seed": 0,
		"board_random": false,
		"komi": 0,
		"moves": [
			{"ply": 1, "tile": 65, "color": "B"},
			{"ply": 2, "tile": 57, "color": "W"},
			{"ply": 3, "tile": 58, "color": "B"},
			{"ply": 4, "tile": 54, "color": "W"},
			{"ply": 5, "tile": 56, "color": "B"},
			{"ply": 6, "tile": 69, "color": "W"},
		],
		"start_ply": 6,
		"human_color": 1,
		"move_limit": 30,
		"source_record": "tutorial",
		"goal": "kill",
		"attack_color": 1,
		"defend_color": 2,
		"target": [57, 54, 69],
	},
]


## 内置关卡全量（每次都 `duplicate(true)`：对局侧会把 `target` 等字段就地改写，
##   直接返回常量会**污染下一次开局**）。
static func all() -> Array:
	var out: Array = []
	for e in PACK:
		out.append((e as Dictionary).duplicate(true))
	return out


## 既是内置关又是玩家题库里同 id 的题（题库里那 5 道就是它们的来源）⇒ 以**内置版**为准，
##   否则同一道题在列表里出现两次，而且旧那份没有讲解、还按 30 手跑。
static func merge(user_list: Array) -> Array:
	var out: Array = all()
	var taken: Dictionary = {}
	for e in out:
		taken[str((e as Dictionary).get("id", ""))] = true
	for e in user_list:
		if typeof(e) != TYPE_DICTIONARY:
			continue
		var id: String = str((e as Dictionary).get("id", ""))
		if taken.has(id):
			continue
		out.append(e)
	return out


## 内置关卡数（菜单自检的分母之一）。
static func count() -> int:
	return PACK.size()


## 按 id 取一关（`--endgame=<id>` 目检入口用）。取不到返回 `{}` —— 与
##   `EndGame.load_by_id()` 同口径：调用方必须检查，别静默落成一道空题。
static func find(id: String) -> Dictionary:
	if id == "":
		return {}
	for e in PACK:
		if str((e as Dictionary).get("id", "")) == id:
			return (e as Dictionary).duplicate(true)
	return {}


## 下一关（按 `PACK` 顺序）。到最后一关 / id 不属内置 ⇒ 返回 `{}`。
## ★ 只在内置序列里找：玩家题库里的题没有"下一关"（那是自由练习，不在课程里）。
static func next_of(id: String) -> Dictionary:
	if id == "":
		return {}
	for i in range(PACK.size() - 1):
		if str((PACK[i] as Dictionary).get("id", "")) == id:
			return (PACK[i + 1] as Dictionary).duplicate(true)
	return {}
