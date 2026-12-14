---
name: suzhiyi-workbench
description: >-
  Operate the Su Zhiyi AI Fashion Creator Workbench (苏织意｜AI服装创作工作台) and execute the end-to-end Xiaohongshu (`苏织意｜AI服装`) daily content pipeline: Creator Center backend analytics sync, dual-platform hot trend radar analysis, 3-reference `gpt-image-2.6` winter outfit generation, `1792x2400` 2K 8-slide carousel rendering, Google Flow (`flow.google.com`) keyframe-locked `18-20s` short video production, pure C-end compliance QA, and one-click Chrome CDP publishing with `笔记含AI合成内容` verification. Activate whenever the user mentions `苏织意`, `工作台`, `小红书`, `同步后台数据`, `热点雷达`, `准备今天的内容`, `短视频`, `Google Flow`, or `现在发`.
---

# 苏织意｜AI服装创作工作台 & 小红书全链路生产 SOP

## 1. 打开工作台侧边栏 (Side Pane Quick Pill)

当用户要求打开或查看 `苏织意工作台` / `创作工作台` 时，在回复中直接输出一键侧边栏胶囊：

```markdown
[苏织意工作台](sidecar://suzhiyi-workbench/workbench/)
```

如需跳转插件管理页：

```markdown
[苏织意｜AI服装创作工作台](customization://suzhiyi-workbench)
```

---

## 2. 四条铁律（每次生产必守）

1. **静图出图二阶优先级铁律（ChatGPT 免费网页端主力 → 满额再走 API）**：
   - 每次生成苏织意三图分责静图（`图1 脸模 + 图2 3D白模 + 图3 平铺原衣`）时，**必须优先通过内置 `browser` 子代理（`Model="flash"`）操作用户已登录的 `https://chatgpt.com/` 免费账号**（零 API 额度消耗），使用 `bin/chatgpt_free_helper.py` 备齐三图与工作台原相机提示词，下载 `1024×1536` 原图并自动入库至 `苏织意工作台_AI直出图库`。
   - **仅当 ChatGPT 免费网页端触发配额上限 / 冷却等待**（或用户明确要求跳过等待直接走 API）时，才自动降级调用工作台 `yeelo`（`img.yeelo.fun`）`gpt-image-2.6` 静图 API 补齐剩余图片；遇登录失效或可见人机验证时立即暂停提醒用户手动完成，绝不绕过。
2. **视频生成零 API Key 消耗铁律**：
   - **严禁**调用用户的 `yeelo`（`img.yeelo.fun`）API Key 跑任何视频接口（`generate_video`）。
   - 所有 AI 动态视频片段**必须**通过浏览器在 **Google Flow（`https://flow.google.com/`）** 中生成（`yeelo` 的 `gpt-image-2.6` 仅作为静图满额后的备选降级通道）。
3. **纯 C 端穿搭/AI干货分享合规与防静默「仅自己可见」铁律**：
   - 封面、内页 HTML、视频字幕、标题、正文（`< 880` 字）、首评**全链路 0 商业导流、0 计费积分与 B 端词**：严禁出现 `商拍 / 电商 / 详情页 / 省模特费 / 省棚拍费 / 店铺 / 上新 / 买手 / 接单 / 扣蹲 / 私信 / 限流 / 打标 / 带货 / CR / 省积分 / 不废积分` 以及图内硬引流语（`点进主页追更 / 关注追更`）。
   - **严禁将苏织意工作台软件 UI 截图（含 `SU ZHIYI` 顶栏、`CR` 点数余额、`PRINT (0.8 CR)` 计费按钮等 SaaS 界面）嵌入发布图文或视频**——平台 OCR 会将其静默判为未报备付费工具引流并切为 `仅自己可见`（0 曝光）；涉及三图分责或首尾帧原理时，统一采用纯净无品牌无计费的分镜参考链示意图。
4. **发布后强制二次核验 AI 声明 + 公开可见状态**：
   - 每次通过 CDP 发布图文或短视频后，必须打开 `https://creator.xiaohongshu.com/publish/update?id=<note_id>` 二次校验已勾选 **`笔记含AI合成内容`**（`CUR_DECL_VERIFIED_OK`），并在 `/new/note-manager` 确认笔记未出现 `仅自己可见` 标记。

---

## 3. 标准作业流程索引（详细踩坑与脚本规范必读）

执行具体生产环节前，请先用 `read_file` 阅读详细实战手册 [references/xhs_production_sop.md](references/xhs_production_sop.md)：

1. **后台数据同步 + 双端热点雷达选题**：见 `xhs_production_sop.md` **§1**（同步小红书创作者中心全量分页数据、运行 `daily_trend_radar.py`、双写 4 个 `analytics_snapshot.json` / `radar_snapshot.json` 快照并输出 3 个差异化选题方案供用户拍板）。
2. **静图主力出图（ChatGPT 免费网页端 → `yeelo` API 兜底）+ 高点击 8 页 2K 图文生产**：见 `xhs_production_sop.md` **§2、§2B & §4**（先用 `chatgpt_free_helper.py` 备三图走 `chatgpt.com` 免费网页端出图并自动入库，满额后无缝切换 `yeelo` API；全画幅自然街拍 + 白边换装贴纸封面、同脸同衣控制变量对比页、Chrome CDP `deviceScaleFactor: 2` 渲染 `1792×2400`、`Page.bringToFront` 防后台截图超时、拼图总览逐页视觉质检）。
3. **Google Flow 首尾帧双锁 + 克制微表情短视频生产（18–20s）**：见 `xhs_production_sop.md` **§3**（必选 `Khung hình` 首尾帧模式锁死东亚骨相、禁用 `Thành phần` 素材模式防变脸、闭唇清冷微表情提示词防夸张假笑、Flow 下载防超时写法、`9:16 -> 3:4` 顶部零裁切 `center_y=0.0` 与 `1.0×` 原速采样、Windows FFmpeg 防管道死锁）。
4. **总库归档与一键 CDP 发布核验（`现在发`）**：见 `xhs_production_sop.md` **§5**（归档至 `C:\Users\kewei\Desktop\小红书_苏织意AI服装创作总库\小红书第<N>篇_<主题>`，调用 `publish_pipeline.py` 上传并校验 `笔记含AI合成内容`）。
