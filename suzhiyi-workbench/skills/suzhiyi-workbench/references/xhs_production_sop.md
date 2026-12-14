# 苏织意｜AI服装 (`6046445251`) 小红书图文 & 短视频全链路实战手册

本手册沉淀了历次实战验证的爆款公式、Google Flow 锁脸控表情参数及 Chrome CDP / FFmpeg 关键避坑规范。

---

## §1. 后台数据同步与双端热点雷达选题 SOP

当用户要求「同步后台数据」「扫描热点雷达」「准备今天的内容」时：

1. **抓取小红书创作者中心最新数据（Chrome CDP `127.0.0.1:9222`）**：
   - 复用已登录标签页抓取：
     - `/new/home`（粉丝数、获赞与收藏总数、近 7 日观看数 / 封面点击率 / 平均观看时长 / 视频完播率）
     - `/new/note-manager`（最新发布的笔记 ID、审核状态、实时阅读/点赞/收藏及 `仅自己可见` 过滤）
     - `/statistics/data-analysis`（翻页抓取第 1..N 页全量公开笔记的曝光、观看、封面点击率、点赞、评论、收藏、涨粉、分享、平均停留时长）
2. **抓取同行高赞/高播爆款作品并做对标拆解（核心选题原则：找已爆同行 → 1:1 模仿骨架 / 微创新修改）**：
   - 运行 `python "C:\Users\kewei\WorkBuddy\2026-11-03-09-22-42\daily_trend_radar.py" --force-refresh`（联动 `niche_viral_radar.py` v2.0，通过原生 JS `mouseenter` 展开小红书筛选菜单激活 **`最多点赞`** 排序，剔除 B 端卖课/商拍/带货黑帖，深入下载 Top 6～7 篇同行高赞视频与高藏图文的无水印封面 `img_01.png`、正文与前 15 条真实读者评论至 `reports\viral_benchmarks\YYYY-MM-DD\`）。
   - **必须用 `read_file` 查看抓取到的 Top 同行爆款无水印封面/内页图**，做像素级视觉与结构拆解（封面构图、标题句式、切镜节奏、评论区高频求问点），再结合女主 `苏苏 (xhsface0007)` 与未撞款 `WIN-xxxx` 平铺冬装输出 3 套明确的 **「对标哪篇高赞同行原帖 → 模仿保留什么 + 微创新修改升级什么」** 方案供用户拍板（严禁套用脱离真实爆款样本的静态死模板）。
   - 将生成的 `daily_trend_radar_latest.{md,json}` 同步备份为 `reports\daily_trend_radar_YYYY-MM-DD.{md,json}` 及 `reports\xhs_backend_analysis_YYYY-MM-DD.md`。
3. **双写同步工作台 4 份数据快照**（确保侧边栏工作台与 GitHub 仓库一致）：
   - `C:\Users\kewei\.gemini\config\plugins\suzhiyi-workbench\data\analytics_snapshot.json`
   - `C:\Users\kewei\.gemini\config\plugins\suzhiyi-workbench\data\radar_snapshot.json`
   - `C:\Users\kewei\WorkBuddy\2026-11-03-09-22-42\github_assets_repo\suzhiyi-workbench\data\analytics_snapshot.json`
   - `C:\Users\kewei\WorkBuddy\2026-11-03-09-22-42\github_assets_repo\suzhiyi-workbench\data\radar_snapshot.json`
4. **输出后台增量诊断 + 3 个可拍板选题方案**：
   - 结合当日时令高热词（如季节/节日穿搭热榜）与账号验证过的高点/高藏公式，给出 3 个定位清晰的方案（标题、绑定脸模与未撞款 `WIN-xxxx` / `XHS-xxxx` 平铺衣编号、8 页或 19s 视频结构），等待用户回复数字（如 `1`）后再开始生图。

---

## §2. 静图生产二阶优先级（ChatGPT 免费网页端主力 → `yeelo` API 兜底）

1. **主力通道：ChatGPT 免费网页端三图分责出图（零 API 消耗）**：
   - 使用本地辅助脚本 `C:\Users\kewei\.gemini\config\plugins\suzhiyi-workbench\bin\chatgpt_free_helper.py` 一键准备三张 PNG 参考图（`图1 脸模 + 图2 3D白模 + 图3 平铺原衣`，自动写入当前会话 `<ArtifactDir>\browser_sandbox\uploads\`）并生成与工作台 UI 完全一致的去 AI 味原相机提示词：
     `python "C:\Users\kewei\.gemini\config\plugins\suzhiyi-workbench\bin\chatgpt_free_helper.py" prepare --face <faceId> --pose <poseId|auto> --costume <costumeId> --scene <sceneId|auto> --lighting <lightingId|auto> --uploads-dir "<ArtifactDir>\browser_sandbox\uploads"`
   - 在已登录 `https://chatgpt.com/` 的内置 `browser` 子代理（`Model="flash"`）中新建聊天（`新聊天`），按 `1 -> 2 -> 3` 顺序上传三张参考图（保持同一域名不跨站，防止 `uploads/` 被清空），点选 `+` → `创建图像`，粘贴提示词等待 25～60 秒出图后，在灯箱点 `下载` 保存原生 `1024×1536` PNG。
   - **入库与颗粒后处理**：调用 `chatgpt_free_helper.py ingest --src "<downloads_file>" --recipe "<recipe_json>"` 自动执行工作台同款 `apply_optical_realism()` 光学颗粒处理，并写入 `苏织意工作台_AI直出图库\Workbench_chatgpt-free_<costumeId>_<ts>_<rand>.png` 及同名 `.json` 配方元数据（工作台侧边栏「AI直出作品库」自动识别）。
   - **合规边界**：遇到登录失效或真实可见的人机验证页时立即暂停并提醒用户手动完成，严禁绕过验证或使用任何逆向协议/抓包接口。
