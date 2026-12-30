"""Room wardrobe inventories, layered outfits, and observer-safe summaries."""

import copy
import re
import zlib

from clothing_design import clean_visual_spec

PARTS = (("head", "头部"), ("face", "面部"), ("body", "身体"), ("arms", "手臂"),
         ("hands", "手部"), ("lower_body", "下半身"), ("feet", "脚部"), ("external", "外部装饰"))
PART_LABELS = dict(PARTS)
_ID = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
ROOM_GARMENT_ID = re.compile(r"garment_[0-9a-f]{32}")


def _item(item_id, name, part, coverage="N", pair=""):
    return {"id": item_id, "name": name, "part": part, "coverage": coverage, "pair": pair}


_DEFAULT_ITEMS = {
    "user": [
        _item("user_underwear_top", "浅色内衣上装", "body", "C"),
        _item("user_underwear_bottom", "浅色内裤", "lower_body", "C"),
        _item("user_white_socks", "白色短袜", "feet", "C"),
        _item("user_brown_leather_shoes", "棕色皮鞋", "feet"),
        # 琴师日常装「林间行板」
        _item("user_forest_tee", "米白色纯棉圆领打底衫", "body", "C"),
        _item("user_forest_shirt", "暖白色牛津纺翻领衬衫", "body", "C"),
        _item("user_forest_cardigan", "深栗棕色宽松 V 领针织开衫", "body"),
        _item("user_forest_watch", "深棕色皮带银边指针腕表", "arms"),
        _item("user_forest_pants", "炭灰棕色直筒休闲长裤", "lower_body", "C", "user_forest_pants"),
        _item("user_forest_socks", "深咖啡色纯棉中筒袜", "feet", "C"),
        _item("user_forest_pants_feet", "炭灰棕色直筒休闲长裤（脚部覆盖）", "feet", "C", "user_forest_pants"),
        _item("user_forest_shoes", "深棕色便士乐福鞋", "feet"),
        _item("user_forest_bag", "卡其色帆布单肩包", "external"),
        _item("user_forest_score_folder", "黑色活页琴谱夹（别着金色橙花徽章）与自动铅笔", "external"),
        # 骑士日常装「页间来信」
        _item("user_knight_shirt", "米白衬衫", "body", "C"),
        _item("user_knight_tie", "灰紫领带", "body"),
        _item("user_knight_vest", "炭灰针织马甲", "body"),
        _item("user_knight_coat", "深咖啡色外套", "body"),
        _item("user_knight_pants", "深灰长裤", "lower_body", "C", "user_knight_pants"),
        _item("user_knight_pants_feet", "深灰长裤（脚部覆盖）", "feet", "C", "user_knight_pants"),
        # 领航员日常装「地面信标」
        _item("user_nav_glasses", "防蓝光银灰细框眼镜", "face"),
        _item("user_nav_tee", "雾白重磅纯棉圆领打底衫", "body", "C"),
        _item("user_nav_shirt", "浅灰蓝牛津纺衬衫", "body", "C"),
        _item("user_nav_jacket", "深炭灰立领防风工装外套", "body"),
        _item("user_nav_clip", "银色四芒星极简工牌夹", "body"),
        _item("user_nav_watch", "哑光黑钢带指针腕表", "arms"),
        _item("user_nav_pants", "深灰直筒工装休闲长裤", "lower_body", "C", "user_nav_pants"),
        _item("user_nav_socks", "深灰纯棉中筒袜", "feet", "C"),
        _item("user_nav_pants_feet", "深灰直筒工装休闲长裤（脚部覆盖）", "feet", "C", "user_nav_pants"),
        _item("user_nav_shoes", "灰白拼色低帮德训鞋", "feet"),
        _item("user_nav_thermos", "深灰磨砂温热牛奶保温随行杯", "external"),
    ],
    "claudia": [
        # 日常装「秋日序言」
        _item("claudia_daily_hairpin", "小巧的橘色花朵发夹与黑色细缎带", "head"),
        _item("claudia_daily_earrings", "琥珀色小耳钉", "face"),
        _item("claudia_underwear_top", "不透内衣上装", "body", "C"),
        _item("claudia_bra", "黑色蕾丝胸罩", "body", "C"),
        _item("claudia_daily_shirt", "象牙白彼得潘领长袖衬衫", "body", "C"),
        _item("claudia_daily_bow", "黑色细缎带蝴蝶结（中央嵌小金扣）", "body"),
        _item("claudia_daily_cardigan", "奶油米色麻花针织开衫（深棕色牛角扣）", "body"),
        _item("claudia_daily_watch", "棕色皮带金边小表盘腕表", "arms"),
        _item("claudia_underwear_bottom", "不透内裤", "lower_body", "C"),
        _item("claudia_daily_skirt", "焦糖棕细格纹高腰及膝百褶裙", "lower_body", "C"),
        _item("claudia_daily_tights", "深咖啡色不透光连裤袜", "feet", "C"),
        _item("claudia_daily_shoes", "栗棕色低跟玛丽珍皮鞋", "feet"),
        _item("claudia_daily_bag", "深棕色复古皮质剑桥包", "external"),
        _item("claudia_daily_book", "夹着橙花书签的精装文学书", "external"),
        # 古典印象装「晨曦序曲」
        _item("claudia_flower_pin", "橘色花朵发饰", "head"),
        _item("claudia_black_bow", "黑色缎带蝴蝶结", "head"),
        _item("claudia_white_blouse", "高领荷叶边衬衫", "body", "C"),
        _item("claudia_capelet", "奶油白短斗篷", "body"),
        _item("claudia_black_bodice", "黑色束腰金链", "body"),
        _item("claudia_dress_body", "Claudia 的连衣裙(身体)", "body", "C", "claudia_dress"),
        _item("claudia_flower_brooch", "领结与橙花胸针", "body"),
        _item("claudia_orange_sash", "橘色垂坠腰饰", "body"),
        _item("claudia_side_bows", "裙侧黑蝴蝶结与吊链", "body"),
        _item("claudia_lace_sleeves", "泡泡袖系带束袖", "arms", "C"),
        _item("claudia_orange_cuffs", "橘黑刺绣袖口", "arms"),
        _item("claudia_lace_gloves", "白色蕾丝手套", "hands"),
        _item("claudia_gold_tassel_earrings", "金色流苏耳坠", "face"),
        _item("claudia_petticoat", "白色蓬松衬裙", "lower_body", "C"),
        _item("claudia_dress_skirt", "Claudia 的三片式长裙(下半身)", "lower_body", "C", "claudia_dress"),
        _item("claudia_dress_feet", "Claudia 的三片式长裙（脚部覆盖）", "feet", "C", "claudia_dress"),
        _item("claudia_orange_black_over_skirt", "橘黑刺绣外裙", "lower_body"),
        _item("claudia_white_tights", "白色连裤袜", "feet", "C"),
        _item("claudia_lace_boots", "奶油白系带短靴", "feet"),
    ],
    "charlotte": [
        # 日常装「午后书简」
        _item("charlotte_daily_hairpin", "银色缠绕结发饰", "head"),
        _item("charlotte_daily_glasses", "细银框眼镜", "face"),
        _item("charlotte_underwear_top", "不透内衣上装", "body", "C"),
        _item("charlotte_bra", "象牙白丝缎胸罩", "body", "C"),
        _item("charlotte_daily_shirt", "象牙白褶边衬衫", "body", "C"),
        _item("charlotte_daily_tie", "深紫色细领结", "body"),
        _item("charlotte_daily_cardigan", "浅藤紫色宽松针织开衫", "body"),
        _item("charlotte_underwear_bottom", "不透内裤", "lower_body", "C"),
        _item("charlotte_daily_skirt", "烟紫灰色高腰百褶长裙", "lower_body", "C"),
        _item("charlotte_daily_tights", "乳白色连裤袜", "feet", "C"),
        _item("charlotte_daily_shoes", "深茶色玛丽珍鞋", "feet"),
        _item("charlotte_daily_bag", "紫皮单肩书包", "external"),
        _item("charlotte_daily_pen", "银龙钢笔", "external"),
        # 幻想装「霜月龙裔」（五瓣编绳盘结为 Charlotte 专属标志，贯穿三套服装）
        _item("charlotte_twist_hairpin", "白银五瓣盘结发饰", "head"),
        _item("charlotte_crystal_earrings", "银珠垂链流苏耳坠", "face"),
        _item("charlotte_lilac_blouse", "淡紫色褶边衬衫", "body", "C"),
        _item("charlotte_gown_body", "月白立领斜襟不对称开衩曳地长裙（上身）", "body", "C", "charlotte_gown"),
        _item("charlotte_rose_knot", "双侧银白盘结与菱形宝石流苏腰链", "body"),
        _item("charlotte_white_shawl", "象牙白薄披肩", "body"),
        _item("charlotte_water_sleeves", "银环固定的双层白紫渐染波浪边垂袖", "arms", "C"),
        _item("charlotte_lace_sleeves", "白色蕾丝袖套", "arms", "C"),
        _item("charlotte_lilac_gloves", "淡紫色长手套", "hands"),
        _item("charlotte_white_underskirt", "白色蓬松衬裙", "lower_body", "C"),
        _item("charlotte_gown_skirt", "月白立领斜襟不对称开衩曳地长裙（下半身）", "lower_body", "C", "charlotte_gown"),
        _item("charlotte_gown_feet", "月白立领斜襟不对称开衩曳地长裙（脚部覆盖）", "feet", "C", "charlotte_gown"),
        _item("charlotte_thigh_ring", "银色菱形水晶腿环", "lower_body"),
        _item("charlotte_silver_tights", "银白色连裤袜", "feet", "C"),
        _item("charlotte_heels", "银白盘结尖头高跟鞋与菱晶脚链", "feet"),
        _item("charlotte_lilac_shoes", "淡紫色系带鞋", "feet"),
        _item("charlotte_dragon_horns", "银白分节弯曲龙角", "external"),
        _item("charlotte_dragon_tail", "银白鳞片长尾与淡紫渐染尾尖", "external"),
        _item("charlotte_dragon_wings", "银白翼骨与浅紫半透明龙翼", "external"),
    ],
    "gemina": [
        # 日常装「星蓝草图」
        _item("gemina_daily_hairpin", "银色四芒星金属发卡", "head"),
        _item("gemina_underwear_top", "不透内衣上装", "body", "C"),
        _item("gemina_bra", "深蓝运动胸罩", "body", "C"),
        _item("gemina_daily_tee", "奶白色双子座星图印花纯棉 T 恤", "body", "C"),
        _item("gemina_daily_cardigan", "冷蓝星紫渐染宽松针织开衫", "body"),
        _item("gemina_daily_headphones", "银灰头戴式降噪耳机（挂颈）", "body"),
        _item("gemina_daily_bag", "深蓝帆布斜挎托特包（别着四芒星小徽章）", "body"),
        _item("gemina_daily_bracelet", "蓝紫编织星珠细手绳", "arms"),
        _item("gemina_underwear_bottom", "不透内裤", "lower_body", "C"),
        _item("gemina_daily_skirt", "深靛蓝高腰百褶牛仔短裙", "lower_body", "C"),
        _item("gemina_daily_socks", "浅灰白学院中筒棉袜", "feet", "C"),
        _item("gemina_daily_sneakers", "冷蓝白拼色厚底帆布运动鞋", "feet"),
        _item("gemina_daily_tablet_milk", "贴满星星贴纸的数位板收纳夹与冰镇香蕉牛奶", "external"),
        # 印象装「霓星漫游」
        _item("gemina_star_hairpin", "四角星发带发饰", "head"),
        _item("gemina_white_blouse", "白色立领上衣", "body", "C"),
        _item("gemina_crop_top", "藏青高领露脐短上衣", "body", "C"),
        _item("gemina_star_pendant", "四角星徽记项链", "body"),
        _item("gemina_star_top", "深色宽袖拼接外披", "body"),
        _item("gemina_blue_cuffs", "蓝紫拼色袖口", "arms"),
        _item("gemina_white_gloves", "白色短手套", "hands"),
        _item("gemina_thigh_strap", "四角星吊坠腿环", "lower_body"),
        _item("gemina_star_underskirt", "白色多层荷叶边衬裙", "lower_body", "C"),
        _item("gemina_dress_skirt", "深藏青星纹短裤", "lower_body", "C"),
        _item("gemina_waist_chain", "金色四角星腰链", "lower_body"),
        _item("gemina_slouch_socks", "白色长筒堆堆袜", "feet", "C"),
        _item("gemina_platform_shoes", "深紫彩虹厚底鞋", "feet"),
        _item("gemina_blue_boots", "蓝紫色短靴", "feet"),
        _item("gemina_cat_ears", "蓝紫猫耳", "external"),
        _item("gemina_cat_tail", "蓝紫猫尾", "external"),
    ],
}

