class_name Lore
extends RefCounted

## 《釉谱》—— 棋谱主线。九章与九道教程关一一对应，`level` 即解锁条件。

const TITLE: String = "釉谱"
const SUBTITLE: String = "釉城手记"
const TITLE_EN: String = "The Glaze Ledger"

const PATRON_NOTE: String = "釉料随你挑。黑也好白也好。只一条：一次一块，轮着来。占住了，就得算数。"

const PRELUDE: String = "我到的这天，釉城在下雨。\n\n城门是斜的。不是歪，是它本来就没有正边。城里的砖四边、五边、七边都有，没有一块跟另一块一样，摆在一起却严丝合缝，连条缝都找不着。领我进门的人说，从高处看，这城像一面碎过又拼回来的窗。\n\n东家没露面。门里石台上压着一张纸条，字很稳：\n「釉料随你挑。黑也好白也好。只一条：一次一块，轮着来。占住了，就得算数。」\n\n我抬头看门楼上那面大窗。整片都褪了，灰扑扑的，像有人在上头呵了口气，忘了擦。"

const CHAPTERS: Array = [
	{
		"no": 1,
		"level": "eg_classic01",
		"title": "第一块砖",
		"place": "城门",
		"text": "釉会褪。\n\n一块砖被别人的釉围死，四周一个空都不剩，天一冷就泛灰，边角起口，最后整块掉下来。掉下来的砖不能再用，得回窑重烧。烧一块七天。\n\n我数了三天，没数清这城缺多少块。\n\n要补砖，先拆。死的砖不拆，新釉挂不住。这是学徒第一年就得记住的事。",
	},
	{
		"no": 2,
		"level": "eg_classic02",
		"title": "碎",
		"place": "坡上",
		"text": "一整片一起掉。\n\n掉的时候是碎的，七八块，声音很轻，像有人在很远的地方捏碎一块糖。\n\n碎砖扫起来，倒在城外的坡上。我见过那坡，白花花一片，像下过一场化不掉的雪。",
	},
	{
		"no": 3,
		"level": "eg_classic03",
		"title": "一口一口",
		"place": "斜街",
		"text": "不能急。\n\n收一口，它灰一档。灰到最深，边上才起口。想一步到位，它就当没听见。",
	},
	{
		"no": 4,
		"level": "eg_classic04",
		"title": "唯一的空",
		"place": "旧井",
		"text": "有时候一整面墙只剩一个空。\n\n别处的空不是你的。釉挂上去，第二天就让人铲了。这城的规矩就是这样，空归谁，砖就归谁。",
	},
	{
		"no": 5,
		"level": "eg_classic05",
		"title": "收口",
		"place": "钟楼",
		"text": "从外往里收。\n\n一圈一圈收干净，它自己会落。不是你提的，是它站不住了。",
	},
	{
		"no": 6,
		"level": "eg_classic06",
		"title": "落单",
		"place": "西墙",
		"text": "单独一块砖也是砖。\n\n一样会灰，一样会起口。别因为小，就当它不算数。",
	},
	{
		"no": 7,
		"level": "eg_classic07",
		"title": "数",
		"place": "窑口",
		"text": "上釉之前先数。\n\n数错了，第一块就白烧。窑门一开，七天的柴就烧进去了，这面窗也跟着空七天。",
	},
	{
		"no": 8,
		"level": "eg_classic08",
		"title": "圈",
		"place": "窗下",
		"text": "东家会拿炭笔在窗上圈一块。\n\n圈住的才是这趟活。别的再像也别碰，碰一次扣一块砖的工钱。",
	},
	{
		"no": 9,
		"level": "eg_classic09",
		"title": "把空占满",
		"place": "顶楼",
		"text": "看空、收空、拆片，说的是同一件事。\n\n把空占满。",
	},
]

const EPILOGUE: String = "第十天，东家来了。\n\n他摊开手，掌心是最后一块砖，砖底朝上。旧釉的水印还在那面，是一个人的名字，刮过，没刮净。\n\n「补上。」他说。\n\n我没补。\n\n那块砖我留在窗角，空着。空着，就一直有气。\n\n后来那面窗一直没补完。城里人说不好看。可它再没褪过色。"


static func count() -> int:
	return CHAPTERS.size()


static func by_index(i: int) -> Dictionary:
	if i < 0 or i >= CHAPTERS.size():
		return {}
	return (CHAPTERS[i] as Dictionary).duplicate(true)


static func index_of(level_id: String) -> int:
	if level_id == "":
		return -1
	for i in CHAPTERS.size():
		if str((CHAPTERS[i] as Dictionary).get("level", "")) == level_id:
			return i
	return -1


static func for_level(level_id: String) -> Dictionary:
	var i: int = index_of(level_id)
	return by_index(i)


## 第一章默认开放：0 关通关也能读引子和第一章。
static func unlocked_chapters(cleared_count: int) -> int:
	return clampi(cleared_count + 1, 1, CHAPTERS.size())


static func epilogue_open(cleared_count: int) -> bool:
	return cleared_count >= CHAPTERS.size()
