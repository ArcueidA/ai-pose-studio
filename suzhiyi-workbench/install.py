#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
苏织意｜AI服装创作工作台 (suzhiyi-workbench) — 跨电脑一键安装 / 更新脚本
支持 Windows / macOS / Linux：
1. 自动检测当前电脑的 Python 解释器路径与 ai-pose-studio 资产库路径
2. 自动检查并补装 Pillow 图像处理依赖
3. 将插件安装/更新至 ~/.gemini/config/plugins/suzhiyi-workbench
4. 将生图密钥与本机路径安全保存在 ~/.gemini/config/suzhiyi-workbench.local.json (不进 Git)
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

if sys.platform == "win32":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")

SRC_DIR = Path(__file__).resolve().parent
REPO_ROOT = SRC_DIR.parent
HOME_DIR = Path.home()
TARGET_PLUGIN_DIR = HOME_DIR / ".gemini" / "config" / "plugins" / "suzhiyi-workbench"
LOCAL_CONFIG_FILE = HOME_DIR / ".gemini" / "config" / "suzhiyi-workbench.local.json"

SKIP_NAMES = {
    "__pycache__",
    ".git",
    ".DS_Store",
    "Thumbs.db",
    "node_modules",
    "install.py",
    "一键安装工作台.bat",
}


def ensure_pillow():
    try:
        import PIL  # noqa: F401
        print("  [✓] Pillow 图像引擎已就绪")
    except ImportError:
        print("  [*] 正在为当前 Python 安装 Pillow 图像处理依赖...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "Pillow"])
        print("  [✓] Pillow 安装完成")


def copy_plugin_tree(src: Path, dst: Path):
    dst.mkdir(parents=True, exist_ok=True)
    for item in src.iterdir():
        if item.name in SKIP_NAMES or item.suffix == ".pyc" or item.name.endswith(".local.json"):
            continue
        target = dst / item.name
        if item.is_dir():
            shutil.copytree(
                item,
                target,
                dirs_exist_ok=True,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.local.json", ".DS_Store", "Thumbs.db"),
            )
        else:
            shutil.copy2(item, target)


def load_local_cfg() -> dict:
    try:
        if LOCAL_CONFIG_FILE.exists():
            return json.loads(LOCAL_CONFIG_FILE.read_text(encoding="utf-8")) or {}
    except Exception:
        pass
    return {}


def main():
    parser = argparse.ArgumentParser(description="安装或更新「苏织意｜AI服装创作工作台」到本机 Antigravity 插件目录")
    parser.add_argument("--api-key", default="", help="可选：直接传入 img.yeelo.fun 生图 API Key (cth_...)")
    parser.add_argument("--non-interactive", action="store_true", help="跳过交互式密钥输入提示")
    args = parser.parse_args()

    print("=" * 64)
    print("  苏织意｜AI服装创作工作台 v3.6 — 跨电脑一键安装 / 同步工具")
    print("=" * 64)

    refs_check = REPO_ROOT / "ai-pose-outfit-studio" / "references" / "costume-zh.json"
    if refs_check.exists():
        print(f"  [✓] 已识别 6,436 款本地资产仓库: {REPO_ROOT}")
    else:
        print(f"  [!] 警告: 未在 {REPO_ROOT} 检测到完整资产索引，请确认已在 ai-pose-studio 仓库内运行")

    ensure_pillow()

    print(f"  [*] 正在同步工作台插件至: {TARGET_PLUGIN_DIR}")
    copy_plugin_tree(SRC_DIR, TARGET_PLUGIN_DIR)

    # 动态写入当前电脑真实的 Python 绝对路径到插件 mcp_config.json
    mcp_cfg = {
        "mcpServers": {
            "workbench": {
                "command": sys.executable,
                "args": ["${PLUGIN_ROOT}/bin/server.py"],
            }
        }
    }
    (TARGET_PLUGIN_DIR / "mcp_config.json").write_text(
        json.dumps(mcp_cfg, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"  [✓] 已绑定本机 Python 解释器: {sys.executable}")

    # 更新本机私有配置文件（不进 Git）
    cfg = load_local_cfg()
    cfg["repoRoot"] = str(REPO_ROOT)
    cfg["pythonExe"] = sys.executable

    cli_key = args.api_key.strip()
    if cli_key.lower().startswith("bearer "):
        cli_key = cli_key[7:].strip()
    if cli_key:
        cfg["yeeloApiKey"] = cli_key

    if not cfg.get("yeeloApiKey") and not args.non_interactive and sys.stdin.isatty():
        print("\n  [?] 检测到本机尚未配置生图 API Key (img.yeelo.fun Bearer cth_...)")
        try:
            entered = input("      请粘贴 API Key（直接回车可跳过，稍后在工作台右上角点击徽章也可配置）: ").strip()
            if entered.lower().startswith("bearer "):
                entered = entered[7:].strip()
            if entered:
                cfg["yeeloApiKey"] = entered
        except EOFError:
            pass

    LOCAL_CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    LOCAL_CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"  [✓] 本机私有配置已保存: {LOCAL_CONFIG_FILE}")

    # 创建桌面作品输出目录结构
    out_dir = HOME_DIR / "Desktop" / "小红书_苏织意AI服装创作总库" / "苏织意工作台_AI直出图库"
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"  [✓] 作品暗房直出目录已就绪: {out_dir}")

    print("\n" + "=" * 64)
    print("  ✅ 安装成功！使用方法：")
    print("  1. 打开或重启 Antigravity，在 Customizations -> Plugins 中确认启用「苏织意｜AI服装创作工作台」")
    print("  2. 对话框输入「打开苏织意工作台」，即可在右侧栏唤起完整看片选款台！")
    if not cfg.get("yeeloApiKey"):
        print("  3. 首次生图前，点击工作台右上角「🔑 点击配置生图 API KEY」粘贴密钥即可。")
    print("=" * 64)


if __name__ == "__main__":
    main()