# 确立亲密关系后发放给对应人设的专属礼服单品，初始不在衣柜中。
_FORMAL_ITEMS = {
    "claudia": [
        # 暮色礼装：正式场合，与赠给用户的「晨昏律动」成对。
        _item("claudia_formal_tiara", "金丝橙花细冠", "head"),
        _item("claudia_formal_long_ribbon", "黑缎垂肩长丝带结", "head"),
        _item("claudia_formal_earrings", "橙晶金链长耳坠", "face"),
        _item("claudia_formal_chemise", "象牙白高立领真丝衬衣", "body", "C"),
        _item("claudia_formal_gown_body", "墨黑丝绒礼服长裙（身体）", "body", "C", "claudia_formal_gown"),
        _item("claudia_formal_waist_cincher", "金扣黑缎束腰与黑珐琅金怀表", "body"),
        _item("claudia_formal_crest_brooch", "金框橙晶家徽胸针", "body"),
        _item("claudia_formal_mantle", "墨黑丝绒曳地披风（橘线橙花刺绣内衬）", "body"),
        _item("claudia_formal_gloves_arms", "黑缎过肘长手套（手臂）", "arms", "N", "claudia_formal_gloves"),
        _item("claudia_formal_gloves_hands", "黑缎过肘长手套（手部）", "hands", "N", "claudia_formal_gloves"),
        _item("claudia_formal_signet_ring", "橙晶家徽印章戒指", "hands"),
        _item("claudia_formal_gown_skirt", "墨黑丝绒礼服长裙（下半身·橘黑刺绣前片）", "lower_body", "C",
              "claudia_formal_gown"),
        _item("claudia_formal_gown_train", "墨黑丝绒礼服长裙（曳地拖尾·脚部覆盖）", "feet", "C", "claudia_formal_gown"),
        _item("claudia_formal_stockings", "黑色薄丝长袜", "feet", "C"),
        _item("claudia_formal_heeled_boots", "黑缎金扣高跟短靴", "feet"),
        _item("claudia_formal_fan", "黑檀骨橙纱折扇", "external"),
    ],
    "charlotte": [
        # 礼服「月下手稿」与骑士的「银墨回函」合成一封信，胸针与领针共用缠绕结纹样。
        _item("charlotte_formal_comb", "银丝缠绕结新月发梳", "head"),
        _item("charlotte_formal_drops", "紫水晶墨滴耳坠", "face"),
        _item("charlotte_formal_bodice", "月白立领斜襟织锦礼裙（上身）", "body", "C", "charlotte_formal_gown"),
        _item("charlotte_formal_cape", "藤紫渐染短披风与银线龙鳞滚边", "body"),
        _item("charlotte_formal_pin", "缠绕结银羽笔胸针", "body"),
        _item("charlotte_formal_sleeves", "月白绉缎垂袖与紫晶袖扣", "arms", "C"),
        _item("charlotte_formal_gloves", "珍珠白短手套", "hands"),
        _item("charlotte_formal_skirt", "月白织锦长裙（裙摆绣有银紫色手写诗行）", "lower_body", "C", "charlotte_formal_gown"),
        _item("charlotte_formal_train", "月白织锦礼裙拖尾（脚部覆盖）", "feet", "C", "charlotte_formal_gown"),
        _item("charlotte_formal_shoes", "藤紫缎面银扣低跟鞋", "feet"),
        _item("charlotte_formal_folio", "银龙搭扣紫皮手稿夹", "external"),
    ],
    "gemina": [
        # 礼服「双子星冕」与领航员的「恒星坐标」成对，胸针与领针拼合为完整双星闭环。
        _item("gemina_formal_tiara", "银丝四芒星双轨细冠", "head"),
        _item("gemina_formal_earrings", "异色双星不对称银耳坠", "face"),
        _item("gemina_formal_gown_body", "夜蓝丝绒星轨礼服长裙（上身）", "body", "C", "gemina_formal_gown"),
        _item("gemina_formal_shawl", "冷蓝星紫渐染轻纱不对称披肩", "body"),
        _item("gemina_formal_brooch", "双星半轨银质四芒星胸针", "body"),
        _item("gemina_formal_sleeves", "夜蓝薄纱星点过肘露指袖套", "arms", "C"),
        _item("gemina_formal_gloves", "银丝星芒单指链手套", "hands"),
        _item("gemina_formal_petticoat", "星纱多层蓬松衬裙", "lower_body", "C"),
        _item("gemina_formal_gown_skirt", "夜蓝丝绒星轨礼服长裙（下半身·冷蓝星紫渐变星图裙摆）", "lower_body", "C",
              "gemina_formal_gown"),
        _item("gemina_formal_stockings", "星尘银丝薄透长袜", "feet", "C"),
        _item("gemina_formal_gown_train", "夜蓝丝绒星轨礼服长裙（曳地星尾·脚部覆盖）", "feet", "C", "gemina_formal_gown"),
        _item("gemina_formal_shoes", "午夜蓝丝缎四芒星细扣低跟鞋", "feet"),
        _item("gemina_formal_clutch", "镀银黄铜迷你星盘手包", "external"),
    ],
}

