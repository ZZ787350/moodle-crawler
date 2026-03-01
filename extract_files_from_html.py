#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
从保存的HTML中提取文件链接
"""

import re
import html
import os
import json
import sys
from urllib.parse import urljoin, unquote

BASE_URL = 'https://moodle.federation.edu.au'

def extract_files_from_html(html_file: str):
    """从HTML文件中提取文件链接"""

    with open(html_file, 'r', encoding='utf-8') as f:
        html_content = f.read()

    # 查找所有pluginfile链接
    pattern = re.compile(r'href="((?:https?:[^"]*|/[^"]*)pluginfile\.php[^"]*)"[^>]*>([^<]*)</a>', re.IGNORECASE)

    files = []
    seen_urls = set()

    for match in pattern.finditer(html_content):
        href = match.group(1)
        title = html.unescape(match.group(2).strip())

        # 处理相对路径
        if href.startswith('/'):
            href = urljoin(BASE_URL, href)

        # 去重
        if href in seen_urls:
            continue
        seen_urls.add(href)

        # 提取文件名
        filename = unquote(href.split('/')[-1].split('?')[0])

        # 检查扩展名
        ext = filename.split('.')[-1].lower() if '.' in filename else ''

        if ext in ['pdf', 'ppt', 'pptx', 'doc', 'docx']:
            files.append({
                'url': href,
                'title': title,
                'filename': filename,
                'extension': '.' + ext if ext else ''
            })

    return files

if __name__ == '__main__':
    import sys
    import json

    html_file = '/home/zzfggfg/crawled_files/.meta/moodle_expanded.html'
    output_file = '/home/zzfggfg/crawled_files/.meta/extracted_files.json'

    if not os.path.exists(html_file):
        print(f"错误：找不到文件 {html_file}")
        print("请先按照步骤1在浏览器中保存展开后的HTML")
        sys.exit(1)

    files = extract_files_from_html(html_file)

    print(f"找到 {len(files)} 个目标文件：")
    for f in files:
        print(f"  - {f['filename']}")

    # 保存到JSON
    with open(output_file, 'w', encoding='utf-8') as f:
        json.dump(files, f, indent=2, ensure_ascii=False)

    print(f"\n文件列表已保存到: {output_file}")
