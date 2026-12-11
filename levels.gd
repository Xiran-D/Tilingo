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
#     · 碎掉 = 提子时本体上升淡出 + 按砖形扇形炸成 7 片（`_draw_capture_burst`）；
#     · 描圈 = 严格教程关给目标块描的 accent 细线（`_draw_eg_target_ring`）。
#   ⚠️ 文案不许写渲染里没有的东西（旋钮默认值变了就会变成谎话）；改这些旋钮请回来同步这一段。
const PACK: Array = [
	{
		"format_version": 2,
		"id": "eg_classic01",
		"name": "第 1 关 · 气",
		"concept": "气",
		"teach": "气少了棋子会蒙灰，只剩一口还要打叉。占住那口气，它整块就掉。",
		"talk": ["这盘上的棋子不是圆的，是把格子本身染成你的颜色。", "看这块白棋，发灰、还打着叉，就剩一口气了。旁边那个空点，占上去。"],
		"builtin": true,
		"strict": true,
		"created_at": "",
		"board_type": 0,
		"board_size": 1,
		"board_seed": 0,
		"board_random": false,
		"komi": 0,
		"moves": [
			{"ply": 1, "tile": 55, "color": "B"},
			{"ply": 2, "tile": 64, "color": "W"},
			{"ply": 3, "tile": 63, "color": "B"},
			{"ply": 4, "tile": 72, "color": "W"},
			{"ply": 5, "tile": 77, "color": "B"},
			{"ply": 6, "tile": 79, "color": "W"},
			{"ply": 7, "tile": 80, "color": "B"},
			{"ply": 8, "tile": 81, "color": "W"},
			{"ply": 9, "tile": 84, "color": "B"},
			{"ply": 10, "tile": 71, "color": "W"},
			{"ply": 11, "tile": 95, "color": "B"},
			{"ply": 12, "tile": 73, "color": "W"},
			{"ply": 13, "tile": 75, "color": "B"},
			{"ply": 14, "tile": 14, "color": "W"},
			{"ply": 15, "tile": 76, "color": "B"},
			{"ply": 16, "tile": 153, "color": "W"},
			{"ply": 17, "tile": 86, "color": "B"},
			{"ply": 18, "tile": 165, "color": "W"},
		],
		"start_ply": 18,
		"human_color": 1,
		"move_limit": 1,
		"source_record": "tutorial",
		"goal": "kill",
		"attack_color": 1,
		"defend_color": 2,
		"target": [64, 71, 72, 73, 79, 81],
	},
	{
		"format_version": 2,
		"id": "eg_classic02",
		"name": "第 2 关 · 提子",
		"concept": "提子",
		"teach": "连着的子蒙同一层雾，看着是一整片。气占满，整片一起碎掉。",
		"talk": ["这几颗白子是连着的，所以长得一模一样，还蒙着同一层薄雾。", "它们算一整块，气也共用。最后一口占完，整片会碎着飞走。"],
		"builtin": true,
		"strict": true,
		"created_at": "",
		"board_type": 0,
		"board_size": 1,
		"board_seed": 0,
		"board_random": false,
		"komi": 0,
		"moves": [
			{"ply": 1, "tile": 124, "color": "B"},
			{"ply": 2, "tile": 123, "color": "W"},
			{"ply": 3, "tile": 129, "color": "B"},
			{"ply": 4, "tile": 131, "color": "W"},
			{"ply": 5, "tile": 130, "color": "B"},
			{"ply": 6, "tile": 141, "color": "W"},
			{"ply": 7, "tile": 135, "color": "B"},
			{"ply": 8, "tile": 150, "color": "W"},
			{"ply": 9, "tile": 149, "color": "B"},
			{"ply": 10, "tile": 152, "color": "W"},
			{"ply": 11, "tile": 154, "color": "B"},
			{"ply": 12, "tile": 134, "color": "W"},
			{"ply": 13, "tile": 143, "color": "B"},
			{"ply": 14, "tile": 139, "color": "W"},
			{"ply": 15, "tile": 144, "color": "B"},
			{"ply": 16, "tile": 147, "color": "W"},
			{"ply": 17, "tile": 162, "color": "B"},
			{"ply": 18, "tile": 51, "color": "W"},
		],
		"start_ply": 18,
		"human_color": 1,
		"move_limit": 2,
		"source_record": "tutorial",
		"goal": "kill",
		"attack_color": 1,
		"defend_color": 2,
		"target": [123, 131, 134, 139, 141, 147, 150, 152],
	},
	{
		"format_version": 2,
		"id": "eg_classic03",
		"name": "第 3 关 · 紧气",
		"concept": "紧气",
		"teach": "灰分两档：两口气是浅灰，一口气最深还打叉。收一口，深一档。",
		"talk": ["它现在只是浅浅一层灰，意思是还剩两口气。", "再收一口，灰会变深、打上叉。到那步它就死了。"],
		"builtin": true,
		"strict": true,
		"created_at": "",
		"board_type": 0,
		"board_size": 1,
		"board_seed": 0,
		"board_random": false,
		"komi": 0,
		"moves": [
			{"ply": 1, "tile": 7, "color": "B"},
			{"ply": 2, "tile": 26, "color": "W"},
			{"ply": 3, "tile": 47, "color": "B"},
			{"ply": 4, "tile": 43, "color": "W"},
			{"ply": 5, "tile": 62, "color": "B"},
			{"ply": 6, "tile": 59, "color": "W"},
			{"ply": 7, "tile": 93, "color": "B"},
			{"ply": 8, "tile": 78, "color": "W"},
			{"ply": 9, "tile": 112, "color": "B"},
			{"ply": 10, "tile": 94, "color": "W"},
			{"ply": 11, "tile": 128, "color": "B"},
			{"ply": 12, "tile": 8, "color": "W"},
			{"ply": 13, "tile": 6, "color": "B"},
			{"ply": 14, "tile": 25, "color": "W"},
			{"ply": 15, "tile": 10, "color": "B"},
			{"ply": 16, "tile": 46, "color": "W"},
			{"ply": 17, "tile": 28, "color": "B"},
			{"ply": 18, "tile": 77, "color": "W"},
			{"ply": 19, "tile": 80, "color": "B"},
			{"ply": 20, "tile": 153, "color": "W"},
			{"ply": 21, "tile": 81, "color": "B"},
			{"ply": 22, "tile": 167, "color": "W"},
		],
		"start_ply": 22,
		"human_color": 1,
		"move_limit": 2,
		"source_record": "tutorial",
		"goal": "kill",
		"attack_color": 1,
		"defend_color": 2,
		"target": [8, 25, 26, 43, 46, 59, 77, 78, 94],
	},
	{
		"format_version": 2,
		"id": "eg_classic04",
		"name": "第 4 关 · 急所",
		"concept": "急所",
		"teach": "描了圈的那块才是这题要杀的。别处再像，也不算数。",
		"talk": ["盘上好几块白棋，看着都像能杀。", "只有描了圈的那块算数。它那口气，就是唯一能下的地方。"],
		"builtin": true,
		"strict": true,
		"created_at": "",
		"board_type": 0,
		"board_size": 1,
		"board_seed": 0,
		"board_random": false,
		"komi": 0,
		"moves": [
			{"ply": 1, "tile": 44, "color": "B"},
			{"ply": 2, "tile": 60, "color": "W"},
			{"ply": 3, "tile": 77, "color": "B"},
			{"ply": 4, "tile": 78, "color": "W"},
			{"ply": 5, "tile": 115, "color": "B"},
			{"ply": 6, "tile": 111, "color": "W"},
			{"ply": 7, "tile": 129, "color": "B"},
			{"ply": 8, "tile": 114, "color": "W"},
			{"ply": 9, "tile": 131, "color": "B"},
			{"ply": 10, "tile": 128, "color": "W"},
			{"ply": 11, "tile": 148, "color": "B"},
			{"ply": 12, "tile": 130, "color": "W"},
			{"ply": 13, "tile": 149, "color": "B"},
			{"ply": 14, "tile": 145, "color": "W"},
			{"ply": 15, "tile": 8, "color": "B"},
			{"ply": 16, "tile": 7, "color": "W"},
			{"ply": 17, "tile": 80, "color": "B"},
			{"ply": 18, "tile": 26, "color": "W"},
			{"ply": 19, "tile": 96, "color": "B"},
			{"ply": 20, "tile": 93, "color": "W"},
			{"ply": 21, "tile": 161, "color": "B"},
			{"ply": 22, "tile": 146, "color": "W"},
			{"ply": 23, "tile": 34, "color": "B"},
			{"ply": 24, "tile": 17, "color": "W"},
		],
		"start_ply": 24,
		"human_color": 1,
		"move_limit": 2,
		"source_record": "tutorial",
		"goal": "kill",
		"attack_color": 1,
		"defend_color": 2,
		"target": [7, 26, 60, 78, 93, 111, 114, 128, 130, 145, 146],
	},
	{
		"format_version": 2,
		"id": "eg_classic05",
		"name": "第 5 关 · 收气",
		"concept": "收气",
		"teach": "灰一档档加深，直到打叉。最后一口收掉，它自己就掉了。",
		"talk": ["从外往里收，一口一口来。每收一口，它身上就灰一档。", "灰到底、打上叉，下一手它就没了。"],
		"builtin": true,
		"strict": true,
		"created_at": "",
		"board_type": 0,
		"board_size": 1,
		"board_seed": 0,
		"board_random": false,
		"komi": 0,
		"moves": [
			{"ply": 1, "tile": 124, "color": "B"},
			{"ply": 2, "tile": 123, "color": "W"},
			{"ply": 3, "tile": 127, "color": "B"},
			{"ply": 4, "tile": 131, "color": "W"},
			{"ply": 5, "tile": 129, "color": "B"},
			{"ply": 6, "tile": 140, "color": "W"},
			{"ply": 7, "tile": 130, "color": "B"},
			{"ply": 8, "tile": 145, "color": "W"},
			{"ply": 9, "tile": 146, "color": "B"},
			{"ply": 10, "tile": 147, "color": "W"},
			{"ply": 11, "tile": 161, "color": "B"},
			{"ply": 12, "tile": 148, "color": "W"},
			{"ply": 13, "tile": 135, "color": "B"},
			{"ply": 14, "tile": 134, "color": "W"},
			{"ply": 15, "tile": 143, "color": "B"},
			{"ply": 16, "tile": 139, "color": "W"},
			{"ply": 17, "tile": 144, "color": "B"},
			{"ply": 18, "tile": 141, "color": "W"},
			{"ply": 19, "tile": 154, "color": "B"},
			{"ply": 20, "tile": 152, "color": "W"},
			{"ply": 21, "tile": 156, "color": "B"},
			{"ply": 22, "tile": 162, "color": "W"},
			{"ply": 23, "tile": 164, "color": "B"},
			{"ply": 24, "tile": 163, "color": "W"},
			{"ply": 25, "tile": 65, "color": "B"},
			{"ply": 26, "tile": 51, "color": "W"},
		],
		"start_ply": 26,
		"human_color": 1,
		"move_limit": 2,
		"source_record": "tutorial",
		"goal": "kill",
		"attack_color": 1,
		"defend_color": 2,
		"target": [123, 131, 134, 139, 140, 141, 145, 147, 148, 152, 162, 163],
	},	{
		"format_version": 2,
		"id": "eg_classic06",
		"name": "第 6 关 · 孤子",
		"concept": "孤子",
		"teach": "单摆的一颗白子也会发灰，气占完照样提走。",
		"talk": ["别光盯着大块白棋。这颗单摆着的，也算一块棋。", "它一样会发灰、打叉。气占住，提得动。"],
		"builtin": true,
		"strict": true,
		"created_at": "",
		"board_type": 0,
		"board_size": 1,
		"board_seed": 0,
		"board_random": false,
		"komi": 0,
		"moves": [
			{"ply": 1, "tile": 55, "color": "B"},
			{"ply": 2, "tile": 64, "color": "W"},
			{"ply": 3, "tile": 63, "color": "B"},
			{"ply": 4, "tile": 72, "color": "W"},
			{"ply": 5, "tile": 77, "color": "B"},
			{"ply": 6, "tile": 79, "color": "W"},
			{"ply": 7, "tile": 80, "color": "B"},
			{"ply": 8, "tile": 81, "color": "W"},
			{"ply": 9, "tile": 84, "color": "B"},
			{"ply": 10, "tile": 71, "color": "W"},
			{"ply": 11, "tile": 95, "color": "B"},
			{"ply": 12, "tile": 73, "color": "W"},
			{"ply": 13, "tile": 75, "color": "B"},
			{"ply": 14, "tile": 14, "color": "W"},
			{"ply": 15, "tile": 76, "color": "B"},
			{"ply": 16, "tile": 153, "color": "W"},
			{"ply": 17, "tile": 86, "color": "B"},
			{"ply": 18, "tile": 165, "color": "W"},
		],
		"start_ply": 18,
		"human_color": 1,
		"move_limit": 2,
		"source_record": "tutorial",
		"goal": "kill",
		"attack_color": 1,
		"defend_color": 2,
		"target": [14],
	},
	{
		"format_version": 2,
		"id": "eg_classic07",
		"name": "第 7 关 · 数气",
		"concept": "数气",
		"teach": "下之前先数气。数错了，第一手就浪费了。",
		"talk": ["先数数它还剩几口气。", "数清楚了，就知道第一手该落在哪。"],
		"builtin": true,
		"strict": true,
		"created_at": "",
		"board_type": 0,
		"board_size": 1,
		"board_seed": 0,
		"board_random": false,
		"komi": 0,
		"moves": [
			{"ply": 1, "tile": 124, "color": "B"},
			{"ply": 2, "tile": 123, "color": "W"},
			{"ply": 3, "tile": 129, "color": "B"},
			{"ply": 4, "tile": 131, "color": "W"},
			{"ply": 5, "tile": 130, "color": "B"},
			{"ply": 6, "tile": 141, "color": "W"},
			{"ply": 7, "tile": 135, "color": "B"},
			{"ply": 8, "tile": 150, "color": "W"},
			{"ply": 9, "tile": 149, "color": "B"},
			{"ply": 10, "tile": 152, "color": "W"},
			{"ply": 11, "tile": 154, "color": "B"},
			{"ply": 12, "tile": 134, "color": "W"},
			{"ply": 13, "tile": 143, "color": "B"},
			{"ply": 14, "tile": 139, "color": "W"},
			{"ply": 15, "tile": 144, "color": "B"},
			{"ply": 16, "tile": 147, "color": "W"},
			{"ply": 17, "tile": 162, "color": "B"},
			{"ply": 18, "tile": 51, "color": "W"},
		],
		"start_ply": 18,
		"human_color": 1,
		"move_limit": 2,
		"source_record": "tutorial",
		"goal": "kill",
		"attack_color": 1,
		"defend_color": 2,
		"target": [51],
	},
	{
		"format_version": 2,
		"id": "eg_classic08",
		"name": "第 8 关 · 目标",
		"concept": "目标",
		"teach": "白棋有好几块，能杀的只有描圈那块。别的别管。",
		"talk": ["白棋不止一块，能杀的不是最扎眼的那个。", "看圈。圈住的那块才是这关要杀的。"],
		"builtin": true,
		"strict": true,
		"created_at": "",
		"board_type": 0,
		"board_size": 1,
		"board_seed": 0,
		"board_random": false,
		"komi": 0,
		"moves": [
			{"ply": 1, "tile": 7, "color": "B"},
			{"ply": 2, "tile": 26, "color": "W"},
			{"ply": 3, "tile": 47, "color": "B"},
			{"ply": 4, "tile": 43, "color": "W"},
			{"ply": 5, "tile": 62, "color": "B"},
			{"ply": 6, "tile": 59, "color": "W"},
			{"ply": 7, "tile": 93, "color": "B"},
			{"ply": 8, "tile": 78, "color": "W"},
			{"ply": 9, "tile": 112, "color": "B"},
			{"ply": 10, "tile": 94, "color": "W"},
			{"ply": 11, "tile": 128, "color": "B"},
			{"ply": 12, "tile": 8, "color": "W"},
			{"ply": 13, "tile": 6, "color": "B"},
			{"ply": 14, "tile": 25, "color": "W"},
			{"ply": 15, "tile": 10, "color": "B"},
			{"ply": 16, "tile": 46, "color": "W"},
			{"ply": 17, "tile": 28, "color": "B"},
			{"ply": 18, "tile": 77, "color": "W"},
			{"ply": 19, "tile": 80, "color": "B"},
			{"ply": 20, "tile": 153, "color": "W"},
			{"ply": 21, "tile": 81, "color": "B"},
			{"ply": 22, "tile": 167, "color": "W"},
		],
		"start_ply": 22,
		"human_color": 1,
		"move_limit": 2,
		"source_record": "tutorial",
		"goal": "kill",
		"attack_color": 1,
		"defend_color": 2,
		"target": [153],
	},
	{
		"format_version": 2,
		"id": "eg_classic09",
		"name": "第 9 关 · 复习",
		"concept": "复习",
		"teach": "看气、紧气、提子，其实是一件事：把气占完。",
		"talk": ["到这儿你已经会三件事：看气、紧气、提子。", "说白了就一句：把它的气占完。"],
		"builtin": true,
		"strict": true,
		"created_at": "",
		"board_type": 0,
		"board_size": 1,
		"board_seed": 0,
		"board_random": false,
		"komi": 0,
		"moves": [
			{"ply": 1, "tile": 44, "color": "B"},
			{"ply": 2, "tile": 60, "color": "W"},
			{"ply": 3, "tile": 77, "color": "B"},
			{"ply": 4, "tile": 78, "color": "W"},
			{"ply": 5, "tile": 115, "color": "B"},
			{"ply": 6, "tile": 111, "color": "W"},
			{"ply": 7, "tile": 129, "color": "B"},
			{"ply": 8, "tile": 114, "color": "W"},
			{"ply": 9, "tile": 131, "color": "B"},
			{"ply": 10, "tile": 128, "color": "W"},
			{"ply": 11, "tile": 148, "color": "B"},
			{"ply": 12, "tile": 130, "color": "W"},
			{"ply": 13, "tile": 149, "color": "B"},
			{"ply": 14, "tile": 145, "color": "W"},
			{"ply": 15, "tile": 8, "color": "B"},
			{"ply": 16, "tile": 7, "color": "W"},
			{"ply": 17, "tile": 80, "color": "B"},
			{"ply": 18, "tile": 26, "color": "W"},
			{"ply": 19, "tile": 96, "color": "B"},
			{"ply": 20, "tile": 93, "color": "W"},
			{"ply": 21, "tile": 161, "color": "B"},
			{"ply": 22, "tile": 146, "color": "W"},
			{"ply": 23, "tile": 34, "color": "B"},
			{"ply": 24, "tile": 17, "color": "W"},
		],
		"start_ply": 24,
		"human_color": 1,
		"move_limit": 2,
		"source_record": "tutorial",
		"goal": "kill",
		"attack_color": 1,
		"defend_color": 2,
		"target": [17],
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