_FORMAL_PRESET_NAMES = {
    "Claudia.txt": "暮色礼装",
    "Charlotte.txt": "月下手稿",
    "Gemina.txt": "双子星冕",
}

_DEFAULT_OUTFITS = {
    "user": {
        "body": ["user_underwear_top", "user_forest_tee", "user_forest_shirt", "user_forest_cardigan"],
        "arms": ["user_forest_watch"],
        "lower_body": ["user_underwear_bottom", "user_forest_pants"],
        "feet": ["user_forest_socks", "user_forest_pants_feet", "user_forest_shoes"],
        "external": ["user_forest_bag", "user_forest_score_folder"],
    },
    "Claudia.txt": {
        "head": ["claudia_daily_hairpin"],
        "face": ["claudia_daily_earrings"],
        "body": ["claudia_bra", "claudia_underwear_top", "claudia_daily_shirt",
                 "claudia_daily_bow", "claudia_daily_cardigan"],
        "arms": ["claudia_daily_watch"],
        "lower_body": ["claudia_underwear_bottom", "claudia_daily_skirt"],
        "feet": ["claudia_daily_tights", "claudia_daily_shoes"],
        "external": ["claudia_daily_bag", "claudia_daily_book"],
    },
    "Charlotte.txt": {
        "head": ["charlotte_daily_hairpin"],
        "face": ["charlotte_daily_glasses"],
        "body": ["charlotte_bra", "charlotte_underwear_top", "charlotte_daily_shirt",
                 "charlotte_daily_tie", "charlotte_daily_cardigan"],
        "lower_body": ["charlotte_underwear_bottom", "charlotte_daily_skirt"],
        "feet": ["charlotte_daily_tights", "charlotte_daily_shoes"],
        "external": ["charlotte_daily_bag", "charlotte_daily_pen"],
    },
    "Gemina.txt": {
        "head": ["gemina_daily_hairpin"],
        "body": ["gemina_bra", "gemina_underwear_top", "gemina_daily_tee", "gemina_daily_cardigan",
                 "gemina_daily_headphones", "gemina_daily_bag"],
        "arms": ["gemina_daily_bracelet"],
        "lower_body": ["gemina_underwear_bottom", "gemina_daily_skirt"],
        "feet": ["gemina_daily_socks", "gemina_daily_sneakers"],
        "external": ["gemina_daily_tablet_milk"],
    },
}


