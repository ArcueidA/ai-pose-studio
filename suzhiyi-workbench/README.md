# 苏织意｜AI服装创作工作台 (`suzhiyi-workbench` v3.6)

集成于 `ai-pose-studio` 资产仓库的 **Antigravity 原生右侧栏创作工作台插件（MCP App + Sidecar）**，与仓库内 **6,436 款原创资产**（1,519 正脸模特 + 1,499×2 3D动作白模与深度图 + 1,919 四季穿搭/二次元设定）无缝联动。

---

## ✨ 核心能力

1. **01 看片选款台**：三图同垫可视化点菜（`FIG.01 脸模` + `FIG.02 5视角3D动作白模/Depth深度图` + `FIG.03 平铺原衣`），内置 **13 大服装风格流派 × 28 组去AI味真实街景 × 60 组同风动作 × 7 档原相机光影模式** 自动联动。
2. **02 成片暗房**：并发冲印队列、2.5× 黄铜暗房光学微距放大镜检视、历史配方一键回填复现。
3. **03 刊印发布 & 04 发行数据 & 05 潮流雷达 & 06 版式样刊**：内置小红书图文成品包预览/CDP 发布、后台数据总账看板、双端热点雷达与 546 套排版手稿库。
4. **跨电脑零硬编码 & 密钥隔离**：所有路径自动识别当前电脑用户目录与仓库位置；生图 API Key 仅存储在本地 `~/.gemini/config/suzhiyi-workbench.local.json`，**绝不写入 Git 仓库**。

---

## 💻 在另一台电脑上拉取并安装（仅需 2 步）

### 情况 A：另一台电脑尚未克隆仓库（首次使用）

```bash
git clone https://github.com/ArcueidA/ai-pose-studio.git
cd ai-pose-studio
python suzhiyi-workbench/install.py
```

> Windows 用户也可以直接在资源管理器双击运行 `suzhiyi-workbench\一键安装工作台.bat`。

### 情况 B：另一台电脑已有该仓库（后续同步更新）

```bash
cd ai-pose-studio
git pull
python suzhiyi-workbench/install.py
```

---

## 🔑 生图 API Key 配置说明

支持以下任意一种方式（密钥仅保存在本机 `~/.gemini/config/suzhiyi-workbench.local.json`）：

1. **界面内一键配置（最省心）**：打开工作台后，点击右上角 **「🔑 点击配置生图 API KEY」**（或绿色的 `GPT-IMAGE-2.6` 徽章），粘贴密钥即可立即生效。
2. **安装时输入**：运行 `python suzhiyi-workbench/install.py` 时按提示粘贴，或直接执行：
   ```bash
   python suzhiyi-workbench/install.py --api-key cth_你的密钥
   ```
3. **环境变量**：设置系统环境变量 `YEELO_API_KEY`。
