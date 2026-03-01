#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Moodle Cookie交互式获取工具
============================
功能：帮助用户从浏览器获取Moodle登录Cookie
"""

import os
import json

print("=" * 60)
print("Moodle Cookie 获取工具")
print("=" * 60)
print()
print("由于该Moodle系统使用联邦认证，需要手动获取Cookie。")
print()
print("请按以下步骤操作：")
print()
print("步骤1：打开浏览器（Firefox/Chrome等）")
print("步骤2：访问 https://moodle.federation.edu.au")
print("步骤3：点击 'Log in to Moodle' 使用您的学校账号登录")
print("步骤4：登录成功后，按F12打开开发者工具")
print("步骤5：按以下方式获取Cookie：")
print()
print("   方法A - Firefox:")
print("     1. 切换到 '存储' 或 'Storage' 标签")
print("     2. 展开 'Cookies' -> 'https://moodle.federation.edu.au'")
print("     3. 找到 'MoodleSession'，复制其 '值'")
print()
print("   方法B - Chrome:")
print("     1. 切换到 'Application' 标签")
print("     2. 展开 'Cookies' -> 'https://moodle.federation.edu.au'")
print("     3. 找到 'MoodleSession'，复制其 'Value'")
print()
print("   方法C - 通用:")
print("     1. 切换到 'Network' 标签")
print("     2. 刷新页面")
print("     3. 点击任意请求")
print("     4. 在 'Request Headers' 中找到 'Cookie'")
print("     5. 复制整个Cookie字符串")
print()
print("-" * 60)

# 让用户选择输入方式
print()
print("请选择Cookie输入方式：")
print("  1 - 粘贴 MoodleSession 的值")
print("  2 - 粘贴完整的Cookie字符串")
print()

choice = input("请输入选择 (1 或 2): ").strip()

cookies = []

if choice == '1':
    # 方式1：单独输入各个Cookie
    print()
    moodle_session = input("请输入 MoodleSession 的值: ").strip()
    if not moodle_session:
        print("错误：MoodleSession不能为空")
        exit(1)

    cookies.append({
        "name": "MoodleSession",
        "value": moodle_session,
        "domain": ".federation.edu.au"
    })

    moodle_session_test = input("请输入 MoodleSessionTest 的值 (如果没有，直接回车): ").strip()
    if moodle_session_test:
        cookies.append({
            "name": "MoodleSessionTest",
            "value": moodle_session_test,
            "domain": ".federation.edu.au"
        })

    # 是否添加更多Cookie
    print()
    while True:
        add_more = input("是否添加其他Cookie？(y/n): ").strip().lower()
        if add_more != 'y':
            break
        name = input("  Cookie名称: ").strip()
        value = input("  Cookie值: ").strip()
        if name and value:
            cookies.append({
                "name": name,
                "value": value,
                "domain": ".federation.edu.au"
            })

elif choice == '2':
    # 方式2：解析完整的Cookie字符串
    print()
    print("请粘贴完整的Cookie字符串:")
    print("(类似: MoodleSession=xxxxx; MoodleSessionTest=yyyyy; ...)")
    print()
    cookie_string = input("Cookie: ").strip()

    # 解析Cookie字符串
    for item in cookie_string.split(';'):
        item = item.strip()
        if '=' in item:
            name, value = item.split('=', 1)
            cookies.append({
                "name": name.strip(),
                "value": value.strip(),
                "domain": ".federation.edu.au"
            })

else:
    print("无效选择")
    exit(1)

# 保存Cookie
print()
print("=" * 60)
print("Cookie信息汇总:")
for c in cookies:
    val_preview = c['value'][:40] + "..." if len(c['value']) > 40 else c['value']
    print(f"  {c['name']}: {val_preview}")
print("=" * 60)
print()

# 创建输出目录
output_dir = "./crawled_files"
os.makedirs(output_dir, exist_ok=True)

# 保存JSON格式
json_file = os.path.join(output_dir, "moodle_cookies.json")
with open(json_file, 'w', encoding='utf-8') as f:
    json.dump(cookies, f, indent=2, ensure_ascii=False)
print(f"✓ Cookie已保存到: {json_file}")

# 保存TXT格式
txt_file = os.path.join(output_dir, "cookies.txt")
cookie_string = "; ".join([f"{c['name']}={c['value']}" for c in cookies])
with open(txt_file, 'w', encoding='utf-8') as f:
    f.write(cookie_string)
print(f"✓ Cookie文本已保存到: {txt_file}")

print()
print("=" * 60)
print("现在可以运行爬虫脚本了！")
print("=" * 60)
print()
print("运行命令：")
print(f"  python moodle_crawler.py --cookie {json_file}")
print()
print("或者：")
print(f"  python moodle_crawler.py --cookie-txt {txt_file}")
print()