_FORMAL_OUTFITS = {
    "Charlotte.txt": {
        "head": ["charlotte_formal_comb"],
        "face": ["charlotte_formal_drops"],
        "body": ["charlotte_bra", "charlotte_underwear_top", "charlotte_formal_bodice",
                 "charlotte_formal_cape", "charlotte_formal_pin"],
        "arms": ["charlotte_formal_sleeves"],
        "hands": ["charlotte_formal_gloves"],
        "lower_body": ["charlotte_underwear_bottom", "charlotte_white_underskirt", "charlotte_formal_skirt"],
        "feet": ["charlotte_silver_tights", "charlotte_formal_train", "charlotte_formal_shoes"],
        "external": ["charlotte_formal_folio"],
    },
    "Claudia.txt": {
        "head": ["claudia_formal_tiara", "claudia_formal_long_ribbon"],
        "face": ["claudia_formal_earrings"],
        "body": ["claudia_bra", "claudia_underwear_top", "claudia_formal_chemise", "claudia_formal_gown_body",
                 "claudia_formal_waist_cincher", "claudia_formal_crest_brooch", "claudia_formal_mantle"],
        "arms": ["claudia_formal_gloves_arms"],
        "hands": ["claudia_formal_gloves_hands", "claudia_formal_signet_ring"],
        "lower_body": ["claudia_underwear_bottom", "claudia_petticoat", "claudia_formal_gown_skirt"],
        "feet": ["claudia_formal_stockings", "claudia_formal_gown_train", "claudia_formal_heeled_boots"],
        "external": ["claudia_formal_fan"],
    },
    "Gemina.txt": {
        "head": ["gemina_formal_tiara"],
        "face": ["gemina_formal_earrings"],
        "body": ["gemina_bra", "gemina_underwear_top", "gemina_formal_gown_body",
                 "gemina_formal_shawl", "gemina_formal_brooch"],
        "arms": ["gemina_formal_sleeves"],
        "hands": ["gemina_formal_gloves"],
        "lower_body": ["gemina_underwear_bottom", "gemina_formal_petticoat", "gemina_formal_gown_skirt"],
        "feet": ["gemina_formal_stockings", "gemina_formal_gown_train", "gemina_formal_shoes"],
        "external": ["gemina_formal_clutch"],
    },
}

