import { spawn } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, readdirSync, statSync, writeFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { basename, dirname, extname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { SidecarApp, Response } from 'sidecar_sdk';

const __dirname = dirname(fileURLToPath(import.meta.url));
const PLUGIN_ROOT = resolve(__dirname, '..', '..');
const DATA_SNAPSHOT_DIR = join(PLUGIN_ROOT, 'data');
const HOME_DIR = homedir();
const LOCAL_CONFIG_FILE = join(HOME_DIR, '.gemini', 'config', 'suzhiyi-workbench.local.json');

function loadLocalConfig() {
  try {
    if (existsSync(LOCAL_CONFIG_FILE)) {
      return JSON.parse(readFileSync(LOCAL_CONFIG_FILE, 'utf-8')) || {};
    }
  } catch {}
  return {};
}

function getYeeloApiKey() {
  if (process.env.YEELO_API_KEY && process.env.YEELO_API_KEY.trim()) {
    return process.env.YEELO_API_KEY.trim();
  }
  return String(loadLocalConfig().yeeloApiKey || '').trim();
}

function discoverRepoRoot(cfg) {
  const candidates = [
    process.env.SUZHIYI_REPO_ROOT,
    cfg.repoRoot,
    resolve(PLUGIN_ROOT, '..'),
    join(HOME_DIR, 'ai-pose-studio'),
    join(HOME_DIR, 'Desktop', 'ai-pose-studio'),
    join(HOME_DIR, 'Documents', 'GitHub', 'ai-pose-studio'),
    join(HOME_DIR, 'Documents', 'ai-pose-studio'),
    join(HOME_DIR, 'Projects', 'ai-pose-studio'),
  ].filter(Boolean);
  const wbRoot = join(HOME_DIR, 'WorkBuddy');
  if (existsSync(wbRoot)) {
    try {
      for (const d of readdirSync(wbRoot).sort().reverse()) {
        const cand = join(wbRoot, d, 'github_assets_repo');
        if (existsSync(cand)) candidates.push(cand);
      }
    } catch {}
  }
  for (const c of candidates) {
    if (existsSync(join(c, 'ai-pose-outfit-studio', 'references', 'costume-zh.json'))) {
      return resolve(c);
    }
  }
  return resolve(join(HOME_DIR, 'ai-pose-studio'));
}

const INIT_CFG = loadLocalConfig();
const REPO_ROOT = discoverRepoRoot(INIT_CFG);
const WORKSPACE_DIR = (INIT_CFG.workspaceDir && existsSync(INIT_CFG.workspaceDir)) ? INIT_CFG.workspaceDir : resolve(REPO_ROOT, '..');
const ASSETS_DIR = join(REPO_ROOT, 'assets');
const REFS_DIR = join(REPO_ROOT, 'ai-pose-outfit-studio', 'references');
const REPORTS_DIR = join(WORKSPACE_DIR, 'reports');
const DESKTOP_DIR = (INIT_CFG.desktopDir && existsSync(INIT_CFG.desktopDir)) ? INIT_CFG.desktopDir : join(HOME_DIR, 'Desktop');
const XHS_MASTER_DIR = join(DESKTOP_DIR, '小红书_苏织意AI服装创作总库');
const SCRATCH_DIR = (INIT_CFG.scratchDir && existsSync(INIT_CFG.scratchDir)) ? INIT_CFG.scratchDir : DATA_SNAPSHOT_DIR;
const DSH_CASES_PATH = join(HOME_DIR, '.dsh', 'dsh-imagegen', 'templates', 'canghe', 'cases.json');
const PYTHON_EXE = INIT_CFG.pythonExe || process.env.SUZHIYI_PYTHON || 'python';

const ALLOWED_ROOTS = [
  resolve(REPO_ROOT).toLowerCase(),
  resolve(DESKTOP_DIR).toLowerCase(),
  resolve(PLUGIN_ROOT).toLowerCase(),
  resolve(join(HOME_DIR, '.gemini', 'antigravity', 'brain')).toLowerCase(),
  resolve(join(HOME_DIR, '.dsh')).toLowerCase(),
];

const MIME_MAP = {
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.webp': 'image/webp',
  '.svg': 'image/svg+xml',
};

function safeReadJson(p, fallback = null) {
  try {
    if (!existsSync(p)) return fallback;
    return JSON.parse(readFileSync(p, 'utf-8'));
  } catch {
    return fallback;
  }
}

function safeReadText(p, fallback = '') {
  try {
    if (!existsSync(p)) return fallback;
    return readFileSync(p, 'utf-8');
  } catch {
    return fallback;
  }
}

// ---------------------------------------------------------------------------
// Load Full 6,436+ Asset Catalogs into Memory Once
// ---------------------------------------------------------------------------
let CATALOG_CACHE = null;

const FEATURED_COSTUME_NOTES = {
  'WIN-0211': {
    badge: '🔥 待拍王牌 (推荐第23篇)',
    noteTitle: 'AI皮风衣像塑料袋还改版？先改这3处',
    fabricAnchor: '哑光黑头层小牛皮过膝长款风衣，自然细腻皮纹与柔和漫反射折痕，无廉价黑塑料垃圾袋油光',
    structureAnchor: '大翻领枪驳领明线 + 炭灰粗针竖罗纹高领毛衣内搭 + 黑色A字中长半裙 + 手提黑色软皮托特包 + 黑色及膝高筒真皮骑士靴（零露腿）',
    negativeAnchor: '避免黑塑料雨衣反光、避免漏掉手提托特包、避免高领毛衣纹理糊成一片',
    priority: 100,
  },
  'WIN-0169': {
    badge: '✅ 第22篇已发 (6b07ab0e)',
    noteTitle: 'AI棉服羽绒像塑料还丢帽？先改这3处',
    fabricAnchor: '奶油米白哑光微皱防风锦纶短棉服，自然充绒蓬松微褶，冬日柔和自然光不泛塑料油光',
    structureAnchor: '同色粗针竖罗纹针织冷帽 + 同色粗针毛衣内搭 + 立领金属暗扣与下摆弹力抽绳扣 + 黑色大斜挎包 + 炭黑垂感阔腿西装裤',
    negativeAnchor: '避免塑料雨衣高光、避免充气气球质感、避免漏掉冷帽与下摆抽绳扣',
    priority: 95,
  },
  'WIN-0212': {
    badge: '🏆 第21篇已发 (70分钟1赞1藏)',
    noteTitle: 'AI皮草大衣像塑料还改版？先改这3处',
    fabricAnchor: '烟灰色过膝长款狐狸毛感皮草大衣，底绒厚实银尖毛针根根分明，柔和自然光不泛塑料油光',
    structureAnchor: '领口黑色哑光丝绒蝴蝶结 + 黑色细皮带配金属方扣收腰 + 奶油白重磅竖罗纹针织阔腿长裤 + 黑色真皮短靴',
    negativeAnchor: '避免毛簇粘连塑料结块、避免漏掉黑丝绒领结与金扣细腰带',
    priority: 94,
  },
  'WIN-0229': {
    badge: '✅ 第20篇已发 (4.60% CTR / 18s停留)',
    noteTitle: 'AI呢大衣像纸板还改版？先改这3处',
    fabricAnchor: '深咖色重磅双面澳毛大衣，表面细腻起绒质感与垂顺挺括折痕，告别硬纸板死黑感',
    structureAnchor: '大翻领双排扣过膝廓形 + 黑色竖罗纹圆领毛衣内搭 + 复古蓝水洗高腰直筒牛仔长裤 + 深咖银扣单肩包 + 哑光黑切尔西靴',
    negativeAnchor: '避免硬纸板无起绒感、避免牛仔裤像蓝纸筒、避免漏掉单肩包',
    priority: 93,
  },
};

function ensureCatalogLoaded() {
  if (CATALOG_CACHE) return CATALOG_CACHE;

  // 1. Portraits (1,519)
  const rawPortraits = safeReadJson(join(REFS_DIR, 'portrait-zh.json'), []);
  const portraits = rawPortraits.map((item) => {
    const id = String(item.id || '');
    const isXhs = id.startsWith('xhsface');
    const relPath = String(item['图片'] || `assets/portrait/${id}.webp`).replace(/\//g, '\\');
    const absPath = join(REPO_ROOT, relPath);
    const hairLen = String(item['发长'] || '其他');
    const zone = String(item['分区'] || '正脸参考');
    const title = String(item['标题'] || item['发型名称'] || id);
    const hairDesc = String(item['发型名称'] || title);
    const featured = Boolean(item['精选']);
    const hot = Boolean(item['热门']);
    let priority = 0;
    if (id === 'xhsface0003') priority = 100;
    else if (isXhs) priority = 80;
    else if (featured && hot) priority = 60;
    else if (featured) priority = 40;
    else if (hot) priority = 20;

    return {
      id,
      file: `${id}.webp`,
      title,
      hairLen,
      hairDesc,
      zone,
      featured,
      hot,
      isXhs,
      badge: isXhs ? '🔥 网红爆款脸' : (featured ? '★ 精选脸模' : hairLen),
      search: `${id} ${zone} ${hairLen} ${hairDesc} ${title} ${item['检索'] || ''}`.toLowerCase(),
      path: absPath,
      priority,
    };
  }).sort((a, b) => b.priority - a.priority || a.id.localeCompare(b.id));

  // 2. Poses (1,499 3D White Mannequins + 1,499 3D Depth Maps)
  const rawPoses = safeReadJson(join(REFS_DIR, 'pose-zh.json'), []);
  const poseGroupMap = new Map(); // groupKey -> { angle -> item }
  const poses = rawPoses.map((item) => {
    const id = String(item.id || '');
    const system = String(item['体系'] || '全身单人');
    const code = String(item['姿势编号'] || '');
    const cat = String(item['分类'] || '站姿');
    const name = String(item['姿势名称'] || id);
    const angle = String(item['角度'] || '正面');
    const relImg = String(item['图片'] || `assets/pose/${id}.webp`).replace(/\//g, '\\');
    const relDepth = String(item['深度图'] || `assets/pose_depth/${id}.webp`).replace(/\//g, '\\');
    const absImg = join(REPO_ROOT, relImg);
    const absDepth = join(REPO_ROOT, relDepth);
    const isViral = id.startsWith('xhs_') || system.includes('网红');
    let priority = 0;
    if (id === 'xhs_viral_P001_front') priority = 100;
    else if (id.startsWith('xhs_viral_P001')) priority = 95;
    else if (system.includes('爆款OOTD')) priority = 85;
    else if (system.includes('小红书抖音')) priority = 75;
    else if (system.includes('标准系') && angle === '正面') priority = 50;
    else if (angle === '正面') priority = 30;

    const groupKey = id.replace(/_(front|diag|side|high|low)$/i, '');
    const entry = {
      id,
      file: `${id}.webp`,
      groupKey,
      system,
      code,
      category: cat,
      name,
      angle,
      isViral,
      badge: `${angle} · ${code || cat}`,
      search: `${id} ${system} ${code} ${cat} ${name} ${angle} ${item['检索'] || ''}`.toLowerCase(),
      path: absImg,
      depthPath: absDepth,
      priority,
    };
    if (!poseGroupMap.has(groupKey)) poseGroupMap.set(groupKey, []);
    poseGroupMap.get(groupKey).push({ id: entry.id, angle: entry.angle, path: entry.path, depthPath: entry.depthPath });
    return entry;
  }).sort((a, b) => b.priority - a.priority || a.id.localeCompare(b.id));

  // Attach sibling 5-angle list to each pose
  for (const p of poses) {
    p.siblings = poseGroupMap.get(p.groupKey) || [];
  }

  // 3. Costumes (1,455 real outfits + 464 anime/stylized outfits = 1,919)
  const rawCostumes = safeReadJson(join(REFS_DIR, 'costume-zh.json'), []);
  const rawAnime = safeReadJson(join(REFS_DIR, 'costume-anime-zh.json'), []);

  const buildCostumeEntry = (item, isAnime = false) => {
    const id = String(item.id || '');
    const cat = isAnime ? `二次元·${item['分类'] || '潮服'}` : String(item['分类'] || '冬季穿搭');
    const name = String(item['服装名称'] || id);
    const tags = Array.isArray(item['标签']) ? item['标签'] : [];
    const kw = String(item['关键词'] || '');
    const relImg = String(item['图片'] || (isAnime ? `assets/anime/${id}.webp` : `assets/costume/${id}.webp`)).replace(/\//g, '\\');
    const absPath = join(REPO_ROOT, relImg);

    const feat = FEATURED_COSTUME_NOTES[id];
    let priority = feat ? feat.priority : 0;
    if (!feat) {
      if (cat.includes('网红') && cat.includes('冬')) priority = 85;
      else if (cat.includes('网红')) priority = 80;
      else if (cat === '冬季穿搭') priority = 60;
      else if (cat === '秋季穿搭') priority = 40;
      else if (!isAnime) priority = 20;
    }

    const fabricAnchor = feat
      ? feat.fabricAnchor
      : `${name}（${tags.slice(0, 5).join(' / ')}），真实天然面料微距肌理与自然立体垂坠褶皱，冬日柔和自然光漫反射，零塑料假亮光`;
    const structureAnchor = feat
      ? feat.structureAnchor
      : `严格按照参考图3平铺原衣（${id}：${name}）1:1锁定领口、门襟、袖口、腰线、配饰包袋与下装鞋履结构`;
    const negativeAnchor = feat
      ? feat.negativeAnchor
      : `避免塑料反光、避免版型改版或漏掉 ${tags.slice(0, 3).join('/')} 细节`;
    const noteTitle = feat
      ? feat.noteTitle
      : `AI${tags[0] || '穿搭'}像塑料还改版？先改这3处 (${id})`;

    return {
      id,
      file: `${id}.webp`,
      code: id,
      category: cat,
      isAnime,
      name,
      tags,
      keywords: kw,
      badge: feat ? feat.badge : `${id} · ${cat}`,
      noteTitle,
      fabricAnchor,
      structureAnchor,
      negativeAnchor,
      search: `${id} ${cat} ${name} ${tags.join(' ')} ${kw} ${item['检索'] || ''}`.toLowerCase(),
      path: absPath,
      priority,
    };
  };

  const costumes = [
    ...rawCostumes.map((c) => buildCostumeEntry(c, false)),
    ...rawAnime.map((c) => buildCostumeEntry(c, true)),
  ].sort((a, b) => b.priority - a.priority || a.id.localeCompare(b.id));

  CATALOG_CACHE = {
    counts: {
      portraits: portraits.length,
      poses: poses.length,
      poseDepths: poses.length,
      costumesReal: rawCostumes.length,
      costumesAnime: rawAnime.length,
      costumesTotal: costumes.length,
      grandTotal: portraits.length + poses.length * 2 + costumes.length,
    },
    portraits,
    poses,
    costumes,
  };
  return CATALOG_CACHE;
}

function queryCatalog({ type, category = 'all', angle = 'all', q = '', page = 1, pageSize = 48 }) {
  const cat = ensureCatalogLoaded();
  const kw = String(q || '').trim().toLowerCase();
  const pg = Math.max(1, parseInt(page, 10) || 1);
  const ps = Math.min(120, Math.max(12, parseInt(pageSize, 10) || 48));

  let list = [];
  if (type === 'portrait') {
    list = cat.portraits.filter((item) => {
      if (category === 'xhs' && !item.isXhs) return false;
      if (category === 'featured' && !item.featured && !item.hot && !item.isXhs) return false;
      if (category !== 'all' && category !== 'xhs' && category !== 'featured' && item.hairLen !== category) return false;
      if (kw && !item.search.includes(kw)) return false;
      return true;
    });
  } else if (type === 'pose') {
    list = cat.poses.filter((item) => {
      if (category === 'viral' && !item.isViral) return false;
      if (category !== 'all' && category !== 'viral' && item.system !== category && item.category !== category) return false;
      if (angle !== 'all' && item.angle !== angle) return false;
      if (kw && !item.search.includes(kw)) return false;
      return true;
    });
  } else {
    list = cat.costumes.filter((item) => {
      if (category === 'winter' && !item.category.includes('冬')) return false;
      else if (category === 'autumn' && !item.category.includes('秋')) return false;
      else if (category === 'spring' && !item.category.includes('春')) return false;
      else if (category === 'summer' && !item.category.includes('夏')) return false;
      else if (category === 'viral' && !item.category.includes('网红') && !FEATURED_COSTUME_NOTES[item.id]) return false;
      else if (category === 'party' && !item.category.includes('派对') && !item.category.includes('礼服')) return false;
      else if (category === 'home' && !item.category.includes('居家')) return false;
      else if (category === 'resort' && !item.category.includes('泳装')) return false;
      else if (category === 'anime' && !item.isAnime) return false;
      else if (category !== 'all' && !['winter', 'autumn', 'spring', 'summer', 'viral', 'party', 'home', 'resort', 'anime'].includes(category) && item.category !== category) return false;
      if (kw && !item.search.includes(kw)) return false;
      return true;
    });
  }

  const total = list.length;
  const totalPages = Math.max(1, Math.ceil(total / ps));
  const safePage = Math.min(pg, totalPages);
  const start = (safePage - 1) * ps;
  const items = list.slice(start, start + ps);

  return {
    ok: true,
    type,
    total,
    page: safePage,
    pageSize: ps,
    totalPages,
    items,
  };
}

function parseAnalyticsTable() {
  const syncPath26 = join(SCRATCH_DIR, 'xhs_sync_2026-11-26.json');
  const syncPath25 = join(SCRATCH_DIR, 'xhs_sync_2026-11-25.json');
  const chosenSync = existsSync(syncPath26) ? syncPath26 : (existsSync(syncPath25) ? syncPath25 : '');
  if (!chosenSync) {
    const snap = safeReadJson(join(DATA_SNAPSHOT_DIR, 'analytics_snapshot.json'), null);
    if (snap && Array.isArray(snap.rows) && snap.rows.length) return snap;
  }
  const raw = chosenSync ? safeReadJson(chosenSync, {}) : {};
  const pages = [
    ...(raw.data_analysis_dom_p1 || []).slice(1),
    ...(raw.data_analysis_dom_p2 || []).slice(1),
    ...(raw.data_analysis_dom_p3 || []).slice(1),
  ];

  const rows = [];
  let totalImpr = 0;
  let totalViews = 0;
  let totalLikes = 0;
  let totalCollects = 0;
  let totalComments = 0;

  for (const line of pages) {
    const parts = String(line).split('\t').map((s) => s.trim()).filter(Boolean);
    if (parts.length < 10) continue;
    const titleLines = parts[0].split('\n').map((s) => s.trim()).filter(Boolean);
    const title = titleLines[0] || '未命名笔记';
    const pubTime = (titleLines[1] || '').replace('发布于', '').trim();
    const impr = parseInt(parts[1].replace(/,/g, ''), 10) || 0;
    const views = parseInt(parts[2].replace(/,/g, ''), 10) || 0;
    const ctr = parts[3] || '0%';
    const likes = parseInt(parts[4], 10) || 0;
    const comments = parseInt(parts[5], 10) || 0;
    const collects = parseInt(parts[6], 10) || 0;
    const follows = parseInt(parts[7], 10) || 0;
    const shares = parseInt(parts[8], 10) || 0;
    const dwell = parts[9] || '0s';

    totalImpr += impr;
    totalViews += views;
    totalLikes += likes;
    totalCollects += collects;
    totalComments += comments;

    rows.push({
      title,
      pubTime,
      impr,
      views,
      ctr,
      ctrNum: parseFloat(ctr) || 0,
      likes,
      comments,
      collects,
      follows,
      shares,
      dwell,
    });
  }

  return {
    syncedAt: raw.synced_at || '2026-11-26 10:46:38',
    accountName: '苏织意｜AI服装',
    accountId: '6046445251',
    followers: 8,
    likesAndCollects: 93,
    rolling7d: {
      period: '11-19 至 11-25',
      impressions: '7,894',
      impressionsDelta: '环比+87%',
      views: '452',
      viewsDelta: '超99%同类创作者',
      ctr: '5.7%',
      videoCompletion: '15.1%',
      interactions: '20 (超97%同行)',
      activityRank: '10 (超99%同行)',
    },
    totals: {
      notesCount: rows.length,
      impressions: totalImpr,
      views: totalViews,
      likes: totalLikes,
      collects: totalCollects,
      comments: totalComments,
    },
    rows,
  };
}

function getTemplatesCatalog() {
  const builtin = [
    {
      id: 'suzhiyi-macro-2k',
      category: '王牌爆款套系',
      title: '🔥 #FAF6EE 暖米纹纸微距放大镜 × gpt-image-2.6 三图锁版 (7图2K套系)',
      badge: '50%冷启动赞藏率 (第20/21/22篇主力)',
      desc: 'P1左右微距放大镜痛点对决 + P2 3×2局部微距解剖 + P3三层结构提示词卡 + P4三图锁版工作流 + P5/P6满画幅真人街拍 + P7三机位汇总。',
      prompt: '采用 #FAF6EE 暖米色质感纹纸 + #183024 墨绿粗黑大字 + #C85224 焦橙色手绘刷线与超大圆形微距放大镜，内嵌 gpt-image-2.6 三图同垫（脸模+3D白模+平铺原衣）1792x2400 2K 超清真人街拍。',
    },
    {
      id: 'suzhiyi-4looks-menu',
      category: '多套合集爆款',
      title: '🚀 1张脸穿齐4套冬装 · 同框封面 + 2×2编号点菜菜单 (7图套系)',
      badge: '首日460曝光 / 次日破540曝光 (第19篇验证)',
      desc: '对标 5,680 赞爆款 @啤酒的种草AI 四人同框封面 + 2,082 赞黑马 @DD-拾光葵 2×2 编号点菜图鉴，极强拉动右划停留时长（15s+）。',
      prompt: '顶部32%暖米色画廊留白压大字「1张脸穿齐4套冬装」，下方同一张脸女生并排穿01~04四套冬装 + 底部4枚原衣编号对照卡；P2为2x2四宫格编号菜单。',
    },
    {
      id: 'suzhiyi-916-runway-video',
      category: '真动态短视频',
      title: '🎬 9:16 街头走秀真动态 15 秒大片 (Google Drive 三图垫图 + 黄金前2.5s倒置)',
      badge: '15.7% 视频高完播率',
      desc: '0~2.5s 直接前置真人迎风迈步高光画面抓住停留，2.5~6s 闪回三图同垫锁版过程，6~15s 多机位走秀展示毛针/呢料动态垂感。',
      prompt: 'Vertical 9:16 candid winter street fashion runway walk, East Asian model from Reference 1 wearing exact outfit from Reference 3, natural fabric motion in winter breeze, sunlit European limestone street.',
    },
  ];

  const dshRaw = safeReadJson(DSH_CASES_PATH, { cases: [] });
  const dshCases = (dshRaw.cases || [])
    .filter((c) => {
      const cat = String(c.categoryZh || '');
      const scenes = JSON.stringify(c.scenes || []);
      return cat.includes('电商') || cat.includes('人像') || cat.includes('海报') || cat.includes('信息') || scenes.includes('Fashion');
    })
    .slice(0, 36)
    .map((c) => ({
      id: `dsh-${c.id}`,
      category: `Harness · ${c.categoryZh || '视觉排版'}`,
      title: `#${c.id} ${c.title}`,
      badge: c.sourceLabel || 'GPT-Image-2 精选',
      desc: `来自本地 DeepSeek Harness (awesome-gpt-image-2) 案例库 · 适配 gpt-image-2.6 杂志排版与分镜`,
      prompt: c.prompt || '',
    }));

  return [...builtin, ...dshCases];
}

function getRadarSummary() {
  const daily = safeReadJson(join(REPORTS_DIR, 'daily_trend_radar_latest.json'), {});
  const niche = safeReadJson(join(REPORTS_DIR, 'niche_viral_radar_latest.json'), null)
    || safeReadJson(join(DATA_SNAPSHOT_DIR, 'radar_snapshot.json'), {});

  const dyRaw = (daily.douyin && (daily.douyin.fashion_and_season_trends || []).length)
    ? daily.douyin.fashion_and_season_trends
    : ((daily.douyin && daily.douyin.top_general_trends) || []);
  const douyinTrends = dyRaw.length
    ? dyRaw.slice(0, 6).map((it) => ({
        rank: `TOP ${it.rank || '-'}`,
        topic: `#${it.word || ''}`,
        heat: `${it.hot_value_wan || 0}万`,
        hook: (it.matched_keywords && it.matched_keywords.length)
          ? `命中词：${it.matched_keywords.join(' / ')} · 结合实景冬装去塑料感切入`
          : '结合当季穿搭/原相机街拍热点借势',
      }))
    : [
        { rank: 'TOP 7', topic: '#淡人一周穿搭合集', heat: '927.9万', hook: '极简高智感冬装 / 哑光黑皮风衣与低饱和大衣' },
        { rank: 'TOP 15', topic: '#解锁冬日cleanfit穿搭', heat: '855.1万', hook: '奶油白短棉服 + 粗针冷帽 + 炭黑垂感阔腿裤' },
        { rank: 'TOP 32', topic: '#王氏过冬法则', heat: '771.4万', hook: '富家千金重工皮草大衣 / 保暖不臃肿冬日穿搭' },
      ];

  const xhsRaw = (daily.xiaohongshu && daily.xiaohongshu.fashion_topics) || [];
  const xhsOfficialTopics = xhsRaw.length
    ? xhsRaw.slice(0, 5).map((t) => {
        const jn = Number(t.join_num || 0);
        const jStr = jn >= 10000 ? `${(jn / 10000).toFixed(1)}万参与` : `${jn}参与`;
        const samples = t.sample_notes || [];
        return {
          tag: `#${t.topic_name || ''}`,
          views: `${t.view_yi || 0}亿浏览 · ${jStr}`,
          fit: samples.length ? `高赞样本：${samples.slice(0, 2).join(' / ')}` : `分类：${t.category || '时尚'} · 适配 AI 实景冬装`,
        };
      })
    : [
        { tag: '#好搭的裤子', views: '86.56亿浏览 · 275.7万参与', fit: '奶油竖坑阔腿裤 / 炭黑西装阔腿裤 / 复古直筒牛仔裤' },
        { tag: '#高个子穿搭', views: '78.39亿浏览 · 144.9万参与', fit: '过膝长款皮风衣 WIN-0211 / 双面呢大衣 WIN-0229' },
        { tag: '#法式穿搭', views: '44.58亿浏览 · 293.7万参与', fit: '黑丝绒领结烟灰皮草 WIN-0212 / 暖阳街拍' },
      ];

  const rawViral = (niche.collected_benchmarks && niche.collected_benchmarks.length)
    ? niche.collected_benchmarks
    : ((niche.ranked_all && niche.ranked_all.length) ? niche.ranked_all : (niche.top_image_notes || []));
  const topViralNotes = rawViral
    .filter((n) => !n.is_complaint)
    .slice(0, 8)
    .map((n) => ({
      title: `${n.note_type === 'video' ? '[视频] ' : (n.note_type === 'normal' ? '[图文] ' : '')}${n.title || '高热爆款笔记'}`,
      author: n.author || '',
      likes: n.liked ?? n.likes ?? 0,
      collects: n.collected ?? n.collects ?? 0,
      comments: n.comments || 0,
      ratio: n.collect_like_ratio ?? n.save_like_ratio ?? 0,
      hook: n.hook_archetype || (n.teardown && n.teardown.imitate_keep) || '',
      url: n.note_url || '',
    }));

  const imitationPlans = (daily.action_plans || []).slice(0, 3).map((p) => ({
    priority: p.priority || 1,
    format: p.format || '爆款复刻方案',
    benchAuthor: p.benchmark_author || '',
    benchTitle: p.benchmark_title || '',
    benchStats: p.benchmark_stats || '',
    newTitle: p.recommended_title || '',
    assets: p.asset_code || '',
    keep: p.imitate_keep || (p.three_fixes && p.three_fixes[1]) || '',
    modify: p.modify_upgrade || (p.three_fixes && p.three_fixes[2]) || '',
  }));

  return {
    generatedAt: daily.generated_at || niche.generated_at || '2026-12-11 09:55',
    douyinTrends,
    xhsOfficialTopics,
    topViralNotes,
    imitationPlans,
  };
}

function getDesktopDeliverables() {
  const scanRoot = existsSync(XHS_MASTER_DIR) ? XHS_MASTER_DIR : DESKTOP_DIR;
  if (!existsSync(scanRoot)) return [];
  const dirs = readdirSync(scanRoot)
    .filter((d) => d.startsWith('小红书') && existsSync(join(scanRoot, d)) && statSync(join(scanRoot, d)).isDirectory())
    .sort((a, b) => {
      const na = parseInt((a.match(/第(\d+)篇/) || [])[1] || '0', 10);
      const nb = parseInt((b.match(/第(\d+)篇/) || [])[1] || '0', 10);
      return nb - na;
    })
    .slice(0, 28);

  return dirs.map((dirName) => {
    const fullDir = join(scanRoot, dirName);
    const files = readdirSync(fullDir);
    const slides = files
      .filter((f) => /^P\d+.*\.(png|jpg|jpeg|webp)$/i.test(f))
      .sort()
      .map((f) => ({ name: f, path: join(fullDir, f) }));

    const rawSubdir = join(fullDir, '高清无字真人实拍原图');
    const rawPortraits = existsSync(rawSubdir)
      ? readdirSync(rawSubdir)
          .filter((f) => /\.(png|jpg|jpeg|webp)$/i.test(f))
          .map((f) => ({ name: f, path: join(rawSubdir, f) }))
      : [];

    const title = safeReadText(join(fullDir, 'title.txt'), '').trim();
    const content = safeReadText(join(fullDir, 'content.txt'), '').trim();
    const copyTxt = safeReadText(join(fullDir, '小红书直接复制文案.txt'), '').trim();

    return {
      dirName,
      fullDir,
      title: title || dirName,
      content: content || copyTxt,
      slidesCount: slides.length,
      slides,
      rawPortraits,
    };
  });
}

const app = new SidecarApp();

app.page('/', () => readFileSync(join(__dirname, 'index.html'), 'utf-8'));

app.api('/api/state', () => {
  const cat = ensureCatalogLoaded();
  return {
    ok: true,
    serverTime: new Date().toLocaleString('zh-CN', { hour12: false }),
    engine: {
      name: 'gpt-image-2.6 (img.yeelo.fun/api/mcp)',
      status: 'connected',
      balance: '172.6',
      costPerImage: '0.8 积分/张',
      resolution: '1024×1536 原图 → 1792×2400 (2K) 合成',
    },
    counts: cat.counts,
    defaultSelection: {
      face: cat.portraits.find((p) => p.id === 'xhsface0003') || cat.portraits[0],
      pose: cat.poses.find((p) => p.id === 'xhs_viral_P001_front') || cat.poses[0],
      costume: cat.costumes.find((c) => c.id === 'WIN-0211') || cat.costumes[0],
    },
    analytics: parseAnalyticsTable(),
    templates: getTemplatesCatalog(),
    radar: getRadarSummary(),
    deliverables: getDesktopDeliverables(),
  };
}, 'GET');

app.api('/api/catalog', (data) => {
  return queryCatalog({
    type: String(data.type || 'costume'),
    category: String(data.category || 'all'),
    angle: String(data.angle || 'all'),
    q: String(data.q || ''),
    page: data.page || 1,
    pageSize: data.pageSize || 48,
  });
}, 'GET');

app.api('/api/item', (data) => {
  const cat = ensureCatalogLoaded();
  const type = String(data.type || '');
  const id = String(data.id || '').replace(/\.webp$/i, '');
  if (type === 'portrait') return { ok: true, item: cat.portraits.find((x) => x.id === id) || null };
  if (type === 'pose') return { ok: true, item: cat.poses.find((x) => x.id === id) || null };
  if (type === 'costume') return { ok: true, item: cat.costumes.find((x) => x.id === id) || null };
  return { ok: false };
}, 'GET');

app.api('/api/img', (data) => {
  const notFound = () => new Response('not found', { status: 404 });
  const target = typeof data.path === 'string' ? data.path : '';
  if (!target) return notFound();
  let resolved;
  try {
    resolved = resolve(target);
  } catch {
    return notFound();
  }
  const lower = resolved.toLowerCase();
  if (!ALLOWED_ROOTS.some((root) => lower.startsWith(root))) {
    return notFound();
  }
  if (!existsSync(resolved)) return notFound();
  const ext = extname(resolved).toLowerCase();
  const mime = MIME_MAP[ext];
  if (!mime) return notFound();
  try {
    const bytes = readFileSync(resolved);
    return new Response(bytes, {
      contentType: mime,
      headers: { 'Cache-Control': 'private, max-age=3600' },
    });
  } catch {
    return notFound();
  }
}, 'GET');

const jobs = new Map();

app.api('/api/job_status', (data) => {
  const jobId = String(data.jobId || '');
  const job = jobs.get(jobId);
  if (!job) return { ok: false, error: 'job_not_found' };
  return { ok: true, ...job };
}, 'GET');

app.api('/api/start_gpt26', (data) => {
  const cat = ensureCatalogLoaded();
  const faceId = String(data.face || 'xhsface0003').replace(/\.webp$/i, '');
  const poseId = String(data.pose || 'xhs_viral_P001_front').replace(/\.webp$/i, '');
  const costumeId = String(data.costume || 'WIN-0211').replace(/\.webp$/i, '');
  const customPrompt = String(data.prompt || '').trim();

  const faceObj = cat.portraits.find((x) => x.id === faceId) || cat.portraits[0];
  const poseObj = cat.poses.find((x) => x.id === poseId) || cat.poses[0];
  const costObj = cat.costumes.find((x) => x.id === costumeId) || cat.costumes[0];

  const jobId = `gpt26_${Date.now()}`;
  const outDir = join(XHS_MASTER_DIR, '苏织意工作台_AI直出图库');
  mkdirSync(outDir, { recursive: true });
  const outFile = join(outDir, `Workbench_gpt-image-2.6_${costObj.id}_${Date.now()}.png`);

  jobs.set(jobId, {
    jobId,
    kind: 'gpt26',
    status: 'running',
    message: `正在提交三图同垫 (${faceObj.id} + ${poseObj.id} + ${costObj.id}) 至 img.yeelo.fun (gpt-image-2.6)...`,
    startedAt: Date.now(),
  });

  const apiKey = getYeeloApiKey();
  if (!apiKey) {
    return { ok: false, error: '尚未配置生图 API Key，请先在 ~/.gemini/config/suzhiyi-workbench.local.json 或工作台右上角配置密钥' };
  }

  const pyScript = `
import base64, io, json, os, re, sys, time, urllib.request, uuid
from pathlib import Path
from PIL import Image

BASE = "https://img.yeelo.fun"
KEY = os.environ.get("YEELO_API_KEY", "")
HEADERS = {
    "Authorization": f"Bearer {KEY}",
    "User-Agent": "Mozilla/5.0",
    "Content-Type": "application/json",
    "Accept": "application/json, text/event-stream",
}

def to_data_url(p):
    im = Image.open(p).convert("RGB")
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

def mcp_call(tool_name, arguments):
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool_name, "arguments": arguments}}
    req = urllib.request.Request(f"{BASE}/api/mcp", data=json.dumps(body).encode("utf-8"), headers=HEADERS, method="POST")
    with urllib.request.urlopen(req, timeout=45) as r:
        raw = json.loads(r.read().decode("utf-8", "replace"))
    content = raw.get("result", {}).get("content", [])
    if content and content[0].get("type") == "text":
        return json.loads(content[0]["text"])
    return raw

face_p = Path(${JSON.stringify(faceObj.path)})
pose_p = Path(${JSON.stringify(poseObj.path)})
cost_p = Path(${JSON.stringify(costObj.path)})
out_p = Path(${JSON.stringify(outFile)})

prompt = ${JSON.stringify(customPrompt)}
sub = mcp_call("generate_image", {
    "request_id": f"wb-gpt26-{uuid.uuid4().hex[:10]}",
    "model": "gpt-image-2.6",
    "prompt": prompt,
    "image_data_urls": [to_data_url(face_p), to_data_url(pose_p), to_data_url(cost_p)],
    "parameters": {"size": "1024x1536", "quality": "auto", "n": 1, "output_format": "png"}
})
task_id = sub.get("task_id")
balance = (sub.get("credit") or {}).get("balance")
if not task_id:
    print(json.dumps({"ok": False, "error": str(sub)}))
    sys.exit(1)

for _ in range(60):
    time.sleep(3.5)
    st = mcp_call("get_task", {"kind": "image", "task_id": str(task_id)})
    status = st.get("status")
    if status == "done":
        urls = re.findall(r'https://[^\\s"\\'<>]+', json.dumps(st))
        if urls:
            req = urllib.request.Request(urls[0], headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=30) as ir:
                out_p.write_bytes(ir.read())
            im = Image.open(out_p).convert("RGB")
            im.save(out_p, quality=95)
            print(json.dumps({"ok": True, "path": str(out_p), "balance": balance}))
            sys.exit(0)
    elif status in ("failed", "error", "cancelled", "canceled"):
        print(json.dumps({"ok": False, "error": str(st)}))
        sys.exit(1)
print(json.dumps({"ok": False, "error": "timeout"}))
sys.exit(1)
`;

  const child = spawn(PYTHON_EXE, ['-c', pyScript], {
    windowsHide: true,
    env: { ...process.env, YEELO_API_KEY: apiKey },
  });
  let stdout = '';
  let stderr = '';
  child.stdout.on('data', (chunk) => { stdout += chunk.toString(); });
  child.stderr.on('data', (chunk) => { stderr += chunk.toString(); });
  child.on('close', (code) => {
    try {
      const lines = stdout.trim().split('\n').filter(Boolean);
      const lastJson = JSON.parse(lines[lines.length - 1] || '{}');
      if (code === 0 && lastJson.ok) {
        jobs.set(jobId, {
          jobId,
          kind: 'gpt26',
          status: 'done',
          imagePath: lastJson.path,
          balance: lastJson.balance,
          message: `✅ gpt-image-2.6 三图锁版出图成功！已保存至 ${lastJson.path}`,
        });
      } else {
        jobs.set(jobId, {
          jobId,
          kind: 'gpt26',
          status: 'error',
          message: `❌ 生图失败: ${lastJson.error || stderr || '未知错误'}`,
        });
      }
    } catch (e) {
      jobs.set(jobId, {
        jobId,
        kind: 'gpt26',
        status: 'error',
        message: `❌ 解析结果失败: ${stderr || stdout || e.message}`,
      });
    }
  });

  return { ok: true, jobId };
}, 'GET');

app.api('/api/run_script', (data) => {
  const kind = String(data.kind || '');
  const scriptMap = {
    sync_xhs: join(SCRATCH_DIR, 'scrape_xhs_latest.py'),
    run_radar: join(WORKSPACE_DIR, 'daily_trend_radar.py'),
  };
  const scriptPath = scriptMap[kind];
  if (!scriptPath || !existsSync(scriptPath)) {
    return { ok: false, error: 'script_not_found' };
  }
  const jobId = `${kind}_${Date.now()}`;
  jobs.set(jobId, {
    jobId,
    kind,
    status: 'running',
    message: kind === 'sync_xhs' ? '正在通过 Chrome CDP 同步小红书创作者中心 25+ 篇后台数据...' : '正在按「最多点赞」实抓小红书纯 C 端同行高赞爆款并生成模仿改编方案...',
  });

  const spawnArgs = kind === 'run_radar' ? [scriptPath, '--force-refresh'] : [scriptPath];
  const child = spawn(PYTHON_EXE, spawnArgs, { windowsHide: true });
  let out = '';
  child.stdout.on('data', (d) => { out += d.toString(); });
  child.stderr.on('data', (d) => { out += d.toString(); });
  child.on('close', (code) => {
    jobs.set(jobId, {
      jobId,
      kind,
      status: code === 0 ? 'done' : 'error',
      message: code === 0 ? '✅ 同步完成！数据看板已更新。' : `⚠️ 执行结束 (code=${code}): ${out.slice(-240)}`,
    });
  });

  return { ok: true, jobId };
}, 'GET');

app.run();