2. **兜底降级：`yeelo` `gpt-image-2.6` 静图 API**：
   - 当 ChatGPT 免费网页端出现明确生图配额用尽/冷却倒计时提示（或用户明确指示直接走 API 批量提速）时，立即无缝切换至工作台 `server.start_gpt26_job(...)` 调用 `yeelo` `gpt-image-2.6` 静图 API 完成剩余张数。
   - 仅限静图兜底，视频严禁调用 `yeelo` API。

---

## §2B. 已验证的高点击 × 高停留收藏图文结构（8 页 `1792×2400` 2K）

后台数据实证（`工作台①` `12.80%` CTR / `67s` 停留、`置顶1` `557+` 观看 / `31` 藏、`Note 34` `711s` 停留、`Note 36` 首日 `305` 曝光 `4.60%` CTR）：

- **P1 封面（决定点击率）**：
  - **单张全画幅生活感真实街拍大图**（`iPhone 26mm f/4.5` 深景深真实木框咖啡馆/烘焙书店/法式酒馆门头，严禁影楼大光圈五彩假光斑）+ **两侧互不重叠的精修白边换装贴纸**（注意贴纸宽度控制在 `108–116px` 并留足纵向间距，绝不可互相压叠或遮挡主人物脸部）+ **右下角微距真伪对比圆窗**（`✗ 影楼塑料假图 vs ✓ 哑光针织/皮毛绒感`）。
- **P2 核心对比页（决定前 10 秒留存）**：
  - **同脸同衣控制变量对比**（同一张脸模 + 同一件平铺原衣，左列跑默认影楼塑料反例，右列只改 3 处光影/景深/三图分责词），三行标题必须**单行不折孤字**。
- **P3～P6 四套同脸冬装实测页**：
  - 同一脸模连换 4 套未撞款冬装（搭配 `2.5×` 面料微距放大圆窗 + 直接可抄的场景/光影短指令）。