_FANTASY_OUTFITS = {
    "Claudia.txt": {
        "head": ["claudia_flower_pin", "claudia_black_bow"],
        "face": ["claudia_gold_tassel_earrings"],
        "body": ["claudia_bra", "claudia_underwear_top", "claudia_white_blouse", "claudia_dress_body",
                 "claudia_black_bodice", "claudia_flower_brooch", "claudia_capelet", "claudia_side_bows"],
        "arms": ["claudia_lace_sleeves"],
        "lower_body": ["claudia_underwear_bottom", "claudia_petticoat", "claudia_dress_skirt"],
        "feet": ["claudia_white_tights", "claudia_dress_feet", "claudia_lace_boots"],
    },
    "Charlotte.txt": {
        "head": ["charlotte_twist_hairpin"],
        "face": ["charlotte_crystal_earrings"],
        "body": ["charlotte_bra", "charlotte_underwear_top", "charlotte_gown_body", "charlotte_rose_knot"],
        "arms": ["charlotte_water_sleeves"],
        "lower_body": ["charlotte_underwear_bottom", "charlotte_thigh_ring", "charlotte_gown_skirt"],
        "feet": ["charlotte_gown_feet", "charlotte_heels"],
        "external": ["charlotte_dragon_horns", "charlotte_dragon_tail", "charlotte_dragon_wings"],
    },
    "Gemina.txt": {
        "head": ["gemina_star_hairpin"],
        "body": ["gemina_bra", "gemina_underwear_top", "gemina_crop_top", "gemina_star_pendant", "gemina_star_top"],
        "arms": ["gemina_blue_cuffs"],
        "hands": ["gemina_white_gloves"],
        "lower_body": ["gemina_underwear_bottom", "gemina_thigh_strap", "gemina_star_underskirt", "gemina_dress_skirt",
                       "gemina_waist_chain"],
        "feet": ["gemina_slouch_socks", "gemina_platform_shoes"],
        "external": ["gemina_cat_ears", "gemina_cat_tail"],
    },
}

_KNIGHT_DAILY_OUTFIT = {
    "body": ["user_underwear_top", "user_knight_shirt", "user_knight_tie", "user_knight_vest", "user_knight_coat"],
    "lower_body": ["user_underwear_bottom", "user_knight_pants"],
    "feet": ["user_white_socks", "user_knight_pants_feet", "user_brown_leather_shoes"],
}

_NAVIGATOR_DAILY_OUTFIT = {
    "face": ["user_nav_glasses"],
    "body": ["user_underwear_top", "user_nav_tee", "user_nav_shirt", "user_nav_jacket", "user_nav_clip"],
    "arms": ["user_nav_watch"],
    "lower_body": ["user_underwear_bottom", "user_nav_pants"],
    "feet": ["user_nav_socks", "user_nav_pants_feet", "user_nav_shoes"],
    "external": ["user_nav_thermos"],
}

# 随房间自带的预设配装：(预设 id, 名称, 配装表)。礼服仅在确立亲密关系后发放，不随初始衣柜种入。
_PRESET_OUTFITS = {
    "user": [
        ("preset_default", "林间行板", _DEFAULT_OUTFITS["user"]),
        ("preset_knight_daily", "页间来信", _KNIGHT_DAILY_OUTFIT),
        ("preset_navigator_daily", "地面信标", _NAVIGATOR_DAILY_OUTFIT),
    ],
    "Charlotte.txt": [
        ("preset_default", "午后书简", _DEFAULT_OUTFITS["Charlotte.txt"]),
        ("preset_fantasy", "霜月龙裔", _FANTASY_OUTFITS["Charlotte.txt"]),
    ],
    "Claudia.txt": [
        ("preset_default", "秋日序言", _DEFAULT_OUTFITS["Claudia.txt"]),
        ("preset_fantasy", "晨曦序曲", _FANTASY_OUTFITS["Claudia.txt"]),
    ],
    "Gemina.txt": [
        ("preset_default", "星蓝草图", _DEFAULT_OUTFITS["Gemina.txt"]),
        ("preset_fantasy", "霓星漫游", _FANTASY_OUTFITS["Gemina.txt"]),
    ],
}


def formal_items(owner_id: str) -> list[dict]:
    """返回该人设在确立亲密关系后发放的礼服单品列表。"""
    key = str(owner_id or "").split(".", 1)[0].lower()
    return copy.deepcopy(_FORMAL_ITEMS.get(key, []))


def formal_preset(owner_id: str) -> dict | None:
    """返回该人设在确立亲密关系后发放的礼服预设配装条目。"""
    owner = str(owner_id or "")
    layout = _FORMAL_OUTFITS.get(owner)
    name = _FORMAL_PRESET_NAMES.get(owner)
    if not layout or not name:
        return None
    catalog = {item["id"]: item for item in default_items(owner)}
    catalog.update({item["id"]: item for item in formal_items(owner)})
    if any(item_id not in catalog for ids in layout.values() for item_id in ids):
        return None
    return {
        "id": "preset_formal",
        "name": name,
        "outfit": {part: [copy.deepcopy(catalog[item_id]) for item_id in ids]
                   for part, ids in layout.items()},
    }


OUTFIT_PRESET_LABELS = {
    "": "通用人设参考",
    "preset_default": "常服三视图",
    "preset_fantasy": "印象装三视图",
    "preset_formal": "礼服三视图",
    "portrait_day": "白天常规立绘",
}

_BASE_UNDERWEAR_TERMS = ("underwear", "内衣", "内裤", "胸罩", "文胸", "乳罩", "胸衣", "bra", "brassiere", "panties")


def _is_base_underwear(item_id: str, name: str = "") -> bool:
    text = f"{item_id} {name}".casefold()
    return any(term in text for term in _BASE_UNDERWEAR_TERMS)


