#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
目录结构清理脚本
==================
功能：清理crawled_files目录，将元数据文件移动到.meta子目录
"""

import os
import shutil
from pathlib import Path

# 元数据文件列表（需要移动到.meta目录）
META_FILES = [
    '.download_record.json',
    '.download_record_optimized.json',
    'cleanup_report.txt',
    'course_list.txt',
    'course_page_debug.html',
    'crawled_report.txt',
    'crawled_report_optimized.txt',
    'download_report.json',
    'filtered_files.log',
    'found_files.json',
    'moodle_cookies.json',
    'moodle_crawler.log',
    'moodle_crawler_optimized.log',
    'week_files.json',
]

# 目标文件目录（保留）
TARGET_DIRS = ['pdf', 'ppt', 'docx']

def cleanup_directory(base_dir: str = './crawled_files') -> dict:
    """
    清理目录结构

    返回：清理结果统计
    """
    base_path = Path(base_dir)
    if not base_path.exists():
        print(f"错误：目录不存在 - {base_dir}")
        return {'success': False, 'error': '目录不存在'}

    # 创建.meta目录
    meta_dir = base_path / '.meta'
    meta_dir.mkdir(exist_ok=True)

    stats = {
        'moved': 0,
        'already_in_meta': 0,
        'kept': 0,
        'errors': []
    }

    print(f"开始清理目录: {base_path.absolute()}")
    print("-" * 50)

    # 处理主目录下的文件
    for item in base_path.iterdir():
        if item.is_file():
            filename = item.name

            # 检查是否是元数据文件
            if filename in META_FILES:
                dest = meta_dir / filename

                if item.parent == meta_dir:
                    stats['already_in_meta'] += 1
                else:
                    try:
                        # 如果目标已存在，先删除
                        if dest.exists():
                            dest.unlink()
                        shutil.move(str(item), str(dest))
                        print(f"  [移动] {filename} -> .meta/")
                        stats['moved'] += 1
                    except Exception as e:
                        stats['errors'].append(f"{filename}: {e}")
                        print(f"  [错误] {filename}: {e}")

            # 检查是否是目标文件（误放在主目录的）
            elif any(filename.lower().endswith(ext) for ext in ['.pdf', '.ppt', '.pptx', '.doc', '.docx']):
                # 移动到正确的目录
                ext = filename.lower().split('.')[-1]
                if ext == 'pdf':
                    target_dir = base_path / 'pdf'
                elif ext in ['ppt', 'pptx']:
                    target_dir = base_path / 'ppt'
                else:  # doc, docx
                    target_dir = base_path / 'docx'

                target_dir.mkdir(exist_ok=True)
                dest = target_dir / filename

                try:
                    if dest.exists():
                        dest.unlink()
                    shutil.move(str(item), str(dest))
                    print(f"  [归档] {filename} -> {ext}/")
                    stats['kept'] += 1
                except Exception as e:
                    stats['errors'].append(f"{filename}: {e}")
                    print(f"  [错误] {filename}: {e}")

    # 处理非目标目录（如mp4, other等）
    for item in base_path.iterdir():
        if item.is_dir() and item.name not in TARGET_DIRS and item.name != '.meta':
            dir_size = sum(f.stat().st_size for f in item.rglob('*') if f.is_file())
            print(f"  [跳过] 目录 {item.name}/ ({dir_size} bytes)")

    print("-" * 50)
    print(f"清理完成！")
    print(f"  移动到.meta: {stats['moved']} 个文件")
    print(f"  已在.meta: {stats['already_in_meta']} 个文件")
    print(f"  归档文件: {stats['kept']} 个文件")
    if stats['errors']:
        print(f"  错误: {len(stats['errors'])} 个")

    # 显示最终目录结构
    print("\n最终目录结构:")
    print("crawled_files/")
    print("├── .meta/          # 元数据文件")
    print("├── pdf/           # PDF文档")
    print("├── ppt/           # PPT课件")
    print("└── docx/          # Word文档")

    return stats

if __name__ == '__main__':
    cleanup_directory()
