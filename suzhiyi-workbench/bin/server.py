#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
苏织意｜AI服装创作工作台 MCP App Server v3.0 (SEP-1865 / Antigravity MCP Apps)
核心升级：
1. 全量 6,436 款本地资产检索引擎 + 3D动作「按组聚合 (300组×5视角)」模式 + 收藏夹持久化
2. 智能实景光影匹配引擎 (根据冬季/泳装度假/晚宴礼服/居家/春夏秋/二次元自动匹配最佳实景，告别全员冬日街拍)
3. 持久化「AI直出作品库」：自动读取 苏织意工作台_AI直出图库 历史成片与配方元数据，支持一键回填三图参数与多任务并发队列
4. 支持 GET + POST JSON 双协议、画幅比例选择 (2:3 / 1:1 / 3:2)、以及小红书成品包一键 CDP 自动发布
"""

import base64
import io
import json
import mimetypes
import os
import re
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import uuid
import zlib
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from PIL import Image, ImageChops

if sys.platform == "win32":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
DATA_SNAPSHOT_DIR = PLUGIN_ROOT / "data"
APP_URI = "ui://suzhiyi/workbench.html"
LOCAL_PORT = int(os.environ.get("SUZHIYI_PORT") or 18788)
LOCAL_BASE = f"http://127.0.0.1:{LOCAL_PORT}"

HOME_DIR = Path.home()
LOCAL_CONFIG_FILE = HOME_DIR / ".gemini" / "config" / "suzhiyi-workbench.local.json"


def load_local_config() -> dict:
    try:
        if LOCAL_CONFIG_FILE.exists():
            return json.loads(LOCAL_CONFIG_FILE.read_text(encoding="utf-8")) or {}
    except Exception:
        pass
    return {}


def save_local_config(patch: dict) -> dict:
    cfg = load_local_config()
    cfg.update(patch)
    LOCAL_CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    LOCAL_CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return cfg


def get_yeelo_api_key() -> str:
    env_key = (os.environ.get("YEELO_API_KEY") or "").strip()
    if env_key:
        return env_key
    return str(load_local_config().get("yeeloApiKey") or "").strip()


def _discover_repo_root(cfg: dict) -> Path:
    candidates = []
    if os.environ.get("SUZHIYI_REPO_ROOT"):
        candidates.append(Path(os.environ["SUZHIYI_REPO_ROOT"]))
    if cfg.get("repoRoot"):
        candidates.append(Path(str(cfg["repoRoot"])))
    candidates.extend([
        PLUGIN_ROOT.parent,
        HOME_DIR / "ai-pose-studio",
        HOME_DIR / "Desktop" / "ai-pose-studio",
        HOME_DIR / "Documents" / "GitHub" / "ai-pose-studio",
        HOME_DIR / "Documents" / "ai-pose-studio",
        HOME_DIR / "Projects" / "ai-pose-studio",
        HOME_DIR / "code" / "ai-pose-studio",
    ])
    wb_root = HOME_DIR / "WorkBuddy"
    if wb_root.exists():
        for sub in sorted(wb_root.iterdir(), reverse=True):
            if sub.is_dir() and (sub / "github_assets_repo").exists():
                candidates.append(sub / "github_assets_repo")
    for c in candidates:
        try:
            if (c / "ai-pose-outfit-studio" / "references" / "costume-zh.json").exists():
                return c.resolve()
        except Exception:
            continue
    return (HOME_DIR / "ai-pose-studio").resolve()


def _discover_scratch_dir(cfg: dict) -> Path:
    if cfg.get("scratchDir"):
        p = Path(str(cfg["scratchDir"]))
        if p.exists():
            return p
    brain_root = HOME_DIR / ".gemini" / "antigravity" / "brain"
    if brain_root.exists():
        best_dir = None
        best_mtime = -1.0
        for conv in brain_root.iterdir():
            sc = conv / "scratch"
            if sc.is_dir():
                for sf in sc.glob("xhs_sync_*.json"):
                    mt = sf.stat().st_mtime
                    if mt > best_mtime:
                        best_mtime = mt
                        best_dir = sc
        if best_dir:
            return best_dir
    return DATA_SNAPSHOT_DIR


_INIT_CFG = load_local_config()
REPO_ROOT = _discover_repo_root(_INIT_CFG)
WORKSPACE_DIR = Path(str(_INIT_CFG["workspaceDir"])) if _INIT_CFG.get("workspaceDir") and Path(str(_INIT_CFG["workspaceDir"])).exists() else REPO_ROOT.parent
ASSETS_DIR = REPO_ROOT / "assets"
REFS_DIR = REPO_ROOT / "ai-pose-outfit-studio" / "references"
REPORTS_DIR = WORKSPACE_DIR / "reports"
SCRATCH_DIR = _discover_scratch_dir(_INIT_CFG)
DESKTOP_DIR = Path(str(_INIT_CFG["desktopDir"])) if _INIT_CFG.get("desktopDir") and Path(str(_INIT_CFG["desktopDir"])).exists() else (HOME_DIR / "Desktop")
XHS_MASTER_DIR = DESKTOP_DIR / "小红书_苏织意AI服装创作总库"
AI_OUTPUT_DIR = XHS_MASTER_DIR / "苏织意工作台_AI直出图库"
FAVORITES_FILE = AI_OUTPUT_DIR / "workbench_favorites.json"
STATE_META_FILE = AI_OUTPUT_DIR / "workbench_state.json"
DSH_CASES_PATH = HOME_DIR / ".dsh" / "dsh-imagegen" / "templates" / "canghe" / "cases.json"
XHS_SCRIPTS_DIR = HOME_DIR / ".workbuddy" / "skills" / "xiaohongshu-skills" / "scripts"

ALLOWED_ROOTS = [
    str(REPO_ROOT.resolve()).lower(),
    str(DESKTOP_DIR.resolve()).lower(),
    str(PLUGIN_ROOT.resolve()).lower(),
    str((HOME_DIR / ".gemini" / "antigravity" / "brain").resolve()).lower(),
    str((HOME_DIR / ".dsh").resolve()).lower(),
]

LIGHTING_MODES = [
    {
        "id": "auto",
        "name": "✨ 智能跟随服装风格自动配光 (推荐)",
        "tag": "AUTO LIGHT · 跟款配光",
        "grain": "iphone",
        "prompt": "",
    },
    {
        "id": "raw_dappled_iphone",
        "name": "📱 原相机随手拍 · 斑驳自然光比与树影落身",
        "tag": "RAW IPHONE · 零补光板",
        "grain": "iphone",
        "prompt": (
            "Shot handheld on a standard iPhone 15 26mm f/4.5 lens with realistic deeper street depth-of-field "
            "(background street details, curbs, and foliage remain partially recognizable, NOT creamy f/1.2 studio bokeh). "
            "Single unretouched real-world ambient/sunlight source ONLY — uneven mottled environmental shadows from overhead branches/eaves "
            "and real physical self-shadows (under hair bangs, brow, nose, chin, raised arm, and garment folds) fall naturally across her face, skin, and outfit "
            "with a realistic 3.5:1 light-to-shadow ratio; shadow areas remain genuinely dark and un-lifted, bright pavement patches show slight natural highlight clipping, "
            "subtle ISO 160 CMOS luminance micro-grain, casual slightly off-center handheld snapshot framing."
        ),
    },
    {
        "id": "overcast_documentary",
        "name": "☁️ 阴天街头漫射光 · 零逆光金边 · 极度去AI味",
        "tag": "OVERCAST · 阴天纪实",
        "grain": "iphone",
        "prompt": (
            "Raw candid street photograph on an overcast cloudy day (6200K cool-neutral ambient sky light). "
            "Complete absence of direct harsh sun, ZERO golden-hour backlight, ZERO glowing hair rim-light halo. "
            "Natural overhead sky light casts realistic downward ambient occlusion shadows under chin, collarbones, sleeves, and deep garment creases, "
            "with muted gritty urban street tones, f/5.0 deep depth-of-field, and natural ISO 250 sensor texture."
        ),
    },
    {
        "id": "harsh_sidelight",
        "name": "☀️ 午后/窗边斜侧硬光 · 明暗交界分明 · 暗部不提亮",
        "tag": "CHIAROSCURO · 硬朗侧光",
        "grain": "iphone",
        "prompt": (
            "Unfiltered oblique directional sunlight hitting from 65 degrees off-axis, creating a crisp chiaroscuro light-and-shadow split across face and garment. "
            "Sunlit side shows crisp natural fabric weave and hard cast shadows; shadow side of the face and body is left authentically dark with ZERO reflector bounce "
            "and ZERO HDR shadow lifting, casting a real dark elongated shadow on the ground/wall."
        ),
    },
    {
        "id": "direct_flash_ccd",
        "name": "⚡ 夜间/室内机顶直闪 · 背后真实硬投影 · 潮酷抓拍",
        "tag": "DIRECT FLASH · 直闪硬影",
        "grain": "film",
        "prompt": (
            "Raw candid point-and-shoot / iPhone on-camera direct Xenon flash snapshot in dim evening or indoor ambient light. "
            "Point-source frontal flash creates crisp dark drop-shadows right behind the subject against the wall/background, realistic flash falloff into a darker moody background, "
            "authentic skin specular highlights, and spontaneous snapshot energy."
        ),
    },
    {
        "id": "fuji_film_grain",
        "name": "🎞️ 富士胶片街拍 · 35mm银盐颗粒与深暗部呼吸感",
        "tag": "35MM FILM · 胶片颗粒",
        "grain": "film",
        "prompt": (
            "Authentic 35mm analog film street snapshot (Contax T2 38mm f/4, Fujifilm Classic Neg / Kodak Portra 400), "
            "organic silver-halide film grain, gentle highlight roll-off, rich deep un-lifted shadow density, "
            "slightly imperfect candid street moment with wind-tousled loose hairs, zero digital sharpening or HDR look."
        ),
    },
    {
        "id": "clean_catalog",
        "name": "📸 商业画册柔光 · 仅用于纯净电商详情页",
        "tag": "CATALOG · 干净电商光",
        "grain": "none",
        "prompt": (
            "Clean commercial fashion lookbook photograph with balanced natural daylight, clear garment details, and natural tonal contrast."
        ),
    },
]

SCENE_PRESETS = [
    {
        "id": "auto",
        "name": "✨ 智能跟随服装风格自动匹配实景 (28景轮换)",
        "tag": "跟款配景",
        "prompt": "",
    },
    {
        "id": "campus_redbrick",
        "name": "🏫 红砖大学连廊台阶与停靠单车林荫道",
        "tag": "学院甜酷JK",
        "prompt": "outside a weathered red-brick university arcade with worn stone steps, metal handrail, parked student commuter bicycles along the curb, and overhead campus tree branches casting uneven dappled shadows across the subject and walkway",
    },
    {
        "id": "bookstore_alley",
        "name": "📚 独立旧书店木框橱窗与街角海报栏",
        "tag": "学院文艺",
        "prompt": "in front of a lived-in independent neighborhood bookstore with dark wooden window frames, stacked books and street reflections in the glass, a weathered sidewalk bulletin board, and uneven natural street shade",
    },
    {
        "id": "tennis_bleacher",
        "name": "🎾 户外绿网球场铁丝网边与金属看台长椅",
        "tag": "元气学院运动",
        "prompt": "beside a real outdoor neighborhood green hardcourt tennis fence with chain-link wire mesh casting subtle criss-cross shadows, white court lines, a scuffed aluminum bench, and leafy trees behind the fence",
    },
    {
        "id": "underground_garage",
        "name": "🅿️ 地下车库水泥承重柱与黄黑减速带冷调抓拍",
        "tag": "酷飒机车皮衣",
        "prompt": "in a real gritty underground parking garage beside a painted concrete pillar with parking bay numbers, yellow-black floor markings, and a parked dark sedan in the mid-ground under raw overhead fluorescent tube lights",
    },
    {
        "id": "industrial_crosswalk",
        "name": "🏢 现代建筑清水混凝土街角与宽阔斑马线",
        "tag": "酷感高街摩登",
        "prompt": "at an urban architectural street corner beside raw board-formed concrete walls, steel bollards, faded white pedestrian crosswalk stripes on dark asphalt, and real city traffic depth",
    },
    {
        "id": "subway_exit",
        "name": "🚇 城市地铁口金属扶手阶梯与傍晚街头车流",
        "tag": "街头冷调纪实",
        "prompt": "by a real city metro entrance stairwell with brushed steel railings, tiled wall edge, concrete sidewalk slabs, and candid dusk commuter street atmosphere in the background",
    },
    {
        "id": "paris_sunlit",
        "name": "🏙️ 老城区梧桐街角米灰墙路沿与铁艺栏杆",
        "tag": "老钱风大衣街拍",
        "prompt": "on an ordinary lived-in city neighborhood sidewalk beside weathered cream plaster walls, wrought-iron railings, a parked commuter bicycle, concrete curb seams, and overhead plane-tree branches casting uneven mottled shade across the ground and subject",
    },
    {
        "id": "financial_plaza",
        "name": "🏛️ 写字楼旋转玻璃门外花岗岩台阶通勤街景",
        "tag": "智感职场通勤",
        "prompt": "outside a modern downtown office building plaza with matte granite steps, dark steel-and-glass revolving door reflections, concrete planters, and crisp real-world commuter daylight shadows",
    },
    {
        "id": "art_museum_courtyard",
        "name": "🖼️ 美术馆户外石灰岩几何长廊与利落建筑斜影",
        "tag": "极简高智感",
        "prompt": "in an understated contemporary art museum courtyard with textured travertine stone walls, angular architectural overhang casting a sharp diagonal shadow across the ground and subject, and minimal stone bench",
    },
    {
        "id": "hotel_porte_cochere",
        "name": "🛎️ 老牌酒店黄铜雨棚旋转门外石材车道",
        "tag": "千金皮草小香风",
        "prompt": "under the classic brass-trimmed canopy and stone driveway of an old-world city heritage hotel at dusk, warm practical entrance sconces mixing with cool twilight sky, dark stone Bollards and glass door reflections",
    },
    {
        "id": "bistro_terrace_dusk",
        "name": "🥂 傍晚街角餐酒馆藤编外摆椅与暖黄橱窗倒影",
        "tag": "法式千金微醺",
        "prompt": "outside a corner neighborhood French bistro terrace with woven rattan sidewalk chairs, small marble-top café table, warm tungsten glow spilling through glass windows onto cobblestone pavement",
    },
    {
        "id": "winter_snow",
        "name": "❄️ 冬日街边残雪马路牙子与枯枝冷调阳光",
        "tag": "冬日羽绒棉服",
        "prompt": "along an ordinary winter city sidewalk with patchy partially melted snow along the concrete curb, bare winter tree branches casting thin crisp shadows, and cold winter daylight",
    },
    {
        "id": "seoul_cafe",
        "name": "☕ 街边水泥风独立咖啡馆外木长椅与玻璃橱窗",
        "tag": "韩系Cleanfit",
        "prompt": "outside a real lived-in neighborhood coffee shop storefront with reflections of street life in the glass window, scuffed concrete steps, a low timber bench, and casual urban background depth",
    },
    {
        "id": "convenience_dusk",
        "name": "🏪 傍晚街角便利店暖白灯箱外人行道抓拍",
        "tag": "松弛生活夜拍",
        "prompt": "on a casual city sidewalk outside a neighborhood convenience store at blue-hour dusk, realistic cool-warm light spill from the storefront window onto the asphalt curb and metal guardrail",
    },
    {
        "id": "autumn_ginkgo",
        "name": "🍂 老社区落叶水泥小径与街边木椅斑驳树影",
        "tag": "早秋温柔针织",
        "prompt": "on an everyday weathered asphalt-and-stone neighborhood walkway with scattered irregular dry autumn leaves, a painted roadside curb, a wooden park bench, and real overhead tree branches casting uneven dappled shadows directly across part of the subject's arms, torso, and pavement",
    },
    {
        "id": "bakery_window",
        "name": "🥐 街角手作面包房暖木橱窗与午后斜阳台阶",
        "tag": "复古文艺慢生活",
        "prompt": "outside a cozy neighborhood artisan bakery with warm oak window frames, pastry racks faintly visible behind glass reflections, worn terracotta doorstep, and oblique afternoon street shadows",
    },
    {
        "id": "flower_shop_sidewalk",
        "name": "💐 街角鲜花店门口花桶遮阳篷与微风人行道",
        "tag": "法式茶歇碎花裙",
        "prompt": "on a lively neighborhood sidewalk beside a small corner florist shop with plastic and zinc buckets of fresh cut flowers by the door, canvas awning shadow, and dappled street sunlight",
    },
    {
        "id": "spring_garden",
        "name": "🌿 植物园青石台阶藤蔓矮墙与斑驳绿荫",
        "tag": "春夏清新森系",
        "prompt": "on weathered limestone garden steps beside an ivy-draped stone wall and lush unruly park foliage, real mottled leaf shadows falling across the steps and the subject's dress",
    },
    {
        "id": "park_jogging_track",
        "name": "🏃 城市公园林荫步道与草坪长椅晨光树影",
        "tag": "运动卫衣休闲",
        "prompt": "along a real city park footpath bordered by natural grass, mature shade trees, a painted wood-and-iron park bench, and crisp morning tree shadows across the path",
    },
    {
        "id": "rooftop_court",
        "name": "🏀 城市天台水泥露台围栏与开阔楼宇天际线",
        "tag": "街头元气潮酷",
        "prompt": "on an open urban rooftop concrete terrace with galvanized steel railing, weathered concrete floor seams, and real mid-rise apartment buildings under open sky in the background",
    },
    {
        "id": "record_store_street",
        "name": "💿 潮流买手街金属卷帘门与复古唱片店橱窗",
        "tag": "甜辣Y2K街头",
        "prompt": "along a trendy indie shopping alley beside a corrugated metal shutter, vintage vinyl record shop window stickers, streetlamp pole, and gritty asphalt sidewalk",
    },
    {
        "id": "luxury_lounge",
        "name": "🍷 昏暗质感小酒馆胡桃木吧台与暖黄壁灯阴影",
        "tag": "晚宴派对礼服",
        "prompt": "inside a dim moody neighborhood cocktail lounge beside a dark walnut bar counter and velvet booth, real glassware reflections, uneven warm tungsten wall sconces, and deep un-lit ambient room shadows",
    },
    {
        "id": "rooftop_night_terrace",
        "name": "🌃 城市夜景露台玻璃栏杆与远处霓虹灯火",
        "tag": "千金夜拍直闪",
        "prompt": "on an outdoor evening rooftop terrace beside a dark metal-and-glass balustrade, distant out-of-focus city street lights and apartment windows at night, cool night air atmosphere",
    },
    {
        "id": "cozy_bedroom",
        "name": "🪟 真实生活感卧室微乱亚麻床品与半掩纱帘窗光",
        "tag": "居家睡衣宅家",
        "prompt": "inside a real lived-in apartment bedroom beside a half-drawn linen curtain window, natural rumpled cotton bedding, oak floorboard, and directional window light casting real window-frame shadows",
    },
    {
        "id": "sunlit_sofa_rug",
        "name": "🛋️ 客厅奶油布艺沙发剑麻地毯与百叶窗条纹光",
        "tag": "松弛宅家午后",
        "prompt": "in a lived-in apartment living room beside a textured cream fabric sofa, woven jute rug, ceramic mug on a low wooden coffee table, and venetian blinds casting natural slatted sunlight shadows",
    },
    {
        "id": "riviera_beach",
        "name": "🌊 海边水泥防波堤细沙步道与真实海风浪花",
        "tag": "海岛海岸度假",
        "prompt": "along a real breezy coastal concrete seawall and textured sandy footpath beside choppy natural sea water, weathered guardrail, wind-blown hair strands, and raw coastal daylight",
    },
    {
        "id": "poolside_lounger",
        "name": "🏖️ 度假酒店洞石泳池畔白躺椅与棕榈树影",
        "tag": "泳池度假阳光",
        "prompt": "beside an outdoor travertine-stone resort swimming pool with canvas sun lounger, dappled palm frond shadows on wet stone tiles, and sparkling water reflections",
    },
    {
        "id": "jiangnan_courtyard",
        "name": "🎋 白墙黛瓦中式庭院竹影花窗与青石回廊",
        "tag": "新中式国风",
        "prompt": "in an authentic quiet Chinese courtyard corridor with weathered whitewashed walls, dark timber columns, bluestone paving, and natural bamboo leaf shadows falling across the wall and subject",
    },
    {
        "id": "studio_grey",
        "name": "🪞 买手店试衣间白灰微肌理墙面侧窗自然光",
        "tag": "室内自然窗光",
        "prompt": "in front of an ordinary matte off-white plaster fitting-room wall with subtle wall paint texture, wooden floor baseboard, and directional side window light casting a real soft shadow on the wall",
    },
]

FEATURED_COSTUME_NOTES = {
    "XHS-0002": {
        "badge": "✅ 工作台④已发 (6b121dc3)",
        "noteTitle": "手搓AI女装工作台④！2.5倍镜筛废片",
        "fabricAnchor": "暖焦糖哑光磨毛帆布麂皮感巴恩风工装夹克 + 深咖宽坑条灯芯绒拼领 + 复古水洗微喇牛仔长裤",
        "structureAnchor": "胸前浮雕金币细项链 + 门襟与双翻盖口袋银色四合扣 + 右肩黄铜日字扣深咖皮包 + 金方扣腰带 + 三道杠生胶底德训鞋",
        "negativeAnchor": "避免丢失口袋四合扣、避免金币吊坠糊成铁片、避免死白抠图假背景",
        "priority": 111,
    },
    "XHS-0017": {
        "badge": "✅ 工作台④已发 (6b121dc3)",
        "noteTitle": "手搓AI女装工作台④！2.5倍镜筛废片",
        "fabricAnchor": "深炭灰细腻羊绒V领针织开衫 + 浅冷灰挺括纯棉衬衫叠穿 + 中灰精纺羊毛百褶过膝半裙",
        "structureAnchor": "6颗深色牛角扣 + 外露浅灰尖领与袖口及弧形下摆 + 利落刀褶中裙 + 脚踝搭扣哑光黑及膝骑士靴",
        "negativeAnchor": "避免衬衫领口袖口吞没、避免百褶裙褶皱粘连、避免靴筒泛塑料光",
        "priority": 110,
    },
    "XHS-0009": {
        "badge": "✅ 第31篇已发 (6b113557)",
        "noteTitle": "AI五金蕾丝总画糊？这4组锁版词直接抄",
        "fabricAnchor": "香槟金宋锦牡丹暗花立领马甲（织锦凹凸肌理零黄塑料反光）+ 象牙白真丝灯笼袖衬衫 + 高腰黑色垂感西装阔腿裤",
        "structureAnchor": "门襟正中3道对称金丝如意盘扣 + 左胸悬挂青白玉平安扣配米白丝穗 + 灯笼袖高袖克夫金扣 + 黑色马衔扣尖头单鞋",
        "negativeAnchor": "避免盘扣粘连变形、避免漏掉左胸玉佩流苏、避免影棚假逆光金边",
        "priority": 109,
    },
    "XHS-0010": {
        "badge": "✅ 第31篇已发 (6b113557)",
        "noteTitle": "AI五金蕾丝总画糊？这4组锁版词直接抄",
        "fabricAnchor": "复古做旧黑棕擦色机车皮夹克 + 象牙白四层水溶钩花镂空蕾丝蛋糕长裙（镂空网眼透底清晰零白纸糊团）",
        "structureAnchor": "翻领4颗银色四合扣 + 斜拉链 + 右侧垂挂打孔皮带与左侧银方扣 + 双层银项链 + 厚底系带马丁靴",
        "negativeAnchor": "避免蕾丝糊成实心白布、避免丢掉垂挂皮带五金、避免漆皮油光",
        "priority": 108,
    },
    "XHS-0012": {
        "badge": "✅ 第31篇已发 (6b113557)",
        "noteTitle": "AI五金蕾丝总画糊？这4组锁版词直接抄",
        "fabricAnchor": "奶白色哑光宽绗缝泡芙短羽绒 + 蓬松大狐狸毛帽领（毛针分明）+ 粗针织流苏长围巾",
        "structureAnchor": "围巾捻度流苏穗子 + 右下摆弹力抽绳扣 + 浅灰毛呢百褶短裙 + 奶白堆堆袜配毛口厚底雪地靴",
        "negativeAnchor": "避免毛领塑料结块、避免吞掉右下摆抽绳扣、避免气球鼓胀感",
        "priority": 107,
    },
    "XHS-0018": {
        "badge": "✅ 第31篇已发 (6b113557)",
        "noteTitle": "AI五金蕾丝总画糊？这4组锁版词直接抄",
        "fabricAnchor": "美拉德焦糖擦色做旧真皮机车夹克 + 燕麦色连帽卫衣 + 复古泥染猫须阔腿牛仔裤",
        "structureAnchor": "银扣翻领与斜拉链 + 右腰垂挂打孔皮带头 + 外翻帽兜配胸前两根等长帽绳 + 复古厚底老爹鞋",
        "negativeAnchor": "避免单根或扭曲帽绳、避免皮衣死黑亮面、避免丢失泥染砂洗",
        "priority": 106,
    },
    "WIN-0188": {
        "badge": "✅ 第30篇已发 (6b10cc54)",
        "noteTitle": "手搓AI女装工作台③！7档原相机去塑料",
        "fabricAnchor": "香槟奶杏短款长毛绒皮草夹克（底绒蓬松毛尖分明零塑料结块）+ 复古水洗斜纹阔腿牛仔长裤（自然猫须砂洗颗粒零蓝纸感）",
        "structureAnchor": "黑色竖罗纹高领毛衣内搭 + 深咖金方扣皮带 + 复古水洗高腰阔腿牛仔长裤 + 焦糖棕翻毛麂皮厚底靴",
        "negativeAnchor": "避免毛簇粘连塑料反光、避免牛仔裤像蓝纸筒、避免影棚假逆光金边",
        "priority": 105,
    },
    "WIN-0184": {
        "badge": "✅ 第30篇已发 (6b10cc54)",
        "noteTitle": "手搓AI女装工作台③！7档原相机去塑料",
        "fabricAnchor": "哑光头层软羊皮黑色直筒皮长裤（细腻皮革纹理与膝弯自然折痕暗部阴影，零廉价PU漆皮反光）+ 象牙白粗针羊毛毛衣",
        "structureAnchor": "象牙白柔软针织毛衣 + 黑色直筒真皮长裤 + 银色细项链 + 黑色软皮腋下包 + 黑色哑光短靴",
        "negativeAnchor": "避免漆皮塑料反光、避免裤管糊成死黑柱子、避免漏掉银色项链与皮包",
        "priority": 103,
    },
    "AUT-0070": {
        "badge": "✅ 第30篇已发 (6b10cc54)",
        "noteTitle": "手搓AI女装工作台③！7档原相机去塑料",
        "fabricAnchor": "藏青色麻花粗针织开衫配哑光丝缎蝴蝶结 + 红黑苏格兰格纹百褶短裙，针织线圈凹凸与格纹折痕暗部阴影自然，零塑料反光",
        "structureAnchor": "领口深蓝丝缎大蝴蝶结 + 金色复古浮雕纽扣 + 红黑格纹百褶短裙 + 半透黑丝与黑色金属扣中筒骑士短靴",
        "negativeAnchor": "避免影楼假逆光金边、避免塑料丝光、避免漏掉领口蝴蝶结或金扣",
        "priority": 102,
    },
    "WIN-0198": {
        "badge": "🏆 第27篇爆款 (10.50% CTR / 88观看)",
        "noteTitle": "手搓了一个AI女装工作台！3图锁死原衣",
        "fabricAnchor": "金棕环保短毛绒皮草夹克（底绒层次分明、毛尖绒感自然零塑料结块）+ 奶油白粗针高领毛衣 + 炭黑垂感阔腿牛仔裤",
        "structureAnchor": "短款金棕环保皮草夹克 + 奶油白高领针织内搭 + 黑色阔腿牛仔裤 + 焦糖棕翻毛麂皮月牙包",
        "negativeAnchor": "避免毛绒发油结块、避免漏掉焦糖麂皮月牙包、避免影棚假补光",
        "priority": 101,
    },
    "WIN-0208": {
        "badge": "✅ 第25篇已发 (4.40% CTR)",
        "noteTitle": "AI麂皮夹克变油亮PU？先锁这3处",
        "fabricAnchor": "暖焦糖翻毛麂皮短款夹克（细腻短绒漫反射哑光质感，零油亮PU漆皮高光）+ 深灰针织内搭与利落下装",
        "structureAnchor": "翻领拉链/金属扣位1:1还原 + 翻毛麂皮明线走线 + 同色系包袋与靴履搭配",
        "negativeAnchor": "避免麂皮反油光变PU皮衣、避免五金件错位、避免平光死白",
        "priority": 99,
    },
    "WIN-0196": {
        "badge": "✅ 第24篇已发 (6b08ecda)",
        "noteTitle": "AI红毛衣像塑料还吞领结？先改这3处",
        "fabricAnchor": "复古酒红重磅粗麻花绞花羊毛针织开衫，绒感纱线捻度与立体麻花凹凸暗部阴影清晰，无荧光死红塑料反光",
        "structureAnchor": "奶白尖领衬衫内搭 + 领口高级灰立体丝罗缎大蝴蝶结 + 4颗复古浮雕金扣 + 黑色金方扣细皮带收腰 + 奶油白重磅羊毛A字伞裙 + 左肩黑色金扣豆腐包 + 奶白堆堆袜配黑色金马衔扣乐福鞋",
        "negativeAnchor": "避免荧光红塑料死光、避免影棚假逆光金边、避免漏掉灰色领口蝴蝶结与金扣豆腐包",
        "priority": 98,
    },
    "WIN-0211": {
        "badge": "✅ 第23篇已发 (6b07fd53)",
        "noteTitle": "AI皮风衣像塑料袋还改版？先改这3处",
        "fabricAnchor": "哑光黑头层小牛皮过膝长款风衣，自然细腻皮纹与重力深浅折痕阴影，衣褶暗部具备真实环境遮蔽，无廉价黑塑料油光",
        "structureAnchor": "大翻领枪驳领明线 + 炭灰粗针竖罗纹高领毛衣内搭 + 黑色A字中长半裙 + 手提黑色软皮托特包 + 黑色及膝高筒真皮骑士靴（零露腿）",
        "negativeAnchor": "避免黑塑料雨衣反光、避免影棚正面假补光、避免漏掉手提托特包",
        "priority": 96,
    },
    "WIN-0169": {
        "badge": "✅ 第22篇已发 (6b07ab0e)",
        "noteTitle": "AI棉服羽绒像塑料还丢帽？先改这3处",
        "fabricAnchor": "奶油米白哑光微皱防风锦纶短棉服，自然充绒蓬松微褶与真实缝线凹陷阴影，受光与背光光比自然不泛塑料油光",
        "structureAnchor": "同色粗针竖罗纹针织冷帽 + 同色粗针毛衣内搭 + 立领金属暗扣与下摆弹力抽绳扣 + 黑色大斜挎包 + 炭黑垂感阔腿西装裤",
        "negativeAnchor": "避免塑料雨衣高光、避免充气气球质感、避免漏掉冷帽与下摆抽绳扣",
        "priority": 95,
    },
    "WIN-0212": {
        "badge": "🏆 第21篇已发 (70分钟1赞1藏)",
        "noteTitle": "AI皮草大衣像塑料还改版？先改这3处",
        "fabricAnchor": "烟灰色过膝长款狐狸毛感皮草大衣，底绒深处带真实暗部阴影层次、银尖毛针随风自然凌乱分明，零塑料油光",
        "structureAnchor": "领口黑色哑光丝绒蝴蝶结 + 黑色细皮带配金属方扣收腰 + 奶油白重磅竖罗纹针织阔腿长裤 + 黑色真皮短靴",
        "negativeAnchor": "避免毛簇粘连塑料结块、避免逆光假金边光晕、避免漏掉黑丝绒领结与金扣细腰带",
        "priority": 94,
    },
    "WIN-0229": {
        "badge": "✅ 第20篇已发 (4.60% CTR / 18s停留)",
        "noteTitle": "AI呢大衣像纸板还改版？先改这3处",
        "fabricAnchor": "深咖色重磅双面澳毛大衣，表面细腻起绒质感与垂顺挺括折痕暗部阴影，告别硬纸板死平感",
        "structureAnchor": "大翻领双排扣过膝廓形 + 黑色竖罗纹圆领毛衣内搭 + 复古蓝水洗高腰直筒牛仔长裤 + 深咖银扣单肩包 + 哑光黑切尔西靴",
        "negativeAnchor": "避免硬纸板无起绒感、避免牛仔裤像蓝纸筒、避免漏掉单肩包",
        "priority": 93,
    },
}

CATALOG_CACHE = None
JOBS = {}
LAST_BALANCE = "171.8"


def safe_read_json(p: Path, fallback=None):
    try:
        if not p.exists():
            return fallback
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return fallback


def safe_write_json(p: Path, data):
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def safe_read_text(p: Path, fallback=""):
    try:
        if not p.exists():
            return fallback
        return p.read_text(encoding="utf-8")
    except Exception:
        return fallback


def load_favorites() -> dict:
    fav = safe_read_json(FAVORITES_FILE, None)
    if not isinstance(fav, dict):
        fav = {
            "portrait": ["xhsface0003", "xhsface0001", "xhsface0002"],
            "pose": ["xhs_viral_P001_front", "xhs_viral_P001_diag"],
            "costume": ["WIN-0211", "WIN-0169", "WIN-0212", "WIN-0229"],
        }
    for k in ("portrait", "pose", "costume"):
        if not isinstance(fav.get(k), list):
            fav[k] = []
    return fav


def toggle_favorite(item_type: str, item_id: str) -> dict:
    fav = load_favorites()
    bucket = fav.setdefault(item_type, [])
    clean_id = item_id.replace(".webp", "")
    if clean_id in bucket:
        bucket.remove(clean_id)
        added = False
    else:
        bucket.insert(0, clean_id)
        added = True
    safe_write_json(FAVORITES_FILE, fav)
    return {"ok": True, "added": added, "favorites": fav}


STYLE_ARCHETYPES = {
    "resort_beach": {
        "name": "🌊 海岛泳池度假风",
        "cue": "breezy sun-kissed vacation body language, relaxed coastal ease, wind-loosened hair catching sea air",
        "scenes": ["riviera_beach", "poolside_lounger"],
        "poses": ["xhs_viral_P011_front", "xhs_viral_P011_diag", "full_single_P002_front", "full_sexy_P002_front", "xhs_viral_P007_front"],
        "lights": ["harsh_sidelight", "raw_dappled_iphone"],
    },
    "cozy_home": {
        "name": "🛋️ 松弛宅家睡衣风",
        "cue": "unguarded lazy at-home relaxation, soft cozy posture resting naturally against home furniture/bedding, gentle morning mood",
        "scenes": ["cozy_bedroom", "sunlit_sofa_rug"],
        "poses": ["full_single_P012_front", "full_single_P045_front", "full_single_P005_front", "xhs_viral_P009_front", "upper80v2_P023_front"],
        "lights": ["harsh_sidelight", "raw_dappled_iphone"],
    },
    "neo_chinese": {
        "name": "🎋 新中式东方温婉风",
        "cue": "poised modern Oriental grace, calm composed gaze, gentle serene hand placement showing sleeve and collar craftsmanship",
        "scenes": ["jiangnan_courtyard", "art_museum_courtyard"],
        "poses": ["full_single_P017_front", "full_single_P021_front", "xhs_viral_P007_diag", "full_single_P004_front", "upper80v2_P019_front"],
        "lights": ["overcast_documentary", "raw_dappled_iphone"],
    },
    "evening_party": {
        "name": "🥂 晚宴千金派对风",
        "cue": "magnetic after-dark evening glamour, confident poised silhouette caught mid-glance in moody lounge/terrace ambiance",
        "scenes": ["luxury_lounge", "rooftop_night_terrace", "hotel_porte_cochere", "bistro_terrace_dusk"],
        "poses": ["full_sexy_P001_diag", "xhs_viral_P010_front", "full_sexy_P003_diag", "xhs_viral_P007_front", "full_single_P017_diag", "full_sexy_P016_front"],
        "lights": ["direct_flash_ccd", "fuji_film_grain"],
    },
    "preppy_campus": {
        "name": "🎓 学院甜酷JK风",
        "cue": "youthful collegiate preppy charm, playful candid posture along campus steps or bookstore walkway, bright natural expression",
        "scenes": ["campus_redbrick", "bookstore_alley", "tennis_bleacher"],
        "poses": ["xhs_viral_P012_front", "xhs_viral_P004_front", "xhs_viral_P003_front", "xhs_viral_P008_front", "full_single_P024_diag", "upper80v2_P019_front"],
        "lights": ["raw_dappled_iphone", "fuji_film_grain"],
    },
    "cool_biker": {
        "name": "🖤 酷飒机车皮衣风",
        "cue": "cool aloof street-editorial attitude, unbothered composed gaze, crisp structured leather/cargo silhouette in urban architecture",
        "scenes": ["underground_garage", "industrial_crosswalk", "subway_exit", "record_store_street"],
        "poses": ["xhs_viral_P006_diag", "xhs_viral_P005_front", "full_single_P015_front", "full_sexy_P006_diag", "xhs_viral_P002_front", "upper80v2_P041_front"],
        "lights": ["overcast_documentary", "direct_flash_ccd"],
    },
    "heiress_fur": {
        "name": "💎 财阀千金皮草小香风",
        "cue": "refined upscale winter heiress poise, effortless plush drape, composed unhurried elegance at dusk",
        "scenes": ["hotel_porte_cochere", "bistro_terrace_dusk", "paris_sunlit"],
        "poses": ["xhs_viral_P001_diag", "xhs_viral_P010_diag", "full_single_P016_front", "xhs_viral_P007_diag", "full_single_P021_front"],
        "lights": ["fuji_film_grain", "raw_dappled_iphone"],
    },
    "cleanfit_puffer": {
        "name": "❄️ 韩系冬日棉服Cleanfit",
        "cue": "cozy effortless Korean winter street vibe, hands relaxed against cold air, natural candid stride or coffee-run moment",
        "scenes": ["winter_snow", "seoul_cafe", "convenience_dusk"],
        "poses": ["xhs_viral_P005_front", "xhs_viral_P004_diag", "xhs_viral_P003_front", "full_single_P020_front", "upper80v2_P015_front"],
        "lights": ["overcast_documentary", "raw_dappled_iphone"],
    },
    "quiet_luxury_coat": {
        "name": "🏛️ 智感老钱风大衣通勤",
        "cue": "composed intellectual old-money commuter stride, tailored coat hem catching natural motion, understated effortless confidence",
        "scenes": ["financial_plaza", "paris_sunlit", "art_museum_courtyard", "seoul_cafe"],
        "poses": ["xhs_viral_P005_diag", "xhs_viral_P001_front", "xhs_viral_P007_front", "full_single_P017_front", "full_single_P015_diag"],
        "lights": ["harsh_sidelight", "overcast_documentary", "raw_dappled_iphone"],
    },
    "sporty_athleisure": {
        "name": "🏃 元气运动卫衣休闲风",
        "cue": "energetic sporty athleisure spontaneity, relaxed athletic movement, fresh morning street energy",
        "scenes": ["park_jogging_track", "rooftop_court", "tennis_bleacher", "seoul_cafe"],
        "poses": ["xhs_viral_P009_front", "xhs_viral_P005_front", "xhs_viral_P008_diag", "full_single_P019_front", "full_single_P001_front"],
        "lights": ["raw_dappled_iphone", "harsh_sidelight"],
    },
    "spicy_y2k": {
        "name": "🔥 甜辣Y2K街头潮酷风",
        "cue": "bold trendy Y2K street girl confidence, spontaneous playful glance, dynamic hip-shifted street snapshot attitude",
        "scenes": ["record_store_street", "convenience_dusk", "rooftop_court", "underground_garage"],
        "poses": ["xhs_viral_P002_front", "xhs_viral_P006_front", "xhs_viral_P009_diag", "full_sexy_P003_front", "full_single_P063_front", "upper80v2_P005_front"],
        "lights": ["direct_flash_ccd", "raw_dappled_iphone"],
    },
    "french_floral": {
        "name": "💐 法式茶歇碎花度假裙",
        "cue": "romantic French everyday lightness, skirt hem and hair strands lifted gently by street breeze, unforced warm gaze",
        "scenes": ["flower_shop_sidewalk", "spring_garden", "bakery_window", "bistro_terrace_dusk"],
        "poses": ["xhs_viral_P011_diag", "full_single_P029_front", "xhs_viral_P012_diag", "xhs_viral_P007_front", "full_single_P005_front"],
        "lights": ["raw_dappled_iphone", "fuji_film_grain"],
    },
    "soft_knit_casual": {
        "name": "🍂 温柔松弛针织文艺风",
        "cue": "gentle relaxed weekend afternoon mood, soft approachable posture outside neighborhood café or tree-lined path",
        "scenes": ["autumn_ginkgo", "bakery_window", "bookstore_alley", "seoul_cafe"],
        "poses": ["xhs_viral_P003_diag", "xhs_viral_P012_front", "full_single_P016_front", "upper80v2_P019_front", "xhs_viral_P010_front"],
        "lights": ["raw_dappled_iphone", "fuji_film_grain"],
    },
}


def match_style_for_costume(cid: str, cat: str, name: str, tags: list, kw: str, is_anime: bool) -> dict:
    blob = f"{cat} {name} {' '.join(tags)} {kw}".lower()
    scene_map = {s["id"]: s for s in SCENE_PRESETS}

    if "泳装" in blob or "比基尼" in blob or "swim" in blob or "bikini" in blob:
        arch_key = "resort_beach"
    elif "居家" in cat or "睡衣" in blob or "pajama" in blob or "loungewear" in blob or "拖鞋" in blob:
        arch_key = "cozy_home"
    elif any(k in blob for k in ("新中式", "旗袍", "马面裙", "盘扣", "汉服", "和服", "国风", "cheongsam", "qipao", "kimono")):
        arch_key = "neo_chinese"
    elif any(k in cat for k in ("晚宴", "派对", "礼服")) or any(k in blob for k in ("礼服", "晚装", "亮片", "evening", "gown", "sequin", "cocktail")):
        arch_key = "evening_party"
    elif any(k in blob for k in ("百褶", "学院", "制服", "校服", "领带", "洛丽塔", "学园", "pleated mini", "uniform", "school", "lolita")) or ("蝴蝶结" in blob and "迷你" in blob):
        arch_key = "preppy_campus"
    elif any(k in blob for k in ("皮风衣", "皮衣", "皮夹克", "机车", "工装", "马丁靴", "骑士靴", "赛博", "leather jacket", "leather coat", "leather trench", "biker", "cargo")) or ("皮质" in blob and ("夹克" in blob or "风衣" in blob or "靴" in blob)):
        arch_key = "cool_biker"
    elif any(k in blob for k in ("皮草", "狐狸毛", "水貂", "毛绒大衣", "粗花呢", "小香风", "fur", "tweed")):
        arch_key = "heiress_fur"
    elif any(k in blob for k in ("羽绒", "棉服", "冷帽", "雪地靴", "派克", "puffer", "down", "padded", "beanie")):
        arch_key = "cleanfit_puffer"
    elif any(k in blob for k in ("卫衣", "连帽衫", "运动", "瑜伽", "棒球帽", "慢跑", "hoodie", "sweatshirt", "jogger", "sport", "athletic")) or ("运动鞋" in blob and ("短裤" in blob or "休闲" in blob)):
        arch_key = "sporty_athleisure"
    elif any(k in blob for k in ("大衣", "风衣", "西装", "双排扣", "通勤", "职场", "wool coat", "trench", "blazer", "tailored")):
        arch_key = "quiet_luxury_coat"
    elif any(k in blob for k in ("吊带", "抹胸", "露脐", "热裤", "辣妹", "紧身迷你", "camisole", "halter", "tube top", "crop", "denim shorts")):
        arch_key = "spicy_y2k"
    elif any(k in blob for k in ("碎花", "荷叶边", "雪纺", "长款连衣裙", "凉鞋", "草帽", "连衣裙", "floral", "chiffon", "maxi dress", "sundress", "frill")):
        arch_key = "french_floral"
    else:
        arch_key = "soft_knit_casual"

    arch = STYLE_ARCHETYPES[arch_key]
    h = zlib.crc32(cid.encode("utf-8"))
    s_list = arch["scenes"]
    p_list = arch["poses"]
    l_list = arch["lights"]

    s_rot = [s_list[(h + i) % len(s_list)] for i in range(len(s_list))]
    p_rot = [p_list[((h >> 3) + i) % len(p_list)] for i in range(len(p_list))]
    l_rot = [l_list[((h >> 7) + i) % len(l_list)] for i in range(len(l_list))]
    rec_sc = scene_map.get(s_rot[0], SCENE_PRESETS[1])

    return {
        "styleId": arch_key,
        "styleName": arch["name"],
        "styleActionCue": arch["cue"],
        "styleSceneIds": s_rot,
        "stylePoseIds": p_rot,
        "styleLightingIds": l_rot,
        "recommendedScene": rec_sc,
        "recommendedPoseId": p_rot[0],
        "recommendedLightingId": l_rot[0],
    }


def ensure_catalog_loaded():
    global CATALOG_CACHE
    if CATALOG_CACHE is not None:
        return CATALOG_CACHE

    # 1. Portraits (1,519)
    raw_portraits = safe_read_json(REFS_DIR / "portrait-zh.json", []) or []
    portraits = []
    for item in raw_portraits:
        pid = str(item.get("id") or "")
        is_xhs = pid.startswith("xhsface")
        rel_path = str(item.get("图片") or f"assets/portrait/{pid}.webp").replace("/", "\\")
        abs_path = str(REPO_ROOT / rel_path)
        hair_len = str(item.get("发长") or "其他")
        zone = str(item.get("分区") or "正脸参考")
        title = str(item.get("标题") or item.get("发型名称") or pid)
        hair_desc = str(item.get("发型名称") or title)
        featured = bool(item.get("精选"))
        hot = bool(item.get("热门"))
        prio = 0
        if pid == "xhsface0003":
            prio = 100
        elif is_xhs:
            prio = 80
        elif featured and hot:
            prio = 60
        elif featured:
            prio = 40
        elif hot:
            prio = 20

        portraits.append({
            "id": pid,
            "file": f"{pid}.webp",
            "title": title,
            "hairLen": hair_len,
            "hairDesc": hair_desc,
            "zone": zone,
            "featured": featured,
            "hot": hot,
            "isXhs": is_xhs,
            "badge": "🔥 网红爆款脸" if is_xhs else ("★ 精选脸模" if featured else hair_len),
            "search": f"{pid} {zone} {hair_len} {hair_desc} {title} {item.get('检索', '')}".lower(),
            "path": abs_path,
            "priority": prio,
        })
    portraits.sort(key=lambda x: (-x["priority"], x["id"]))

    # 2. Poses (1,499 + 1,499 depth maps, grouped into 300 5-angle groups)
    raw_poses = safe_read_json(REFS_DIR / "pose-zh.json", []) or []
    pose_groups = {}
    poses = []
    angle_order = {"正面": 0, "斜侧": 1, "侧面": 2, "俯视": 3, "仰视": 4}
    for item in raw_poses:
        pid = str(item.get("id") or "")
        system = str(item.get("体系") or "全身单人")
        code = str(item.get("姿势编号") or "")
        cat = str(item.get("分类") or "站姿")
        name = str(item.get("姿势名称") or pid)
        angle = str(item.get("角度") or "正面")
        rel_img = str(item.get("图片") or f"assets/pose/{pid}.webp").replace("/", "\\")
        rel_depth = str(item.get("深度图") or f"assets/pose_depth/{pid}.webp").replace("/", "\\")
        abs_img = str(REPO_ROOT / rel_img)
        abs_depth = str(REPO_ROOT / rel_depth)
        is_viral = pid.startswith("xhs_") or ("网红" in system)
        prio = 0
        if pid == "xhs_viral_P001_front":
            prio = 100
        elif pid.startswith("xhs_viral_P001"):
            prio = 95
        elif "爆款OOTD" in system:
            prio = 85 - angle_order.get(angle, 5)
        elif "小红书抖音" in system:
            prio = 75 - angle_order.get(angle, 5)
        elif "标准系" in system:
            prio = 50 - angle_order.get(angle, 5)
        else:
            prio = 30 - angle_order.get(angle, 5)

        group_key = re.sub(r"_(front|diag|side|high|low)$", "", pid, flags=re.IGNORECASE)
        entry = {
            "id": pid,
            "file": f"{pid}.webp",
            "groupKey": group_key,
            "system": system,
            "code": code,
            "category": cat,
            "name": name,
            "angle": angle,
            "isViral": is_viral,
            "badge": f"{angle} · {code or cat}",
            "search": f"{pid} {system} {code} {cat} {name} {angle} {item.get('检索', '')}".lower(),
            "path": abs_img,
            "depthPath": abs_depth,
            "priority": prio,
        }
        pose_groups.setdefault(group_key, []).append({
            "id": pid,
            "angle": angle,
            "path": abs_img,
            "depthPath": abs_depth,
            "order": angle_order.get(angle, 9),
        })
        poses.append(entry)

    for g_list in pose_groups.values():
        g_list.sort(key=lambda s: s["order"])
    for p in poses:
        p["siblings"] = pose_groups.get(p["groupKey"], [])
    poses.sort(key=lambda x: (-x["priority"], x["id"]))

    # Build deduplicated 300 pose groups (prefer 正面 representative)
    grouped_poses = []
    seen_groups = set()
    for p in poses:
        gk = p["groupKey"]
        if gk in seen_groups:
            continue
        seen_groups.add(gk)
        # Prefer front angle as representative
        sibs = pose_groups.get(gk, [])
        rep_id = sibs[0]["id"] if sibs else p["id"]
        rep = next((x for x in poses if x["id"] == rep_id), p)
        grouped_poses.append(rep)

    # 3. Costumes (1,455 real + 464 anime = 1,919)
    raw_costumes = safe_read_json(REFS_DIR / "costume-zh.json", []) or []
    raw_anime = safe_read_json(REFS_DIR / "costume-anime-zh.json", []) or []

    def make_costume(item, is_anime=False):
        cid = str(item.get("id") or "")
        cat = f"二次元·{item.get('分类', '潮服')}" if is_anime else str(item.get("分类") or "冬季穿搭")
        name = str(item.get("服装名称") or cid)
        tags = item.get("标签") if isinstance(item.get("标签"), list) else []
        kw = str(item.get("关键词") or "")
        default_rel = f"assets/anime/{cid}.webp" if is_anime else f"assets/costume/{cid}.webp"
        rel_img = str(item.get("图片") or default_rel).replace("/", "\\")
        abs_path = str(REPO_ROOT / rel_img)

        feat = FEATURED_COSTUME_NOTES.get(cid)
        prio = feat["priority"] if feat else 0
        if not feat:
            if "网红" in cat and "冬" in cat:
                prio = 85
            elif "网红" in cat:
                prio = 80
            elif cat == "冬季穿搭":
                prio = 60
            elif cat == "秋季穿搭":
                prio = 40
            elif not is_anime:
                prio = 20

        tag_preview = " / ".join(tags[:5]) if tags else name
        tag_short = "/".join(tags[:3]) if tags else "配饰"
        first_tag = tags[0] if tags else "穿搭"
        st_match = match_style_for_costume(cid, cat, name, tags, kw, is_anime)
        rec_scene = st_match["recommendedScene"]

        return {
            "id": cid,
            "file": f"{cid}.webp",
            "code": cid,
            "category": cat,
            "isAnime": is_anime,
            "name": name,
            "tags": tags,
            "keywords": kw,
            "styleId": st_match["styleId"],
            "styleName": st_match["styleName"],
            "styleActionCue": st_match["styleActionCue"],
            "styleSceneIds": st_match["styleSceneIds"],
            "stylePoseIds": st_match["stylePoseIds"],
            "styleLightingIds": st_match["styleLightingIds"],
            "recommendedSceneId": rec_scene["id"],
            "recommendedSceneName": rec_scene["name"],
            "recommendedScenePrompt": rec_scene["prompt"],
            "recommendedPoseId": st_match["recommendedPoseId"],
            "recommendedLightingId": st_match["recommendedLightingId"],
            "badge": feat["badge"] if feat else f"{cid} · {cat}",
            "noteTitle": feat["noteTitle"] if feat else f"AI{first_tag}像塑料还改版？先改这3处 ({cid})",
            "fabricAnchor": feat["fabricAnchor"] if feat else f"{name}（{tag_preview}），真实天然面料经纬肌理与重力垂坠深浅折痕，衣褶与接缝暗部具备真实环境遮蔽阴影(AO)，受光面与背光面明暗过渡自然，零塑料假亮光",
            "structureAnchor": feat["structureAnchor"] if feat else f"严格按照参考图3平铺原衣（{cid}：{name}）1:1锁定领口、门襟、袖口、腰线、配饰包袋与下装鞋履结构",
            "negativeAnchor": feat["negativeAnchor"] if feat else f"避免影棚正面假补光与逆光假金边光晕、避免塑料反光、避免版型改版或漏掉 {tag_short} 细节",
            "search": f"{cid} {cat} {name} {' '.join(tags)} {kw} {item.get('检索', '')}".lower(),
            "path": abs_path,
            "priority": prio,
        }

    costumes = [make_costume(c, False) for c in raw_costumes] + [make_costume(c, True) for c in raw_anime]
    costumes.sort(key=lambda x: (-x["priority"], x["id"]))

    CATALOG_CACHE = {
        "counts": {
            "portraits": len(portraits),
            "poses": len(poses),
            "poseGroups": len(grouped_poses),
            "poseDepths": len(poses),
            "costumesReal": len(raw_costumes),
            "costumesAnime": len(raw_anime),
            "costumesTotal": len(costumes),
            "grandTotal": len(portraits) + len(poses) * 2 + len(costumes),
        },
        "portraits": portraits,
        "poses": poses,
        "groupedPoses": grouped_poses,
        "costumes": costumes,
    }
    return CATALOG_CACHE


def query_catalog(qtype="costume", category="all", angle="all", q="", page=1, page_size=48, grouped="0"):
    cat = ensure_catalog_loaded()
    fav = load_favorites()
    fav_set = set(fav.get(qtype, []))
    kw = str(q or "").strip().lower()
    pg = max(1, int(page or 1))
    ps = min(120, max(12, int(page_size or 48)))
    use_grouped = str(grouped) in ("1", "true", "True")

    if qtype == "portrait":
        src = cat["portraits"]
        filtered = [
            it for it in src
            if (category == "all"
                or (category == "fav" and it["id"] in fav_set)
                or (category == "xhs" and it["isXhs"])
                or (category == "featured" and (it["featured"] or it["hot"] or it["isXhs"]))
                or (category not in ("all", "fav", "xhs", "featured") and it["hairLen"] == category))
            and (not kw or kw in it["search"])
        ]
    elif qtype == "pose":
        src = cat["groupedPoses"] if (use_grouped and angle == "all" and category != "fav") else cat["poses"]
        filtered = [
            it for it in src
            if (category == "all"
                or (category == "fav" and it["id"] in fav_set)
                or (category == "viral" and it["isViral"])
                or (category not in ("all", "fav", "viral") and (it["system"] == category or it["category"] == category)))
            and (angle == "all" or it["angle"] == angle)
            and (not kw or kw in it["search"])
        ]
    else:
        src = cat["costumes"]
        filtered = []
        for it in src:
            c = it["category"]
            if category == "fav" and it["id"] not in fav_set:
                continue
            elif category == "winter" and "冬" not in c:
                continue
            elif category == "autumn" and "秋" not in c:
                continue
            elif category == "spring" and "春" not in c:
                continue
            elif category == "summer" and "夏" not in c:
                continue
            elif category == "viral" and ("网红" not in c and it["id"] not in FEATURED_COSTUME_NOTES):
                continue
            elif category == "party" and ("派对" not in c and "礼服" not in c and "晚宴" not in c):
                continue
            elif category == "home" and "居家" not in c:
                continue
            elif category == "resort" and "泳装" not in c:
                continue
            elif category == "anime" and not it["isAnime"]:
                continue
            elif category not in ("all", "fav", "winter", "autumn", "spring", "summer", "viral", "party", "home", "resort", "anime") and c != category:
                continue
            if kw and kw not in it["search"]:
                continue
            filtered.append(it)

    total = len(filtered)
    total_pages = max(1, (total + ps - 1) // ps)
    safe_page = min(pg, total_pages)
    start = (safe_page - 1) * ps
    return {
        "ok": True,
        "type": qtype,
        "total": total,
        "page": safe_page,
        "pageSize": ps,
        "totalPages": total_pages,
        "items": filtered[start:start + ps],
    }


def get_ai_outputs_gallery():
    AI_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    cat = ensure_catalog_loaded()
    costume_map = {c["id"]: c for c in cat["costumes"]}
    files = [
        f for f in AI_OUTPUT_DIR.iterdir()
        if f.is_file() and f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")
    ]
    files.sort(key=lambda f: f.stat().st_mtime, reverse=True)
    out = []
    for f in files[:60]:
        meta_path = f.with_suffix(".json")
        meta = safe_read_json(meta_path, {}) or {}
        # Infer costume ID from filename like Workbench_gpt-image-2.6_PTY-0031_1795670192.png or Workbench_chatgpt-free_XHS-0010_...
        costume_id = meta.get("costumeId") or ""
        if not costume_id:
            m = re.search(r"(?:gpt-image-2\.6|chatgpt-free)_([A-Za-z0-9-]+)_\d+", f.name)
            if m:
                costume_id = m.group(1)
        c_obj = costume_map.get(costume_id)
        mtime_str = datetime.fromtimestamp(f.stat().st_mtime).strftime("%m-%d %H:%M")
        engine = meta.get("engine") or ("chatgpt-free-web" if "chatgpt-free" in f.name.lower() else "gpt-image-2.6")
        out.append({
            "name": f.name,
            "path": str(f),
            "engine": engine,
            "createdAt": meta.get("createdAt") or mtime_str,
            "faceId": meta.get("faceId") or "xhsface0003",
            "poseId": meta.get("poseId") or "xhs_viral_P001_front",
            "costumeId": costume_id or "WIN-0211",
            "costumeName": (c_obj or {}).get("name") or costume_id or f.stem,
            "sceneId": meta.get("sceneId") or "auto",
            "lightingId": meta.get("lightingId") or "raw_dappled_iphone",
            "size": meta.get("size") or "1024x1536",
            "prompt": meta.get("prompt") or "",
        })
    return out


def parse_analytics_table():
    def _sint(val: str) -> int:
        s = str(val or "").replace(",", "").strip()
        return int(s) if s.isdigit() else 0

    sync_files = sorted(SCRATCH_DIR.glob("xhs_sync_2026-*.json"), key=lambda p: p.stat().st_mtime, reverse=True) if SCRATCH_DIR.exists() else []
    sync_files = [f for f in sync_files if not re.search(r"_\d{4}\.json$", f.name)]
    raw = safe_read_json(sync_files[0], {}) if sync_files else None
    if not raw:
        snap = safe_read_json(DATA_SNAPSHOT_DIR / "analytics_snapshot.json", None)
        if snap and isinstance(snap, dict) and snap.get("rows"):
            return snap
        raw = {}

    # Build historical baseline lookup so notes >30 days old keep their settled impressions/CTR/dwell while receiving live views/likes/collects from note_manager_cards
    hist_lookup = {}
    for hf in reversed(sync_files[1:]):
        hraw = safe_read_json(hf, {}) or {}
        for pk in ("data_analysis_dom_p1", "data_analysis_dom_p2", "data_analysis_dom_p3", "data_analysis_dom_p4"):
            for line in (hraw.get(pk) or [])[1:]:
                ps = [s.strip() for s in str(line).split("\t") if s.strip()]
                if len(ps) < 10:
                    continue
                tl = [s.strip() for s in ps[0].split("\n") if s.strip()]
                if tl:
                    hist_lookup[tl[0]] = ps

    pages = []
    for pk in ("data_analysis_dom_p1", "data_analysis_dom_p2", "data_analysis_dom_p3", "data_analysis_dom_p4", "data_analysis_dom_p5"):
        pages.extend((raw.get(pk) or [])[1:])
    rows = []
    seen_titles = set()
    tot_impr = tot_views = tot_likes = tot_collects = tot_comments = 0
    for line in pages:
        parts = [s.strip() for s in str(line).split("\t") if s.strip()]
        if len(parts) < 10:
            continue
        tlines = [s.strip() for s in parts[0].split("\n") if s.strip()]
        title = tlines[0] if tlines else "未命名笔记"
        seen_titles.add(title)
        pub_time = (tlines[1] if len(tlines) > 1 else "").replace("发布于", "").strip()
        impr_raw = parts[1].strip()
        impr = _sint(impr_raw)
        views = _sint(parts[2])
        ctr = parts[3] or "-"
        likes = _sint(parts[4])
        comments = _sint(parts[5])
        collects = _sint(parts[6])
        follows = _sint(parts[7])
        shares = _sint(parts[8])
        dwell = parts[9] or "-"
        tot_impr += impr
        tot_views += views
        tot_likes += likes
        tot_collects += collects
        tot_comments += comments
        try:
            ctr_num = float(ctr.replace("%", "")) if "%" in ctr else 0.0
        except Exception:
            ctr_num = 0.0
        try:
            dwell_num = int(re.sub(r"\D", "", dwell) or 0)
        except Exception:
            dwell_num = 0
        rows.append({
            "title": title,
            "pubTime": pub_time,
            "imprRaw": impr_raw,
            "impr": impr,
            "views": views,
            "ctr": ctr,
            "ctrNum": ctr_num,
            "likes": likes,
            "comments": comments,
            "collects": collects,
            "follows": follows,
            "shares": shares,
            "dwell": dwell,
            "dwellNum": dwell_num,
        })

    # Merge older pinned/historical fashion notes from note_manager_cards (>30 days old)
    for card in (raw.get("note_manager_cards") or []):
        segs = [s.strip() for s in str(card.get("text") or "").split("|") if s.strip()]
        segs = [s for s in segs if s not in ("置顶", "仅自己可见") and not re.match(r"^\d{2}:\d{2}$", s)]
        if len(segs) < 7:
            continue
        c_title, c_pub = segs[0], segs[1]
        if c_title in seen_titles or "水墨" in c_title:
            continue
        seen_titles.add(c_title)
        c_views, c_comments, c_likes, c_collects, c_shares = _sint(segs[2]), _sint(segs[3]), _sint(segs[4]), _sint(segs[5]), _sint(segs[6])
        hps = hist_lookup.get(c_title)
        h_impr = _sint(hps[1]) if hps else 0
        h_ctr = hps[3] if hps else "-"
        h_fol = _sint(hps[7]) if hps else 0
        h_dwell = hps[9] if hps else "-"
        tot_impr += h_impr
        tot_views += c_views
        tot_likes += c_likes
        tot_collects += c_collects
        tot_comments += c_comments
        rows.append({
            "title": c_title,
            "pubTime": c_pub,
            "imprRaw": f"{h_impr}+" if h_impr else "-",
            "impr": h_impr,
            "views": c_views,
            "ctr": h_ctr,
            "ctrNum": float(h_ctr.replace("%", "")) if "%" in h_ctr else 0.0,
            "likes": c_likes,
            "comments": c_comments,
            "collects": c_collects,
            "follows": h_fol,
            "shares": c_shares,
            "dwell": h_dwell,
            "dwellNum": int(re.sub(r"\D", "", h_dwell) or 0),
        })

    ht = str(raw.get("home_text") or "")
    m_fol = re.search(r"(\d+)\s*\n\s*粉丝数", ht)
    m_lac = re.search(r"(\d+)\s*\n\s*获赞与收藏", ht)
    m_per = re.search(r"统计周期\s*([0-9\-]+\s*至\s*[0-9\-]+)", ht)
    m_7i = re.search(r"曝光数\s*\n\s*([0-9,]+)\s*\n\s*(环比[^\n]+)", ht)
    m_7v = re.search(r"观看数\s*\n\s*([0-9,]+)", ht)
    m_7c = re.search(r"封面点击率\s*\n\s*([0-9.]+%)", ht)
    m_7vc = re.search(r"视频完播率\s*\n\s*([0-9.]+%)", ht)

    followers = int(m_fol.group(1)) if (m_fol and int(m_fol.group(1)) > 0) else 8
    computed_lac = max(94, tot_likes + tot_collects)
    likes_and_collects = int(m_lac.group(1)) if (m_lac and int(m_lac.group(1)) > 0) else computed_lac

    return {
        "syncedAt": raw.get("synced_at") or datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "accountName": "苏织意｜AI服装",
        "accountId": "6046445251",
        "followers": followers,
        "likesAndCollects": likes_and_collects,
        "rolling7d": {
            "period": m_per.group(1) if m_per else "11-19 至 11-25",
            "impressions": m_7i.group(1) if m_7i else "7,894",
            "impressionsDelta": m_7i.group(2) if m_7i else "环比+87%",
            "views": m_7v.group(1) if m_7v else "452",
            "viewsDelta": "超99%同类创作者",
            "ctr": m_7c.group(1) if m_7c else "5.7%",
            "videoCompletion": m_7vc.group(1) if m_7vc else "15.1%",
        },
        "totals": {
            "notesCount": len(rows),
            "impressions": tot_impr,
            "views": tot_views,
            "likes": tot_likes,
            "collects": tot_collects,
            "comments": tot_comments,
        },
        "rows": rows,
    }


def get_templates_catalog():
    builtin = [
        {
            "id": "suzhiyi-macro-2k",
            "category": "王牌爆款套系",
            "title": "🔥 #FAF6EE 暖米纹纸微距放大镜 × gpt-image-2.6 三图锁版 (7图2K套系)",
            "badge": "50%冷启动赞藏率 (第20/21/22篇主力)",
            "desc": "P1左右微距放大镜痛点对决 + P2 3×2局部微距解剖 + P3三层结构提示词卡 + P4三图锁版工作流 + P5/P6满画幅真人街拍 + P7三机位汇总。",
            "prompt": "采用 #FAF6EE 暖米色质感纹纸 + #183024 墨绿粗黑大字 + #C85224 焦橙色手绘刷线与超大圆形微距放大镜，内嵌 gpt-image-2.6 三图同垫（脸模+3D白模+平铺原衣）1792x2400 2K 超清真人街拍。",
        },
        {
            "id": "suzhiyi-4looks-menu",
            "category": "多套合集爆款",
            "title": "🚀 1张脸穿齐4套冬装 · 同框封面 + 2×2编号点菜菜单 (7图套系)",
            "badge": "首日460曝光 / 次日破540曝光 (第19篇验证)",
            "desc": "对标 5,680 赞爆款 @啤酒的种草AI 四人同框封面 + 2,082 赞黑马 @DD-拾光葵 2×2 编号点菜图鉴，极强拉动右划停留时长（15s+）。",
            "prompt": "顶部32%暖米色画廊留白压大字「1张脸穿齐4套冬装」，下方同一张脸女生并排穿01~04四套冬装 + 底部4枚原衣编号对照卡；P2为2x2四宫格编号菜单。",
        },
        {
            "id": "suzhiyi-916-runway-video",
            "category": "真动态短视频",
            "title": "🎬 9:16 街头走秀真动态 15 秒大片 (Google Drive 三图垫图 + 黄金前2.5s倒置)",
            "badge": "15.7% 视频高完播率",
            "desc": "0~2.5s 直接前置真人迎风迈步高光画面抓住停留，2.5~6s 闪回三图同垫锁版过程，6~15s 多机位走秀展示毛针/呢料动态垂感。",
            "prompt": "Vertical 9:16 candid winter street fashion runway walk, East Asian model from Reference 1 wearing exact outfit from Reference 3, natural fabric motion in winter breeze, sunlit European limestone street.",
        },
    ]
    dsh_raw = safe_read_json(DSH_CASES_PATH, {}) or {}
    dsh_cases = []
    for c in (dsh_raw.get("cases") or []):
        cat = str(c.get("categoryZh") or "")
        scenes = json.dumps(c.get("scenes") or [])
        if any(k in cat for k in ("电商", "人像", "海报", "信息")) or "Fashion" in scenes:
            dsh_cases.append({
                "id": f"dsh-{c.get('id')}",
                "category": f"Harness · {cat or '视觉排版'}",
                "title": f"#{c.get('id')} {c.get('title')}",
                "badge": c.get("sourceLabel") or "GPT-Image-2 精选",
                "desc": "来自本地 DeepSeek Harness (awesome-gpt-image-2) 案例库 · 适配 gpt-image-2.6 杂志排版与分镜",
                "prompt": c.get("prompt") or "",
            })
            if len(dsh_cases) >= 48:
                break
    return builtin + dsh_cases


def get_radar_summary():
    daily = safe_read_json(REPORTS_DIR / "daily_trend_radar_latest.json", None) or {}
    niche = safe_read_json(REPORTS_DIR / "niche_viral_radar_latest.json", None)
    if not niche:
        niche = safe_read_json(DATA_SNAPSHOT_DIR / "radar_snapshot.json", {}) or {}

    fallback_douyin = [
        {"rank": "TOP 7", "topic": "#淡人一周穿搭合集", "heat": "927.9万", "hook": "极简高智感冬装 / 哑光黑皮风衣与低饱和大衣"},
        {"rank": "TOP 15", "topic": "#解锁冬日cleanfit穿搭", "heat": "855.1万", "hook": "奶油白短棉服 + 粗针冷帽 + 炭黑垂感阔腿裤"},
        {"rank": "TOP 32", "topic": "#王氏过冬法则", "heat": "771.4万", "hook": "富家千金重工皮草大衣 / 保暖不臃肿冬日穿搭"},
        {"rank": "TOP 36", "topic": "#和青稚一起开启羽绒服冬天", "heat": "769.4万", "hook": "羽绒服/派克棉服去塑料雨衣感实测"},
        {"rank": "TOP 50", "topic": "#韩系低饱和秋冬穿搭", "heat": "764.1万", "hook": "深咖双面呢大衣 / 烟灰皮草 / 奶油白棉服全适配"},
    ]
    dy_raw = (daily.get("douyin") or {}).get("fashion_and_season_trends") or []
    if not dy_raw:
        dy_raw = (daily.get("douyin") or {}).get("top_general_trends") or []
    if dy_raw:
        douyin_trends = []
        for it in dy_raw[:6]:
            word = str(it.get("word") or "").strip()
            if not word:
                continue
            kws = it.get("matched_keywords") or []
            hook = f"命中词：{' / '.join(kws)} · 结合实景冬装去塑料感切入" if kws else "结合当季穿搭/原相机街拍热点借势"
            douyin_trends.append({
                "rank": f"TOP {it.get('rank') or '-'}",
                "topic": f"#{word}",
                "heat": f"{it.get('hot_value_wan') or 0}万",
                "hook": hook,
            })
    else:
        douyin_trends = fallback_douyin

    fallback_xhs = [
        {"tag": "#好搭的裤子", "views": "86.56亿浏览 · 275.7万参与", "fit": "奶油竖坑阔腿裤 / 炭黑西装阔腿裤 / 复古直筒牛仔裤"},
        {"tag": "#高个子穿搭", "views": "78.39亿浏览 · 144.9万参与", "fit": "过膝长款皮风衣 WIN-0211 / 双面呢大衣 WIN-0229"},
        {"tag": "#法式穿搭", "views": "44.58亿浏览 · 293.7万参与", "fit": "黑丝绒领结烟灰皮草 WIN-0212 / 暖阳街拍"},
    ]
    xhs_raw = (daily.get("xiaohongshu") or {}).get("fashion_topics") or []
    if xhs_raw:
        xhs_topics = []
        for t in xhs_raw[:5]:
            tname = str(t.get("topic_name") or "").strip()
            if not tname:
                continue
            join_num = int(t.get("join_num") or 0)
            join_str = f"{round(join_num / 10000.0, 1)}万参与" if join_num >= 10000 else f"{join_num}参与"
            samples = t.get("sample_notes") or []
            fit = f"高赞样本：{' / '.join(samples[:2])}" if samples else f"分类：{t.get('category') or '时尚'} · 适配 AI 实景冬装"
            xhs_topics.append({
                "tag": f"#{tname}",
                "views": f"{t.get('view_yi') or 0}亿浏览 · {join_str}",
                "fit": fit,
            })
    else:
        xhs_topics = fallback_xhs

    # Compatible with both niche_viral_radar.py (ranked_all / top_normals / top_videos) and legacy radar_snapshot.json (top_image_notes)
    raw_viral = (
        niche.get("collected_benchmarks")
        or niche.get("ranked_all")
        or ((niche.get("top_videos") or [])[:4] + (niche.get("top_normals") or [])[:4])
        or niche.get("top_image_notes")
        or []
    )
    top_viral_notes = []
    for n in raw_viral:
        if n.get("is_complaint"):
            continue
        likes_val = int(n.get("liked") if n.get("liked") is not None else (n.get("likes") or 0))
        collects_val = int(n.get("collected") if n.get("collected") is not None else (n.get("collects") or 0))
        ratio_val = n.get("collect_like_ratio") if n.get("collect_like_ratio") is not None else (n.get("save_like_ratio") or 0)
        note_type = str(n.get("note_type") or "").strip()
        prefix = "[视频] " if note_type == "video" else ("[图文] " if note_type == "normal" else "")
        top_viral_notes.append({
            "title": f"{prefix}{n.get('title') or '高热爆款笔记'}",
            "author": n.get("author") or "",
            "likes": likes_val,
            "collects": collects_val,
            "comments": int(n.get("comments") or 0),
            "ratio": ratio_val,
            "hook": n.get("hook_archetype") or ((n.get("teardown") or {}).get("imitate_keep") or ""),
            "url": n.get("note_url") or "",
        })
        if len(top_viral_notes) >= 8:
            break

    imitation_plans = []
    for p in (daily.get("action_plans") or [])[:3]:
        imitation_plans.append({
            "priority": p.get("priority") or 1,
            "format": p.get("format") or "爆款复刻方案",
            "benchAuthor": p.get("benchmark_author") or "",
            "benchTitle": p.get("benchmark_title") or "",
            "benchStats": p.get("benchmark_stats") or "",
            "newTitle": p.get("recommended_title") or "",
            "assets": p.get("asset_code") or "",
            "keep": p.get("imitate_keep") or ((p.get("three_fixes") or ["", ""])[1] if len(p.get("three_fixes") or []) > 1 else ""),
            "modify": p.get("modify_upgrade") or ((p.get("three_fixes") or ["", "", ""])[2] if len(p.get("three_fixes") or []) > 2 else ""),
        })

    return {
        "generatedAt": daily.get("generated_at") or niche.get("generated_at") or "2026-12-11 09:55",
        "douyinTrends": douyin_trends,
        "xhsOfficialTopics": xhs_topics,
        "topViralNotes": top_viral_notes,
        "imitationPlans": imitation_plans,
    }


def get_desktop_deliverables():
    scan_root = XHS_MASTER_DIR if XHS_MASTER_DIR.exists() else DESKTOP_DIR
    if not scan_root.exists():
        return []
    dirs = [
        d for d in scan_root.iterdir()
        if d.is_dir() and d.name.startswith("小红书")
    ]
    dirs.sort(key=lambda d: int((re.search(r"第(\d+)篇", d.name) or [0, "0"])[1]), reverse=True)
    out = []
    for d in dirs[:30]:
        slides = [
            {"name": f.name, "path": str(f)}
            for f in sorted(d.iterdir())
            if f.is_file() and re.match(r"^P\d+.*\.(png|jpg|jpeg|webp)$", f.name, re.I)
        ]
        raw_sub = d / "高清无字真人实拍原图"
        raw_portraits = [
            {"name": f.name, "path": str(f)}
            for f in sorted(raw_sub.iterdir())
            if f.is_file() and re.search(r"\.(png|jpg|jpeg|webp)$", f.name, re.I)
        ] if raw_sub.exists() else []
        title = safe_read_text(d / "title.txt").strip() or d.name
        content = safe_read_text(d / "content.txt").strip() or safe_read_text(d / "小红书直接复制文案.txt").strip()
        out.append({
            "dirName": d.name,
            "fullDir": str(d),
            "title": title,
            "content": content,
            "slidesCount": len(slides),
            "slides": slides,
            "rawPortraits": raw_portraits,
        })
    return out


def apply_optical_realism(im: Image.Image, lighting_id: str) -> Image.Image:
    """Preserve native optical roll-off (NO artificial digital unsharp-masking) and add subtle zero-mean CMOS/film luminance grain."""
    mode_obj = next((m for m in LIGHTING_MODES if m["id"] == lighting_id), LIGHTING_MODES[0])
    grain_kind = mode_obj.get("grain", "iphone")
    if grain_kind == "none":
        return im
    sigma = 7.2 if grain_kind == "film" else 4.4
    try:
        y, cb, cr = im.convert("YCbCr").split()
        mid = Image.new("L", im.size, 128)
        noise = Image.effect_noise(im.size, sigma)
        pos = ImageChops.subtract(noise, mid)
        neg = ImageChops.subtract(mid, noise)
        y_grained = ImageChops.subtract(ImageChops.add(y, pos), neg)
        return Image.merge("YCbCr", (y_grained, cb, cr)).convert("RGB")
    except Exception:
        return im


def start_gpt26_job(face_id: str, pose_id: str, costume_id: str, custom_prompt: str, size: str = "1024x1536", scene_id: str = "auto", use_depth: bool = False, lighting_id: str = "raw_dappled_iphone"):
    global LAST_BALANCE
    api_key = get_yeelo_api_key()
    if not api_key:
        return {"ok": False, "error": "尚未配置生图 API Key，请点击右上角「GPT-IMAGE-2.6」徽章粘贴密钥（仅保存在本机，不上传 Git）"}
    cat = ensure_catalog_loaded()
    fid = face_id.replace(".webp", "")
    pid = pose_id.replace(".webp", "")
    cid = costume_id.replace(".webp", "")
    face_obj = next((x for x in cat["portraits"] if x["id"] == fid), cat["portraits"][0])
    pose_obj = next((x for x in cat["poses"] if x["id"] == pid), cat["poses"][0])
    cost_obj = next((x for x in cat["costumes"] if x["id"] == cid), cat["costumes"][0])

    valid_sizes = {"1024x1536", "1024x1024", "1536x1024"}
    img_size = size if size in valid_sizes else "1024x1536"
    valid_light_ids = {m["id"] for m in LIGHTING_MODES if m["id"] != "auto"}
    if lighting_id == "auto" or lighting_id not in valid_light_ids:
        light_mode_id = cost_obj.get("recommendedLightingId") or "raw_dappled_iphone"
    else:
        light_mode_id = lighting_id

    job_id = f"gpt26_{int(time.time() * 1000)}_{uuid.uuid4().hex[:4]}"
    AI_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    ts_sec = int(time.time())
    out_file = AI_OUTPUT_DIR / f"Workbench_gpt-image-2.6_{cost_obj['id']}_{ts_sec}_{uuid.uuid4().hex[:4]}.png"
    meta_file = out_file.with_suffix(".json")

    JOBS[job_id] = {
        "jobId": job_id,
        "kind": "gpt26",
        "status": "running",
        "faceId": face_obj["id"],
        "poseId": pose_obj["id"],
        "costumeId": cost_obj["id"],
        "lightingId": light_mode_id,
        "size": img_size,
        "startedAt": datetime.now().strftime("%H:%M:%S"),
        "message": f"⏳ 正在提交 ({face_obj['id']} + {pose_obj['angle']} + {cost_obj['id']}) 真实光影冲印...",
    }

    def worker():
        global LAST_BALANCE
        try:
            def to_data_url(p):
                im = Image.open(p).convert("RGB")
                buf = io.BytesIO()
                im.save(buf, format="PNG")
                return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

            def mcp_call(tname, args):
                body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tname, "arguments": args}}
                req = urllib.request.Request(
                    "https://img.yeelo.fun/api/mcp",
                    data=json.dumps(body).encode("utf-8"),
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "User-Agent": "Mozilla/5.0",
                        "Content-Type": "application/json",
                        "Accept": "application/json, text/event-stream",
                    },
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=45) as r:
                    raw = json.loads(r.read().decode("utf-8", "replace"))
                content = raw.get("result", {}).get("content", [])
                if content and content[0].get("type") == "text":
                    return json.loads(content[0]["text"])
                return raw

            pose_ref_path = pose_obj["depthPath"] if (use_depth and os.path.exists(pose_obj["depthPath"])) else pose_obj["path"]
            sub = mcp_call("generate_image", {
                "request_id": f"wb-gpt26-{uuid.uuid4().hex[:10]}",
                "model": "gpt-image-2.6",
                "prompt": custom_prompt,
                "image_data_urls": [
                    to_data_url(face_obj["path"]),
                    to_data_url(pose_ref_path),
                    to_data_url(cost_obj["path"]),
                ],
                "parameters": {"size": img_size, "quality": "auto", "n": 1, "output_format": "png"},
            })
            task_id = sub.get("task_id")
            balance = (sub.get("credit") or {}).get("balance")
            if balance is not None:
                LAST_BALANCE = str(balance)
            if not task_id:
                JOBS[job_id].update({"status": "error", "message": f"❌ 提交失败: {sub}"})
                return

            for step in range(65):
                time.sleep(3.5)
                st = mcp_call("get_task", {"kind": "image", "task_id": str(task_id)})
                status = st.get("status")
                JOBS[job_id]["message"] = f"🎨 gpt-image-2.6 渲染中 ({cost_obj['id']} · 第 {step + 1} 轮)..."
                if status == "done":
                    urls = re.findall(r'https://[^\s"\'<>]+', json.dumps(st))
                    if urls:
                        req = urllib.request.Request(urls[0], headers={"User-Agent": "Mozilla/5.0"})
                        with urllib.request.urlopen(req, timeout=30) as ir:
                            out_file.write_bytes(ir.read())
                        im = Image.open(out_file).convert("RGB")
                        im = apply_optical_realism(im, light_mode_id)
                        im.save(out_file, quality=95)
                        safe_write_json(meta_file, {
                            "faceId": face_obj["id"],
                            "poseId": pose_obj["id"],
                            "costumeId": cost_obj["id"],
                            "sceneId": scene_id,
                            "lightingId": light_mode_id,
                            "size": img_size,
                            "prompt": custom_prompt,
                            "createdAt": datetime.now().strftime("%m-%d %H:%M"),
                        })
                        JOBS[job_id].update({
                            "status": "done",
                            "imagePath": str(out_file),
                            "balance": balance,
                            "message": f"✅ 出图成功：{out_file.name}",
                        })
                        return
                elif status in ("failed", "error", "cancelled", "canceled"):
                    JOBS[job_id].update({"status": "error", "message": f"❌ 生成失败: {st}"})
                    return
            JOBS[job_id].update({"status": "error", "message": "❌ 生成超时"})
        except Exception as e:
            JOBS[job_id].update({"status": "error", "message": f"❌ 异常: {e}"})

    threading.Thread(target=worker, daemon=True).start()
    return {"ok": True, "jobId": job_id}


def start_publish_package_job(full_dir: str, preview_only: bool = True):
    pkg_path = Path(full_dir)
    if not pkg_path.exists():
        return {"ok": False, "error": "package_dir_not_found"}
    slides = sorted([str(f) for f in pkg_path.iterdir() if f.is_file() and re.match(r"^P\d+.*\.(png|jpg|jpeg|webp)$", f.name, re.I)])
    title_file = pkg_path / "title.txt"
    content_file = pkg_path / "content.txt"
    if not slides or not title_file.exists() or not content_file.exists():
        return {"ok": False, "error": "缺少 P1..Pn 图片或 title.txt / content.txt"}

    job_id = f"pub_{int(time.time() * 1000)}"
    mode_label = "填充小红书预览草稿" if preview_only else "正式发布至小红书"
    JOBS[job_id] = {
        "jobId": job_id,
        "kind": "publish",
        "status": "running",
        "message": f"⏳ 正在通过 Chrome CDP {mode_label}：{pkg_path.name} ({len(slides)}张图)...",
    }

    def run_pub():
        cmd = [
            sys.executable,
            str(XHS_SCRIPTS_DIR / "publish_pipeline.py"),
            "--reuse-existing-tab",
            "--preserve-upload-paths",
            "--title-file", str(title_file),
            "--content-file", str(content_file),
            "--images", *slides,
        ]
        if preview_only:
            cmd.append("--preview")
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        ok = proc.returncode == 0
        JOBS[job_id] = {
            "jobId": job_id,
            "kind": "publish",
            "status": "done" if ok else "error",
            "message": f"✅ 已完成{mode_label}！请在 Chrome 创作者中心查看。" if ok else f"❌ 发布异常: {(proc.stderr or proc.stdout)[-220:]}",
        }

    threading.Thread(target=run_pub, daemon=True).start()
    return {"ok": True, "jobId": job_id}


class WorkbenchHTTPHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _send_cors_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def do_OPTIONS(self):
        self.send_response(204)
        self._send_cors_headers()
        self.end_headers()

    def _send_json(self, obj, status=200):
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self._send_cors_headers()
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        route = parsed.path
        length = int(self.headers.get("Content-Length") or 0)
        body_bytes = self.rfile.read(length) if length > 0 else b"{}"
        try:
            payload = json.loads(body_bytes.decode("utf-8"))
        except Exception:
            payload = {}

        if route == "/api/set_api_key":
            new_key = str(payload.get("apiKey") or "").strip()
            if new_key.lower().startswith("bearer "):
                new_key = new_key[7:].strip()
            save_local_config({"yeeloApiKey": new_key})
            self._send_json({"ok": True, "hasApiKey": bool(new_key)})
            return

        if route == "/api/start_gpt26":
            self._send_json(start_gpt26_job(
                face_id=str(payload.get("face") or "xhsface0003"),
                pose_id=str(payload.get("pose") or "xhs_viral_P001_front"),
                costume_id=str(payload.get("costume") or "WIN-0211"),
                custom_prompt=str(payload.get("prompt") or ""),
                size=str(payload.get("size") or "1024x1536"),
                scene_id=str(payload.get("sceneId") or "auto"),
                use_depth=bool(payload.get("useDepth")),
                lighting_id=str(payload.get("lightingId") or "raw_dappled_iphone"),
            ))
            return

        if route == "/api/favorite":
            self._send_json(toggle_favorite(
                str(payload.get("type") or "costume"),
                str(payload.get("id") or ""),
            ))
            return

        if route == "/api/publish_package":
            self._send_json(start_publish_package_job(
                str(payload.get("fullDir") or ""),
                preview_only=bool(payload.get("previewOnly", True)),
            ))
            return

        if route == "/api/delete_output":
            target = str(payload.get("path") or "")
            try:
                p = Path(target).resolve()
                if str(p).lower().startswith(str(AI_OUTPUT_DIR.resolve()).lower()) and p.exists():
                    p.unlink(missing_ok=True)
                    p.with_suffix(".json").unlink(missing_ok=True)
                    self._send_json({"ok": True})
                    return
            except Exception as e:
                self._send_json({"ok": False, "error": str(e)})
                return
            self._send_json({"ok": False, "error": "invalid_path"})
            return

        self.send_error(404)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        route = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)
        param = lambda k, d="": (qs.get(k) or [d])[0]

        if route == "/" or route == "/index.html":
            html = build_workbench_html().encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self._send_cors_headers()
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
            return

        if route == "/api/state":
            cat = ensure_catalog_loaded()
            portraits_list = cat["portraits"]
            poses_list = cat["poses"]
            costumes_list = cat["costumes"]
            face0 = next((x for x in portraits_list if x["id"] == "xhsface0003"), portraits_list[0] if portraits_list else None)
            cost0 = next((x for x in costumes_list if x["id"] == "WIN-0211"), costumes_list[0] if costumes_list else None)
            rec_pid0 = (cost0 or {}).get("recommendedPoseId") or "xhs_viral_P006_diag"
            pose0 = next((x for x in poses_list if x["id"] == rec_pid0), poses_list[0] if poses_list else None)
            self._send_json({
                "ok": True,
                "hasApiKey": bool(get_yeelo_api_key()),
                "repoRoot": str(REPO_ROOT),
                "balance": LAST_BALANCE,
                "counts": cat["counts"],
                "scenes": SCENE_PRESETS,
                "lightingModes": LIGHTING_MODES,
                "favorites": load_favorites(),
                "defaultSelection": {"face": face0, "pose": pose0, "costume": cost0},
                "aiOutputs": get_ai_outputs_gallery(),
                "activeJobs": list(JOBS.values())[-10:],
                "analytics": parse_analytics_table(),
                "templates": get_templates_catalog(),
                "radar": get_radar_summary(),
                "deliverables": get_desktop_deliverables(),
            })
            return

        if route == "/api/outputs":
            self._send_json({"ok": True, "items": get_ai_outputs_gallery(), "balance": LAST_BALANCE})
            return

        if route == "/api/catalog":
            self._send_json(query_catalog(
                qtype=param("type", "costume"),
                category=param("category", "all"),
                angle=param("angle", "all"),
                q=param("q", ""),
                page=param("page", "1"),
                page_size=param("pageSize", "48"),
                grouped=param("grouped", "0"),
            ))
            return

        if route == "/api/random_combo":
            import random
            cat = ensure_catalog_loaded()
            f_pool = [x for x in cat["portraits"] if x["isXhs"] or x["featured"]] or cat["portraits"]
            c_type = param("season", "all")
            c_pool = [x for x in cat["costumes"] if not x["isAnime"] and (c_type == "all" or c_type in x["category"])] or cat["costumes"]
            chosen_cost = random.choice(c_pool)
            matched_pids = chosen_cost.get("stylePoseIds") or ["xhs_viral_P001_front"]
            chosen_pid = random.choice(matched_pids)
            chosen_pose = next((x for x in cat["poses"] if x["id"] == chosen_pid), cat["groupedPoses"][0])
            self._send_json({
                "ok": True,
                "face": random.choice(f_pool),
                "pose": chosen_pose,
                "costume": chosen_cost,
            })
            return

        if route == "/api/item":
            cat = ensure_catalog_loaded()
            t = param("type", "")
            iid = param("id", "").replace(".webp", "")
            pool = cat["portraits"] if t == "portrait" else (cat["poses"] if t == "pose" else cat["costumes"])
            found = next((x for x in pool if x["id"] == iid), None)
            self._send_json({"ok": True, "item": found})
            return

        if route == "/api/img":
            target = param("path", "")
            if not target:
                self.send_error(404)
                return
            try:
                p = Path(target).resolve()
                low = str(p).lower()
                if not any(low.startswith(r) for r in ALLOWED_ROOTS) or not p.exists():
                    self.send_error(404)
                    return
                mime = mimetypes.guess_type(str(p))[0] or "image/webp"
                data = p.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", mime)
                self._send_cors_headers()
                self.send_header("Cache-Control", "public, max-age=3600")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            except Exception:
                self.send_error(404)
            return

        if route == "/api/start_gpt26":
            self._send_json(start_gpt26_job(
                param("face", "xhsface0003"),
                param("pose", "xhs_viral_P001_front"),
                param("costume", "WIN-0211"),
                param("prompt", ""),
                param("size", "1024x1536"),
                param("sceneId", "auto"),
                False,
                param("lightingId", "raw_dappled_iphone"),
            ))
            return

        if route == "/api/job_status":
            jid = param("jobId", "")
            if jid:
                job = JOBS.get(jid)
                self._send_json({"ok": bool(job), **(job or {"error": "not_found"})})
            else:
                self._send_json({"ok": True, "jobs": list(JOBS.values())[-12:], "balance": LAST_BALANCE})
            return

        if route == "/api/run_script":
            kind = param("kind", "")
            smap = {
                "sync_xhs": SCRATCH_DIR / "scrape_xhs_latest.py",
                "run_radar": WORKSPACE_DIR / "daily_trend_radar.py",
            }
            sp = smap.get(kind)
            if not sp or not sp.exists():
                self._send_json({"ok": False, "error": "script_not_found"})
                return
            jid = f"{kind}_{int(time.time() * 1000)}"
            JOBS[jid] = {"jobId": jid, "kind": kind, "status": "running", "message": f"⏳ 正在执行 {sp.name}..."}

            def run_bg():
                proc = subprocess.run([sys.executable, str(sp)], capture_output=True, text=True, encoding="utf-8", errors="replace")
                JOBS[jid] = {
                    "jobId": jid,
                    "kind": kind,
                    "status": "done" if proc.returncode == 0 else "error",
                    "message": "✅ 同步完成！数据看板已更新。" if proc.returncode == 0 else f"⚠️ 执行结束: {proc.stderr[-200:]}",
                }
            threading.Thread(target=run_bg, daemon=True).start()
            self._send_json({"ok": True, "jobId": jid})
            return

        self.send_error(404)


def ensure_http_server_started():
    def serve():
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", LOCAL_PORT), WorkbenchHTTPHandler)
            srv.serve_forever()
        except Exception:
            pass
    t = threading.Thread(target=serve, daemon=True)
    t.start()


def build_workbench_html() -> str:
    idx_file = PLUGIN_ROOT / "sidecars" / "workbench" / "index.html"
    html = idx_file.read_text(encoding="utf-8")
    html = html.replace("const API_BASE = '';", f"const API_BASE = '{LOCAL_BASE}';")
    return html


def main():
    ensure_catalog_loaded()
    ensure_http_server_started()

    csp_meta = {
        "ui": {
            "prefersBorder": False,
            "csp": {
                "resourceDomains": [LOCAL_BASE, "https://www.gstatic.com"],
                "connectDomains": [LOCAL_BASE],
            },
        }
    }

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except Exception:
            continue
        req_id = msg.get("id")
        method = msg.get("method", "")

        if method == "initialize":
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "resources": {"listChanged": False},
                    },
                    "serverInfo": {"name": "suzhiyi-workbench", "version": "3.0.0"},
                },
            }
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
        elif method == "notifications/initialized":
            continue
        elif method == "tools/list":
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "tools": [
                        {
                            "name": "open_suzhiyi_workbench",
                            "title": "苏织意工作台",
                            "description": "打开苏织意 AI 服装实景导演一站式创作工作台 v3.0（全量 6,436 款资产、智能实景匹配、并发出图画廊、2.5倍微距检视镜、25篇数据看板与一键发布）。",
                            "inputSchema": {
                                "type": "object",
                                "properties": {
                                    "tab": {
                                        "type": "string",
                                        "description": "默认打开的标签页: studio | outputs | templates | radar | analytics | deliverables",
                                    }
                                },
                            },
                            "_meta": {
                                "ui": {
                                    "resourceUri": APP_URI,
                                    "visibility": ["model", "app"],
                                },
                                "com.google.antigravity/ui": {
                                    "entrypoints": [
                                        {"type": "aux_pane", "title": "苏织意工作台"},
                                        {"type": "global", "title": "苏织意工作台"},
                                    ]
                                },
                            },
                        }
                    ]
                },
            }
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
        elif method == "resources/list":
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "resources": [
                        {
                            "uri": APP_URI,
                            "name": "苏织意｜AI服装创作工作台 v3.0",
                            "mimeType": "text/html;profile=mcp-app",
                            "_meta": csp_meta,
                        }
                    ]
                },
            }
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
        elif method == "resources/read":
            uri = (msg.get("params") or {}).get("uri", "")
            html = build_workbench_html()
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "contents": [
                        {
                            "uri": uri or APP_URI,
                            "mimeType": "text/html;profile=mcp-app",
                            "text": html,
                            "_meta": csp_meta,
                        }
                    ]
                },
            }
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
        elif method == "tools/call":
            args = (msg.get("params") or {}).get("arguments") or {}
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": "已为您打开并升级「苏织意｜AI服装实景导演工作台 v3.0」。",
                        }
                    ],
                    "structuredContent": {"tab": args.get("tab", "studio")},
                },
            }
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
        elif req_id is not None:
            resp = {"jsonrpc": "2.0", "id": req_id, "result": {}}
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