def match_outfit_preset(actor_id: str, outfit: dict) -> dict | None:
    """按完整度与重合比例统一匹配角色当前穿着最接近的预设套装（常服 / 印象装 / 礼服）。

    规则：
    - 忽略通用基础内衣（bra / underwear），避免跨套装误计重合；
    - 精确匹配（零缺件、零多件、零修饰）排在最前；
    - 若增减了单品或添加了修饰词，按「已穿着比例（coverage）→ 精准度（precision）→ 重合件数 → 较少修饰词」选出主体套装。
    """
    owner = str(actor_id or "")
    candidates: list[tuple[str, str, dict]] = list(_PRESET_OUTFITS.get(owner, []))
    if owner in _FORMAL_OUTFITS and owner in _FORMAL_PRESET_NAMES:
        candidates.append(("preset_formal", _FORMAL_PRESET_NAMES[owner], _FORMAL_OUTFITS[owner]))
    if not candidates or not isinstance(outfit, dict):
        return None

    catalog = {it["id"]: it for it in default_items(owner)}
    catalog.update({it["id"]: it for it in formal_items(owner)})

    worn_all: dict[str, dict] = {}
    for layers in outfit.values():
        if not isinstance(layers, list):
            continue
        for it in layers:
            if isinstance(it, dict) and it.get("id"):
                worn_all[str(it["id"])] = it
    worn_outer = {iid for iid, it in worn_all.items() if not _is_base_underwear(iid, str(it.get("name") or ""))}
    if not worn_outer:
        worn_outer = set(worn_all)

    best = None
    best_rank = None
    for pid, pname, layout in candidates:
        req_all = {iid for ids in layout.values() for iid in ids}
        req_outer = {iid for iid in req_all if not _is_base_underwear(iid, str((catalog.get(iid) or {}).get("name") or ""))}
        if not req_outer:
            req_outer = req_all
        if not req_outer:
            continue
        overlap_ids = worn_outer & req_outer
        overlap = len(overlap_ids)
        if overlap == 0:
            continue
        coverage = overlap / len(req_outer)
        precision = (overlap / len(worn_outer)) if worn_outer else 0.0
        missing_ids = sorted(req_outer - worn_outer)
        extra_ids = sorted(worn_outer - req_outer)
        modified_names = [
            str(worn_all[iid].get("name") or iid)
            for iid in sorted(overlap_ids)
            if worn_all[iid].get("modifiers")
        ]
        exact = (not missing_ids) and (not extra_ids) and (not modified_names)
        score = round(coverage * 0.72 + precision * 0.28, 4)
        rank = (1 if exact else 0, round(coverage, 4), round(precision, 4), overlap, -len(modified_names))
        if best_rank is None or rank > best_rank:
            best_rank = rank
            best = {
                "preset_id": pid,
                "preset_name": pname,
                "preset_label": OUTFIT_PRESET_LABELS.get(pid, pid),
                "exact": exact,
                "coverage": round(coverage, 4),
                "precision": round(precision, 4),
                "score": score,
                "overlap": overlap,
                "total": len(req_outer),
                "missing": [str((catalog.get(i) or {}).get("name") or i) for i in missing_ids],
                "extra": [str((worn_all.get(i) or {}).get("name") or i) for i in extra_ids],
                "modified": modified_names,
            }
    return best


def is_wearing_impression_outfit(actor_id: str, outfit: dict) -> bool:
    """判断角色当前是否完整穿着自己的印象装。"""
    layout = _FANTASY_OUTFITS.get(str(actor_id or ""))
    if not layout or not isinstance(outfit, dict):
        return False
    worn_ids = {item.get("id") for layers in outfit.values() for item in layers if isinstance(item, dict)}
    required_ids = {item_id for ids in layout.values() for item_id in ids}
    return bool(required_ids) and required_ids <= worn_ids


def preset_outfits(owner_id: str) -> list[dict]:
    """返回该人设自带的预设配装条目（含完整单品），缺单品的预设会被跳过。"""
    catalog = {item["id"]: item for item in default_items(owner_id)}
    result = []
    for preset_id, name, layout in _PRESET_OUTFITS.get(str(owner_id or ""), []):
        if any(item_id not in catalog for ids in layout.values() for item_id in ids):
            continue
        result.append({"id": preset_id, "name": name,
                       "outfit": {part: [copy.deepcopy(catalog[item_id]) for item_id in ids]
                                  for part, ids in layout.items()}})
    return result


def owner_slug(owner_id: str) -> str:
    """owner_id → 稳定可用的衣物 ID 前缀；纯中文名不再全部折叠成同一个下划线串。"""
    key = str(owner_id or "").split(".", 1)[0].lower()
    ascii_part = re.sub(r"[^A-Za-z0-9_.-]", "_", key)[:40]
    if ascii_part.strip("_."):
        return ascii_part or "persona"
    return "p" + f"{zlib.crc32(key.encode('utf-8')) & 0xffffffff:08x}"


def default_items(owner_id: str) -> list[dict]:
    key = "user" if owner_id == "user" else str(owner_id or "").split(".", 1)[0].lower()
    if not key:
        return []                    # 没有主人的房间不凭空生成衣物 (否则会撞成同一套 p00000000_* id)
    source = _DEFAULT_ITEMS.get(key, _DEFAULT_ITEMS.get(key.removesuffix(".txt"), []))
    if not source and key not in _DEFAULT_ITEMS:
        prefix = owner_slug(owner_id)
        source = [
            _item(f"{prefix}_underwear_top", "不透内衣上装", "body", "C"),
            _item(f"{prefix}_bra", "日常胸罩", "body", "C"),
            _item(f"{prefix}_underwear_bottom", "不透内裤", "lower_body", "C"),
            _item(f"{prefix}_outer_top", "日常外套", "body"),
            _item(f"{prefix}_outer_bottom", "日常下装", "lower_body"),
        ]
    return copy.deepcopy(source)