- **P7 三图分责 / 多视角锁脸原理页（严禁嵌入工作台软件 UI 截图！）**：
  - 用纯净无品牌、无计费标识的「底脸图 + 姿态骨架/参考图 + 原衣平铺图 → 4 套成片零串脸」极简分镜对照图呈现原理。**绝对禁止**截取或嵌入含 `SU ZHIYI` 软件顶栏、`CR` 余额、`0.8 CR` 按钮、`省积分` 或 `点进主页追更` 的工作台 SaaS 界面（否则会触发平台商业引流 OCR 被静默切为 `仅自己可见`）。
- **P8 一页收藏词典 + 数字投票钩子**：
  - 4 组全平台通用去 AI 味提示词卡 + 底部 4 套缩略图回顾与 `1~4` 评论区痛点投票卡片（填满版芯不留大块空洞）。

---

## §3. Google Flow 视频生成与 `18–20s` 3:4 短视频合成避坑规范

### 3.1 铁律：严禁用用户 `yeelo` Key 跑视频，统一走 Google Flow
- 固定云端项目地址参考：`https://flow.google.com/project/24da5632-10de-490c-97b6-6df5d76922cb`（在 `browser` 子代理中使用 `Model="flash"` 操作）。
- **上传受限处理**：Google Flow 属于受保护鉴权域名，自动化 `setInputFiles` 会被拦截。若所需首帧原图尚未在云端项目素材抽屉中，先将高清首帧图拷入桌面独立文件夹（如 `Desktop\Flow上传素材_<主题>`），请用户拖入 Flow 素材栏一次，随后全程自动跑片与下载。

### 3.2 100% 锁死东亚人脸与克制表情的两大核心设置（用户纠偏沉淀）
1. **必须切换为 `Khung hình`（首尾帧模式 / Frames），严禁用 `Thành phần`（素材模式 / Ingredients）**：
   - `Thành phần` 仅把参考图当宽松灵感，走动转头极易漂移成欧美混血脸。
   - **最佳锁脸方案（首尾同图双锁）**：在 `Khung hình` 模式下，将 **`Bắt đầu`（首帧）与 `Kết thúc`（尾帧）同时挂载同一张高清街拍原图**（如 `Veo 3.1 - Fast` 竖屏 `9:16`），并在提示词中写明 `no wind blowing hair across face, keep exact same East Asian facial features from start frame to end frame`，可实现第 0 帧到最后一帧 100% 零变脸。
2. **严控微表情，杜绝 AI 夸张露齿假笑**：
   - 动态提示词**必须显式写入**：
     `calm cool editorial expression, closed relaxed lips, no smiling, no open-mouth grin, no exaggerated facial movement, subtle natural blink and gentle breathing sway only`
   - 严禁在视频提示词中写 `warm smile`、`laughing`、`happy expression`。

