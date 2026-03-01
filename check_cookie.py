#!/usr/bin/env python3
"""检查Cookie是否有效"""

import json
import requests
import sys

COOKIE_FILE = '/home/zzfggfg/projects/moodle-crawler/crawled_files/.meta/moodle_cookies.json'
TARGET_URL = 'https://moodle.federation.edu.au/course/view.php?id=100106'

print("检查Cookie有效性...")

# 读取Cookie
with open(COOKIE_FILE, 'r') as f:
    cookies = json.load(f)

# 创建session
session = requests.Session()

# 设置Cookie
for cookie in cookies:
    session.cookies.set(
        cookie['name'],
        cookie['value'],
        domain=cookie.get('domain', '.federation.edu.au')
    )

# 访问页面
response = session.get(TARGET_URL, timeout=30)

# 检查结果
if 'login' in response.url.lower() or response.status_code == 401:
    print("❌ Cookie已失效或无效")
    print(f"当前URL: {response.url}")
    print(f"状态码: {response.status_code}")
    sys.exit(1)
else:
    print("✅ Cookie有效")
    print(f"当前URL: {response.url}")

    # 检查页面中是否有文件链接
    if 'pluginfile.php' in response.text:
        print(f"✅ 页面包含文件链接")

        # 计算pluginfile链接数量
        import re
        count = len(re.findall(r'pluginfile\.php', response.text))
        print(f"找到 {count} 个pluginfile链接")
    else:
        print("⚠️  页面不包含pluginfile链接（可能需要展开）")