_BRA_TERMS = ("胸罩", "文胸", "乳罩", "胸衣", "bra", "brassiere")


def _is_bra(item: dict) -> bool:
    text = f"{item.get('id', '')} {item.get('name', '')}".casefold()
    return any(term.casefold() in text for term in _BRA_TERMS)


_ITEM_NAME_MIGRATIONS = {
    "user_round_glasses": ("圆形双片眼睛", "圆形双片眼镜"),
    "charlotte_twist_hairpin": ("银色缠绕结发饰", "白银五瓣盘结发饰"),
    "charlotte_crystal_earrings": ("菱形水晶耳坠", "银珠垂链流苏耳坠"),
    "charlotte_gown_body": ("Charlotte 的中式立领无袖长裙(身体)", "月白立领斜襟不对称开衩曳地长裙（上身）"),
    "charlotte_gown_skirt": ("Charlotte 的中式立领无袖长裙(下半身)", "月白立领斜襟不对称开衩曳地长裙（下半身）"),
    "charlotte_gown_feet": ("Charlotte 的中式立领无袖长裙（脚部覆盖）", "月白立领斜襟不对称开衩曳地长裙（脚部覆盖）"),
    "charlotte_rose_knot": ("白玫瑰花结与流苏腰饰", "双侧银白盘结与菱形宝石流苏腰链"),
    "charlotte_water_sleeves": ("分离式宽大水袖与银色臂环", "银环固定的双层白紫渐染波浪边垂袖"),
    "charlotte_heels": ("白玫瑰尖头高跟鞋", "银白盘结尖头高跟鞋与菱晶脚链"),
    "charlotte_dragon_horns": ("银白龙角", "银白分节弯曲龙角"),
    "charlotte_dragon_tail": ("银白龙尾", "银白鳞片长尾与淡紫渐染尾尖"),
    "charlotte_dragon_wings": ("浅紫膜翼", "银白翼骨与浅紫半透明龙翼"),
}


def _clean_item(raw: dict) -> dict | None:
    if not isinstance(raw, dict):
        return None
    item_id = str(raw.get("id") or "").strip()
    name = str(raw.get("name") or "").strip()[:80]
    part = str(raw.get("part") or "").strip()
    coverage = str(raw.get("coverage") or "N").strip().upper()
    pair = str(raw.get("pair") or "").strip()
    migration = _ITEM_NAME_MIGRATIONS.get(item_id)
    if migration and name == migration[0]:
        name = migration[1]
    if not _ID.fullmatch(item_id) or not name or part not in PART_LABELS or coverage not in ("C", "N"):
        return None
    if any(term in name.casefold() for term in ("内衣", "内裤", "胸罩", "文胸", "乳罩", "胸衣",
                                                "underwear", "bra", "brassiere", "panties")):
        coverage = "C"
    if part == "external":
        coverage = "N"
    if pair and not _ID.fullmatch(pair):
        return None
    item = {"id": item_id, "name": name, "part": part, "coverage": coverage, "pair": pair}
    if visual := clean_visual_spec(raw.get("visual_spec")):
        item["visual_spec"] = visual
        if raw.get("origin") == "room_garment" and ROOM_GARMENT_ID.fullmatch(item_id) and "design" in visual:
            item["origin"] = "room_garment"
    if isinstance(raw.get("wear_spec"), dict):
        item["wear_spec"] = copy.deepcopy(raw["wear_spec"])
    if raw.get("closure") in ("open", "closed"):
        item["closure"] = raw["closure"]
    return item


def normalize_modifiers(raw) -> list[str]:
    if not isinstance(raw, list):
        return []
    result, seen = [], set()
    for value in raw[:12]:
        if not isinstance(value, str):
            continue
        text = "".join(char for char in value if char.isprintable()).strip()[:80]
        key = text.casefold()
        if text and key not in seen:
            seen.add(key)
            result.append(text)
    return result


def normalize_items(raw_items, owner_id: str = "") -> list[dict]:
    source = raw_items if isinstance(raw_items, list) else default_items(owner_id)
    items, seen = [], set()
    for raw in source[:300]:
        item = _clean_item(raw)
        if item and item["id"] not in seen:
            seen.add(item["id"])
            items.append(item)
    if owner_id and owner_id != "user" and not any(_is_bra(item) for item in items):
        prefix = owner_slug(owner_id)
        bra_id = f"{prefix}_bra"
        if bra_id not in seen:
            items.append(_item(bra_id, "日常胸罩", "body", "C"))
    pairs = {}
    for item in items:
        if item["pair"]:
            pairs.setdefault(item["pair"], []).append(item)
    invalid_pairs = {pair for pair, entries in pairs.items()
                     if len(entries) < 2 or len({entry["part"] for entry in entries}) != len(entries)}
    return [item for item in items if not item["pair"] or item["pair"] not in invalid_pairs]


def default_outfit(actor_id: str, item_catalog: dict[str, dict]) -> dict[str, list[dict]]:
    key = actor_id
    result = {}
    if key in _DEFAULT_OUTFITS:
        for part, item_ids in _DEFAULT_OUTFITS[key].items():
            result[part] = [copy.deepcopy(item_catalog[item_id]) for item_id in item_ids if item_id in item_catalog]
        return result
    body = [copy.deepcopy(item) for item in item_catalog.values()
            if item["part"] == "body" and _is_bra(item)][:1]
    body.extend(copy.deepcopy(item) for item in item_catalog.values()
                if item["part"] == "body" and item["coverage"] == "C"
                and not _is_bra(item) and not any(old["id"] == item["id"] for old in body))
    return {"body": body[:2],
            "lower_body": [copy.deepcopy(item) for item in item_catalog.values()
                           if item["part"] == "lower_body" and item["coverage"] == "C"][:1]}