### 3.3 Google Flow `browser` 子代理防超时规范
- **严禁调用** `page.setViewportSize(...)`、`page.ariaSnapshot()`、`document.body.innerText` 或 `page.waitForEvent('download')`（在 Flow 重度 WebGL/Canvas 页面会触发超时）。
- **正确下载姿势**：定位目标视频卡片点开 `Tải xuống`，直接对 `720p`（`Kích thước gốc`）菜单项执行 `.click({ force: true })`，然后 `await page.waitForTimeout(8000)` 即可，MP4 会自动落盘到 `<ArtifactDir>\browser_sandbox\downloads\`。

### 3.4 2.0 原生穿搭博主纯享风短视频剪辑四原则（`1080×1920` `9:16 @ 30fps`，默认首选形态）
1. **原生 `1080×1920`（`9:16`）满屏无画框直出**：拒绝外围教学框与黑底橙边胶囊条，采用全屏无边街拍 + 极简无底框柔影白字；首帧杂志风封面文字须落在中央 `3:4` 安全区（`y = 240..1680`）且避开人物面部，兼顾双列流与全屏沉浸流。
2. **禁用机械 TTS 口播配音**：严禁用微软 TTS 机械女声（避免营销号既视感），统一采用 `110–114 BPM` 高级感 Chill-House / R&B 律动纯音乐（或发布时挂载小红书热歌榜 BGM）。
3. **每景「全景动态 → 卡鼓点切中近景特写」快节奏切镜**：既保持原速自然步态，又通过 `1.28x–1.48x` 中近景切镜展示面料肌理与清冷眼神（同时天然规避长镜头中段偶发的手部/包带过渡瑕疵）。
4. **`12–14s` 高复播循环时长设计**：砍掉尾部静态 PPT 词卡，尾句引导「提示词见正文 ↓」，把完整可复制提示词沉淀在正文中，利用读者看正文抄词的时间驱动后台自动循环播放 `2–3` 遍（拉升完播率至 `150%–200%+`）。
5. **Windows FFmpeg 防管道死锁**：用 `subprocess.Popen` 喂裸帧编码时，必须加 `"-loglevel", "error"` 并把 `stderr` 重定向到磁盘日志文件句柄（**严禁**设 `stderr=subprocess.PIPE` 而不消费）。

---

## §4. Chrome CDP 2K (`1792×2400`) HTML 渲染与视觉质检避坑规范

1. **防止后台标签页节流导致截图 15s 超时**：
   - 每次渲染 HTML 前必须先执行 `pub._send("Page.bringToFront")`，再设 `Emulation.setDeviceMetricsOverride({"width": 896, "height": 1200, "deviceScaleFactor": 2, "mobile": False})` 与 `Page.captureScreenshot`。
2. **防静默软屏蔽红线（严禁软件 UI 截图入图）**：
   - 本地工作台（`http://127.0.0.1:18788/`）仅作为后台资产浏览、生图与数据同步面板使用，**严禁**将其界面截图嵌入对外发布的小红书图文或视频帧中。
3. **交付前强制拼图总览与逐页 `read_file` 视觉质检**：
   - 每次生成完图片或视频帧后，自动合成预览总览并用 `read_file` 检视，重点排查：
     - 贴纸/标签是否重叠或挡脸，人物发顶与鞋靴是否完整入画无裁切；
     - 标题是否折出单字孤行，是否存在生僻符号豆腐块（`□`）；
     - 画面是否 100% 不含工作台软件 UI、`CR`/积分计费标识、硬引流口号及任何商业/B 端违禁词。

---

## §5. 本地总库归档与一键 CDP 发布核验 SOP

1. **统一归档路径**：
   - `C:\Users\kewei\Desktop\小红书_苏织意AI服装创作总库\小红书第<N>篇_<系列名>_<标题>`
   - 目录内标配：`P1..P8` 2K PNG（或 `.mp4` + `cover.png`）、`_全套8张2K预览总览.jpg`、`高清无字原图\`、`title.txt`（`<= 20` 字）、`content.txt`（正文 + 最后一行 `#话题`，总长 `< 880` 字）、`first_comment.txt`、`小红书直接复制文案.txt`。
2. **一键发布与 AI 合成声明二次校验**：
   - 图文调用：`C:\Users\kewei\.workbuddy\skills\xiaohongshu-skills\scripts\publish_pipeline.py --reuse-existing-tab --preserve-upload-paths --title-file ... --content-file ... --images ...`
   - 发布跳转成功后，自动导航至 `https://creator.xiaohongshu.com/publish/update?id=<note_id>&noteType=normal`（视频为 `noteType=video`），在页面 DOM 中核验已选中 **`笔记含AI合成内容`**（若未勾中则立即调用 `pub._set_original_and_ai_declaration()` 并保存），确认输出 `CUR_DECL_VERIFIED_OK` 后再向用户回报笔记 ID 与首评文案。
