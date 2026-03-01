#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
交互式Cookie获取工具 - 使用Windows Edge浏览器
====================================
功能：打开Edge浏览器让用户手动登录，然后自动提取Cookie
"""

import json
import time
import os
import subprocess
import sys

# Edge浏览器路径
EDGE_PATHS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Users\%USERNAME%\AppData\Local\Microsoft\Edge\Application\msedge.exe",
]

MOODLE_URL = "https://moodle.federation.edu.au/course/view.php?id=100106"
COOKIE_FILE = "/home/zzfggfg/projects/moodle-crawler/crawled_files/.meta/moodle_cookies.json"

print("=" * 60)
print("Moodle Cookie 自动获取工具")
print("=" * 60)
print()

# 尝试找到Edge浏览器
edge_exe = None
for path in EDGE_PATHS:
    # 展开环境变量
    expanded_path = os.path.expandvars(path)
    if os.path.exists(expanded_path):
        edge_exe = expanded_path
        break

if not edge_exe:
    # 尝试通过where命令查找
    try:
        result = subprocess.run(
            ['cmd.exe', '/c', 'where msedge'],
            capture_output=True,
            text=True,
            timeout=5
        )
        if result.returncode == 0 and result.stdout.strip():
            edge_exe = result.stdout.strip().split('\n')[0].strip()
    except:
        pass

if not edge_exe:
    print("❌ 找不到Edge浏览器")
    print()
    print("请手动输入Edge浏览器完整路径，例如：")
    print("C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe")
    edge_exe = input("Edge路径: ").strip()
    if not edge_exe:
        print("未输入路径，退出")
        sys.exit(1)

print(f"✓ 找到Edge: {edge_exe}")
print()

# 打开浏览器
print("正在打开Edge浏览器...")
print()
print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
print("📋 请在浏览器中完成以下操作：")
print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
print("1. 等待Moodle登录页面加载")
print("2. 使用你的账号密码登录")
print("3. 登录成功后，看到课程页面")
print("4. **回到这里按回车键**（脚本将自动提取Cookie）")
print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
print()

# 启动Edge浏览器
try:
    subprocess.Popen([edge_exe, MOODLE_URL])
    print("✓ 浏览器已打开，请登录...")
    print()
except Exception as e:
    print(f"❌ 打开浏览器失败: {e}")
    sys.exit(1)

# 等待用户登录
input("登录成功后，按回车键继续... ")
print()

# 提示用户如何获取Cookie
print()
print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
print("📋 现在获取Cookie...")
print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
print()

# 由于无法直接从浏览器获取Cookie，指导用户手动复制
print("请按以下步骤获取Cookie：")
print()
print("1. 在已打开的Edge浏览器中，按 **F12** 打开开发者工具")
print("2. 切换到 **Application** 标签")
print("3. 左侧点击 **Cookies** > https://moodle.federation.edu.au")
print("4. 找到 **MoodleSession**，复制它的值")
print()
print("然后将MoodleSession的值粘贴到下面：")
print()

# 获取用户输入
moodle_session = input("MoodleSession值: ").strip()

if not moodle_session:
    print("❌ 未输入Cookie，退出")
    sys.exit(1)

print()
print("✓ 已获取Cookie")
print()

# 创建Cookie文件
os.makedirs(os.path.dirname(COOKIE_FILE), exist_ok=True)

cookies = [
    {
        "name": "MoodleSession",
        "value": moodle_session,
        "domain": "moodle.federation.edu.au",
        "path": "/",
        "httpOnly": False,
        "secure": True,
        "sameSite": "Lax"
    }
]

# 保存Cookie
with open(COOKIE_FILE, 'w', encoding='utf-8') as f:
    json.dump(cookies, f, indent=2, ensure_ascii=False)

print(f"✓ Cookie已保存到: {COOKIE_FILE}")
print()
print("=" * 60)
print("✅ 完成！现在可以运行爬虫了：")
print()
print("cd /home/zzfggfg/projects/moodle-crawler")
print("./venv/bin/python moodle_crawler_v4.py --course-id 100106 --cookie ./crawled_files/.meta/moodle_cookies.json")
print("=" * 60)