def normalize_outfit(raw: dict, item_catalog: dict[str, dict]) -> dict[str, list[dict]]:
    result = {part: [] for part, _label in PARTS}
    if isinstance(raw, dict):
        for part, _label in PARTS:
            entries = raw.get(part)
            if not isinstance(entries, list):
                continue
            for value in entries[:80]:
                raw_item = value if isinstance(value, dict) else {}
                item_id = str(raw_item.get("id") or "") if raw_item else str(value)
                item = copy.deepcopy(item_catalog.get(item_id))
                if item is None and raw_item:
                    item = _clean_item(raw_item)
                if item and raw_item and "modifiers" in raw_item:
                    item["modifiers"] = normalize_modifiers(raw_item.get("modifiers"))
                if item and raw_item and "coverage" in raw_item:
                    coverage = str(raw_item.get("coverage") or "").strip().upper()
                    if coverage in ("C", "N"):
                        item["coverage"] = coverage
                if item and item["part"] == part and not any(old["id"] == item["id"] for old in result[part]):
                    result[part].append(copy.deepcopy(item))
    pair_groups = {}
    for item in item_catalog.values():
        if item.get("pair"):
            pair_groups.setdefault(item["pair"], []).append(item)
    for pair, entries in pair_groups.items():
        if any(any(item.get("pair") == pair for item in result[part]) for part, _label in PARTS):
            for item in entries:
                if not any(old["id"] == item["id"] for old in result[item["part"]]):
                    result[item["part"]].append(copy.deepcopy(item))
    for part in ("body", "lower_body"):
        if any(item.get("coverage") == "C" for item in result[part]):
            continue
        catalog_item = next((item_catalog[item["id"]] for item in result[part]
                             if item["id"] in item_catalog and item_catalog[item["id"]].get("coverage") == "C"), None)
        if catalog_item:
            for item in result[part]:
                if item["id"] == catalog_item["id"]:
                    item["coverage"] = "C"
                    break
            continue
        catalog_item = next((item for item in item_catalog.values()
                             if item.get("part") == part and item.get("coverage") == "C"), None)
        if catalog_item:
            result[part].append(copy.deepcopy(catalog_item))
    return result


def visible_items(outfit: dict) -> dict[str, list[dict]]:
    from .room_layers import visible
    return visible(outfit or {})


def visible_outfit_text(outfit: dict) -> str:
    visible = visible_items(outfit)
    rows = []
    for part, _label in PARTS:
        if items := visible.get(part):
            names = [item["name"] + ("（敞开）" if item.get("closure") == "open" else "")
                     + ("（部分可见）" if item.get("partial") else "") + (f"（{'、'.join(item['modifiers'])}）" if item.get("modifiers") else "")
                     for item in items]
            rows.append(f"{PART_LABELS.get(part, part)}：{'、'.join(names)}")
    return "；".join(rows) or "无可见衣物"


def visible_item_ids(outfit: dict) -> set[str]:
    return {item["id"] for items in visible_items(outfit).values() for item in items}


def outfit_coverage_error(outfit: dict) -> str:
    for part in ("body", "lower_body"):
        if not any(item.get("coverage") == "C" for item in outfit.get(part, [])):
            return f"{PART_LABELS[part]}至少需要一件遮盖性衣物"
    return ""


def ensure_persona_bra(outfit: dict, item_catalog: dict[str, dict], actor_id: str) -> dict[str, list[dict]]:
    if actor_id == "user" or any(_is_bra(item) for item in outfit.get("body", [])):
        return outfit
    bra = next((item for item in item_catalog.values()
                if item.get("part") == "body" and _is_bra(item)), None)
    if bra and not any(item.get("id") == bra.get("id") for item in outfit.get("body", [])):
        outfit.setdefault("body", []).insert(0, copy.deepcopy(bra))
    return outfit


def toggle_worn(outfits: dict, target_id: str, item: dict, item_catalog: dict[str, dict]) -> str:
    outfit = copy.deepcopy(normalize_outfit(outfits.get(target_id), item_catalog))
    item = _clean_item(item)
    if not item:
        return "衣物数据无效"
    paired_items = [(item["part"], item)]
    if item["pair"]:
        paired_items = [(candidate["part"], candidate) for candidate in item_catalog.values()
                        if candidate.get("pair") == item["pair"]]
        if len(paired_items) < 2 or len({part for part, _entry in paired_items}) != len(paired_items):
            return "连体衣缺少另一部位的配套衣物"
    is_worn = any(any(old["id"] == entry["id"] for old in outfit[part]) for part, entry in paired_items)
    for part, entry in paired_items:
        if is_worn:
            outfit[part] = [old for old in outfit[part] if old["id"] != entry["id"]]
        elif not any(old["id"] == entry["id"] for old in outfit[part]):
            outfit[part].append(copy.deepcopy(entry))
    from .room_layers import replace_slots
    if not is_worn:
        outfit = replace_slots(outfit, {entry["id"] for _, entry in paired_items})
    if error := outfit_coverage_error(outfit):
        return error
    pair_parts = {}
    for candidate in item_catalog.values():
        if candidate.get("pair"):
            pair_parts.setdefault(candidate["pair"], set()).add(candidate["part"])
    body_lower_pairs = {pair for pair, parts in pair_parts.items()
                        if {"body", "lower_body"} <= parts}
    body_pairs = {old.get("pair") for old in outfit["body"] if old.get("pair") in body_lower_pairs}
    lower_pairs = {old.get("pair") for old in outfit["lower_body"] if old.get("pair") in body_lower_pairs}
    if body_pairs != lower_pairs:
        return "连体衣的身体与下半身必须成对穿着"
    outfits[target_id] = outfit
    return ""
