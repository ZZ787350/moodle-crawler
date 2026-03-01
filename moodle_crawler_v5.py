#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Moodle课程文件爬虫脚本（V5 Selenium版）
====================================
功能：使用Selenium + Edge自动化展开页面并爬取文件

作者：Claude Code
日期：2026-02-28
声明：仅用于合法学习研究，禁止商用
"""

import argparse
import asyncio
import json
import logging
import os
import re
import shutil
import time
import hashlib
from datetime import datetime
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urljoin, urlparse, unquote

try:
    import requests
    from bs4 import BeautifulSoup
    from requests.exceptions import (
        ConnectionError as RequestsConnectionError,
        HTTPError,
        Timeout,
    )
    from selenium import webdriver
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.webdriver.edge.service import Service as EdgeService
    from selenium.common.exceptions import TimeoutException as SeleniumTimeout
except ImportError as e:
    print(f"错误：缺少必要依赖库 - {e}")
    print("请运行：pip install requests beautifulsoup4 lxml selenium")
    import sys
    sys.exit(1)

# ==================== 常量定义 ====================

MAX_FILENAME_LENGTH = 200

DEFAULT_CONFIG = {
    'BASE_URL': 'https://moodle.federation.edu.au',
    'COURSE_URL': 'https://moodle.federation.edu.au/course/view.php?id=100106',

    'REQUEST_TIMEOUT': 30,
    'MAX_RETRIES': 3,
    'DELAY_BETWEEN_REQUESTS': 2.0,
    'DELAY_ON_ERROR': 5.0,

    'OUTPUT_DIR': './crawled_files',
    'META_DIR': '.meta',
    'DEBUG': False,  # 调试模式，保存截图和HTML

    'FORBIDDEN_MIME_PREFIXES': ('image/', 'video/', 'audio/'),

    'USER_AGENT': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',

    'TARGET_EXTENSIONS': ('.pdf', '.ppt', '.pptx', '.doc', '.docx'),

    'PRIORITY_KEYWORDS': (
        'assignment', 'task', 'assessment', 'sample', 'example',
        'rubric', 'guideline', 'criteria', 'marking', 'brief'
    ),
}

# ==================== 日志配置 ====================

def setup_logging(output_dir: str, meta_dir: str) -> Tuple[logging.Logger, logging.Logger]:
    """配置日志系统"""
    meta_path = os.path.join(output_dir, meta_dir)
    os.makedirs(meta_path, exist_ok=True)

    logger = logging.getLogger('MoodleCrawlerV5')
    logger.setLevel(logging.DEBUG)
    logger.handlers.clear()
    logger.propagate = False

    log_file = os.path.join(meta_path, 'crawler.log')
    file_handler = logging.FileHandler(log_file, encoding='utf-8')
    file_handler.setLevel(logging.DEBUG)
    file_format = logging.Formatter(
        '%(asctime)s - %(levelname)s - [%(funcName)s:%(lineno)d] - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    file_handler.setFormatter(file_format)

    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_format = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
    console_handler.setFormatter(console_format)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

    filter_logger = logging.getLogger('FileFilter')
    filter_logger.setLevel(logging.INFO)
    filter_logger.handlers.clear()
    filter_logger.propagate = False
    filter_handler = logging.FileHandler(
        os.path.join(meta_path, 'filtered_files.log'),
        encoding='utf-8'
    )
    filter_handler.setFormatter(logging.Formatter('%(asctime)s - %(message)s'))
    filter_logger.addHandler(filter_handler)

    return logger, filter_logger

# ==================== 工具函数 ====================

def clean_filename(filename: str) -> str:
    """清理文件名"""
    illegal_chars = ['<', '>', ':', '"', '/', '\\', '|', '?', '*']
    for char in illegal_chars:
        filename = filename.replace(char, '_')
    filename = filename.strip('. ')
    if len(filename) > MAX_FILENAME_LENGTH:
        filename = filename[:MAX_FILENAME_LENGTH]
    return filename or 'unnamed_file'

def format_size(size_bytes: int) -> str:
    """格式化文件大小"""
    for unit in ('B', 'KB', 'MB', 'GB'):
        if size_bytes < 1024.0:
            return f"{size_bytes:.2f} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:.2f} TB"

def check_mime_type(content_type: str, forbidden_prefixes: tuple) -> Tuple[bool, str]:
    """检查MIME类型"""
    content_type = content_type.lower().split(';')[0].strip()
    for prefix in forbidden_prefixes:
        if content_type.startswith(prefix):
            return False, f"MIME类型 {content_type} 被禁止"
    return True, f"MIME类型 {content_type} 允许"

def get_safe_filepath(target_dir: str, filename: str) -> str:
    """生成安全文件路径"""
    base_name = clean_filename(filename)
    name, ext = os.path.splitext(base_name)
    filepath = os.path.join(target_dir, base_name)

    if not os.path.exists(filepath):
        return filepath

    counter = 1
    while True:
        new_name = f"{name}_{counter}{ext}"
        new_filepath = os.path.join(target_dir, new_name)
        if not os.path.exists(new_filepath):
            return new_filepath
        counter += 1
        # 每100次记录日志
        if counter % 100 == 0:
            import logging
            logger = logging.getLogger('MoodleCrawlerV5')
            logger.warning(f"文件名冲突已尝试 {counter} 次: {filename}")
        if counter > 10000:
            raise RuntimeError(f"无法生成唯一文件名: {filename}")

# ==================== Selenium页面扫描器 ====================

class SeleniumPageScanner:
    """使用Selenium扫描页面"""

    def __init__(
        self,
        config: Dict[str, Any],
        logger: logging.Logger,
        filter_logger: logging.Logger
    ):
        self.config = config
        self.logger = logger
        self.filter_logger = filter_logger
        self.driver = None
        self.mime_cache: Dict[str, Tuple[bool, str]] = {}

    def scan_course(self, course_url: str, cookie_file: str) -> Dict[str, Any]:
        """扫描课程页面"""
        self.logger.info(f"开始Selenium扫描：{course_url}")

        try:
            # 启动浏览器
            self._start_browser()

            # 加载Cookie并访问页面
            self._load_cookies_and_visit(cookie_file, course_url)

            # 展开所有折叠内容
            self._expand_all_sections()

            # 扫描所有文件链接
            all_files, skipped_files = self._scan_all_files()

            # 提取课程名称
            course_name = self._extract_course_name()

            # 导出cookies用于下载
            cookies = self.driver.get_cookies()
            # 转换为requests可用的格式
            cookies_dict = {}
            for cookie in cookies:
                cookies_dict[cookie['name']] = cookie['value']

            return {
                'course_name': course_name,
                'cookies': cookies_dict,
                'sections': [],
                'files': all_files,
                'skipped': skipped_files,
            }

        finally:
            self._close_browser()

    def _start_browser(self) -> None:
        """启动Edge浏览器"""
        self.logger.info("启动Edge浏览器...")

        # 尝试使用EdgeDriver
        edge_paths = [
            '/mnt/c/Program Files/Microsoft Edge/Application/msedge.exe',
            '/mnt/c/Program Files (x86)/Microsoft Edge/Application/msedge.exe',
            'msedge',  # 如果在PATH中
        ]

        for path in edge_paths:
            try:
                if path == 'msedge':
                    service = None
                else:
                    service = EdgeService(executable_path=path)

                options = webdriver.EdgeOptions()
                options.add_argument('--headless=new')  # 使用新版headless
                options.add_argument('--disable-gpu')
                options.add_argument('--no-sandbox')
                options.add_argument('--disable-dev-shm-usage')

                self.driver = webdriver.Edge(service=service, options=options)
                self.logger.info(f"Edge浏览器启动成功 (路径: {path})")
                return
            except Exception as e:
                self.logger.debug(f"尝试路径 {path} 失败: {e}")
                continue

        # 如果都失败了，尝试不指定路径
        try:
            options = webdriver.EdgeOptions()
            options.add_argument('--headless=new')
            options.add_argument('--disable-gpu')
            options.add_argument('--no-sandbox')

            self.driver = webdriver.Edge(options=options)
            self.logger.info("Edge浏览器启动成功 (默认)")
        except Exception as e:
            raise RuntimeError(f"无法启动Edge浏览器: {e}")

    def _close_browser(self) -> None:
        """关闭浏览器"""
        if self.driver:
            try:
                self.driver.quit()
            except Exception as e:
                self.logger.debug(f"关闭浏览器时出错: {e}")
            self.logger.info("浏览器已关闭")

    def _load_cookies_and_visit(self, cookie_file: str, course_url: str) -> None:
        """加载Cookie并访问页面"""
        self.logger.info(f"加载Cookie：{cookie_file}")

        if not os.path.exists(cookie_file):
            raise FileNotFoundError(f"Cookie文件不存在：{cookie_file}")

        # 先访问课程页面以初始化域名
        self.logger.info("初始化浏览器域名...")
        self.driver.get(self.config['BASE_URL'])

        # 读取并设置Cookie
        with open(cookie_file, 'r', encoding='utf-8') as f:
            cookies = json.load(f)

        # 删除该域名的所有Cookie
        try:
            self.driver.delete_all_cookies()
        except:
            pass

        # 设置新的Cookie
        cookie_count = 0
        for cookie in cookies:
            try:
                # 确保域名格式正确
                domain = cookie.get('domain', '.federation.edu.au')
                if not domain.startswith('.'):
                    domain = '.' + domain

                self.driver.add_cookie({
                    'name': cookie['name'],
                    'value': cookie['value'],
                    'domain': domain,
                    'path': cookie.get('path', '/'),
                })
                cookie_count += 1
            except Exception as e:
                self.logger.warning(f"设置Cookie失败 {cookie['name']}: {e}")

        self.logger.info(f"已设置 {cookie_count} 个Cookie")

        # 刷新页面以应用Cookie
        self.logger.info("刷新页面...")
        self.driver.refresh()
        time.sleep(2)

        # 访问课程页面
        self.logger.info("访问课程页面...")
        self.driver.get(course_url)

        # 等待页面加载
        time.sleep(3)

        # 验证Cookie是否有效（检查是否被重定向到登录页）
        current_url = self.driver.current_url
        if 'login' in current_url.lower():
            raise RuntimeError(
                "Cookie已失效或无效，被重定向到登录页面。"
                "请手动登录浏览器后更新Cookie文件。"
            )

        # 检查页面是否包含课程内容
        page_title = self.driver.title
        if not page_title or 'Error' in page_title or 'login' in page_title.lower():
            raise RuntimeError(
                f"Cookie验证失败，页面标题: {page_title}。"
                "请手动登录浏览器后更新Cookie文件。"
            )

        self.logger.info("页面加载完成 (Cookie验证通过)")

    def _expand_all_sections(self) -> None:
        """展开所有折叠的章节"""
        self.logger.info("展开所有折叠章节...")

        # 方法1：点击"Expand all"按钮
        expand_selectors = [
            '//a[contains(text(), "xpand all") or contains(text(), "展开全部")]',
            '//button[contains(text(), "xpand") or contains(text(), "展开")]',
            '//a[@title[contains(., "xpand all")]]',
        ]

        for selector in expand_selectors:
            try:
                element = WebDriverWait(self.driver, 5).until(
                    EC.presence_of_element_located((By.XPATH, selector))
                )
                element.click()
                self.logger.info(f"点击了展开按钮")
                time.sleep(2)
                break
            except:
                continue

        # 方法2：执行JavaScript展开所有section
        expand_script = """
        // 展开所有折叠的section
        document.querySelectorAll('[aria-expanded="false"]').forEach(el => {
            el.setAttribute('aria-expanded', 'true');
        });

        // 显示所有隐藏的内容div
        document.querySelectorAll('div[id^="coursecontentcollapse"]').forEach(el => {
            el.style.display = 'block';
        });

        // 移除collapsed类
        document.querySelectorAll('.collapsed').forEach(el => {
            el.classList.remove('collapsed');
            el.classList.add('expanded');
        });

        // 点击所有section的展开链接
        var count = 0;
        document.querySelectorAll('a[href*="#section-"]').forEach(el => {
            var href = el.getAttribute('href');
            if (href && href.includes('#section-')) {
                // 模拟点击展开
                var sectionId = href.split('#section-')[1];
                var collapseDiv = document.getElementById('section-' + sectionId);
                if (collapseDiv && collapseDiv.style.display === 'none') {
                    collapseDiv.style.display = 'block';
                    count++;
                }
            }
        });

        return count;
        """

        try:
            expanded_count = self.driver.execute_script(expand_script)
            self.logger.info(f"JavaScript展开完成，展开了 {expanded_count} 个元素")
        except Exception as e:
            self.logger.warning(f"JavaScript展开失败: {e}")

        # 等待内容加载
        time.sleep(3)

        # 仅在调试模式下保存截图和HTML
        if self.config.get('DEBUG', False):
            screenshot_path = os.path.join(
                self.config['OUTPUT_DIR'],
                self.config['META_DIR'],
                'screenshot.png'
            )
            self.driver.save_screenshot(screenshot_path)
            self.logger.info(f"页面截图已保存到: {screenshot_path}")

            expanded_html = self.driver.page_source
            html_path = os.path.join(
                self.config['OUTPUT_DIR'],
                self.config['META_DIR'],
                'selenium_expanded.html'
            )
            with open(html_path, 'w', encoding='utf-8') as f:
                f.write(expanded_html)
            self.logger.info(f"展开后的HTML已保存到: {html_path}")

    def _extract_course_name(self) -> str:
        """从页面标题中提取课程名称"""
        try:
            title = self.driver.title
            # 标题格式: "Course: ITECH 1001 NHS1 2025: Communications and Technology HUST-Federation IT Institute | Moodle"
            if title.startswith('Course: '):
                course_part = title[8:]  # 去掉 "Course: "
                # 去掉最后的 " | Moodle"
                if ' | Moodle' in course_part:
                    course_part = course_part.split(' | Moodle')[0]
                return clean_filename(course_part.strip())
            return 'Unknown_Course'
        except Exception as e:
            self.logger.warning(f"提取课程名称失败: {e}")
            return 'Unknown_Course'

    def _resolve_resource_url(self, view_url: str) -> Optional[str]:
        """解析资源视图URL，获取真实下载链接"""
        try:
            import requests
            session = requests.Session()

            # 使用浏览器的cookies
            cookies = self.driver.get_cookies()
            session_cookies = {}
            for cookie in cookies:
                session_cookies[cookie['name']] = cookie['value']

            # 方法1: 直接跟随重定向（最简单有效）
            response = session.get(view_url, cookies=session_cookies, timeout=15, allow_redirects=True)
            if response.status_code == 200:
                final_url = response.url
                # 如果重定向到了pluginfile.php，返回它
                if 'pluginfile.php' in final_url:
                    return final_url
                # 如果URL包含目标扩展名，也返回
                if any(ext in final_url.lower() for ext in self.config['TARGET_EXTENSIONS']):
                    return final_url

            # 方法2: 解析HTML查找下载链接
            soup = BeautifulSoup(response.text, 'lxml')

            # 查找下载链接
            download_links = soup.find_all('a', href=True)
            for link in download_links:
                href = link.get('href', '')
                # 查找pluginfile.php链接或带有forcedownload的链接
                if 'pluginfile.php' in href or 'forcedownload=1' in href:
                    return href

            # 也查找iframe中的资源
            iframes = soup.find_all('iframe', src=True)
            for iframe in iframes:
                src = iframe.get('src', '')
                if 'pluginfile.php' in src:
                    return src

            return None
        except Exception as e:
            self.logger.debug(f"解析资源URL失败 {view_url}: {e}")
            return None

    def _scan_all_files(self) -> Tuple[List[Dict], List[Dict]]:
        """扫描所有文件链接"""
        all_files = []
        skipped_files = []

        # 获取页面的完整HTML
        page_html = self.driver.page_source
        soup = BeautifulSoup(page_html, 'lxml')

        # 查找所有链接
        all_links = soup.find_all('a', href=True)

        self.logger.info(f"找到 {len(all_links)} 个链接")

        seen_urls = set()
        resource_view_urls = []  # 需要进一步解析的资源视图URL

        for link in all_links:
            href = link.get('href', '')
            if not href:
                continue

            # 处理相对路径
            if href.startswith('/'):
                href = urljoin(self.config['BASE_URL'], href)

            if href in seen_urls:
                continue
            seen_urls.add(href)

            title = link.get_text(strip=True)

            # 检查是否是资源视图页面
            if '/mod/resource/view.php' in href:
                resource_view_urls.append((href, title))
                continue

            if self._is_file_link(href):
                file_info = self._process_file_link(href, title)
                if file_info:
                    if file_info['is_target']:
                        all_files.append(file_info)
                    else:
                        skipped_files.append(file_info)
                        self._log_filtered_file(file_info)

        # 解析资源视图页面获取真实下载链接
        if resource_view_urls:
            self.logger.info(f"发现 {len(resource_view_urls)} 个资源视图页面，正在解析...")

            import requests
            session = requests.Session()

            # 使用浏览器的cookies
            cookies = self.driver.get_cookies()
            session_cookies = {}
            for cookie in cookies:
                session_cookies[cookie['name']] = cookie['value']

            for i, (view_url, title) in enumerate(resource_view_urls):
                if i > 0 and i % 10 == 0:
                    time.sleep(2)  # 每10个请求暂停一下

                download_url = self._resolve_resource_url(view_url)
                if download_url:
                    # 处理相对路径
                    if download_url.startswith('/'):
                        download_url = urljoin(self.config['BASE_URL'], download_url)

                    file_info = self._process_file_link(download_url, title)
                    if file_info:
                        if file_info['is_target']:
                            all_files.append(file_info)
                            self.logger.debug(f"解析成功: {title} -> {download_url[:60]}...")
                        else:
                            skipped_files.append(file_info)
                            self._log_filtered_file(file_info)

        self.logger.info(f"扫描完成: 目标文件 {len(all_files)} 个, 过滤 {len(skipped_files)} 个")
        return all_files, skipped_files

    def _is_file_link(self, url: str) -> bool:
        """判断是否是文件链接"""
        file_patterns = (
            'pluginfile.php',
            'forcedownload',
            '/mod/resource/content',
            '/mod/resource/view.php',
            'webservice/pluginfile.php',
        )

        if any(pattern in url for pattern in file_patterns):
            return True

        parsed = urlparse(url)
        path = parsed.path.lower()
        if path.endswith(self.config['TARGET_EXTENSIONS']):
            return True

        return False

    def _process_file_link(self, url: str, title: str) -> Optional[Dict]:
        """处理文件链接"""
        filename = self._extract_filename(url, title)
        ext = os.path.splitext(filename)[1].lower()

        is_target_ext = ext in self.config['TARGET_EXTENSIONS']

        mime_check_passed = True  # 默认为True，但会在HEAD请求后更新
        mime_type = None
        skip_reason = None
        mime_check_attempted = False  # 跟踪是否实际尝试了MIME检查

        # 只对目标扩展名的文件进行MIME检查
        if not is_target_ext:
            # 非目标扩展名直接过滤
            skip_reason = f"扩展名 {ext} 不在目标列表中"
            self.filter_logger.info(
                f"过滤: {filename[:50]}... | 原因: {skip_reason}"
            )
            return {
                'url': url,
                'title': title,
                'filename': filename,
                'section': 'Selenium Scan',
                'extension': ext,
                'is_target': False,
                'mime_type': mime_type,
                'skip_reason': skip_reason,
                'priority': 0,
            }

        # 对目标扩展名文件进行MIME检查（排除图片/视频）
        try:
            session = requests.Session()
            head_response = session.head(url, timeout=10, allow_redirects=True)
            content_type = head_response.headers.get('Content-Type', '')

            if content_type:
                mime_check_passed, skip_reason = check_mime_type(
                    content_type,
                    self.config['FORBIDDEN_MIME_PREFIXES']
                )
                mime_type = content_type.split(';')[0].strip()
                self.mime_cache[url] = (mime_check_passed, skip_reason)
                mime_check_attempted = True

            if not mime_check_passed:
                self.filter_logger.info(
                    f"过滤: {filename[:50]}... | 原因: {skip_reason}"
                )
                return {
                    'url': url,
                    'title': title,
                    'filename': filename,
                    'section': 'Selenium Scan',
                    'extension': ext,
                    'is_target': False,
                    'mime_type': mime_type,
                    'skip_reason': skip_reason,
                    'priority': 0,
                }
        except Exception as e:
            # HEAD请求失败，记录警告但仍允许文件（会在下载时验证）
            self.logger.warning(f"MIME检查失败 {filename[:30]}...: {e}，将在下载时验证内容")
            mime_check_passed = True  # 允许通过，下载时通过内容验证来检查

        # 只有目标扩展名且MIME检查通过的文件才是目标文件
        is_target = is_target_ext and mime_check_passed
        priority_score = self._calculate_priority(filename, title)

        return {
            'url': url,
            'title': title,
            'filename': filename,
            'section': 'Selenium Scan',
            'extension': ext,
            'is_target': is_target,
            'mime_type': mime_type,
            'priority': priority_score,
        }

    def _extract_filename(self, url: str, title: str) -> str:
        """提取文件名"""
        parsed = urlparse(url)
        path_parts = parsed.path.split('/')

        for part in reversed(path_parts):
            lower_part = part.lower()
            if lower_part.endswith(self.config['TARGET_EXTENSIONS'] + ('.xlsx', '.mp4', '.zip')):
                return unquote(part)

        if 'forcedownload=1' in url:
            match = re.search(r'[?&]filename=([^&]+)', url)
            if match:
                return unquote(match.group(1))

        if title:
            for ext in self.config['TARGET_EXTENSIONS']:
                if ext in url.lower():
                    return clean_filename(title) + ext
            return clean_filename(title)

        return 'unknown_file'

    def _calculate_priority(self, filename: str, title: str) -> int:
        """计算优先级"""
        combined = (filename + ' ' + title).lower()
        return sum(1 for kw in self.config['PRIORITY_KEYWORDS'] if kw in combined)

    def _log_filtered_file(self, file_info: Dict) -> None:
        """记录过滤文件"""
        reason = file_info.get('skip_reason', f"类型 {file_info['extension']} 不在目标列表中")
        self.filter_logger.info(
            f"过滤: {file_info['filename'][:40]}... | "
            f"原因: {reason}"
        )

# ==================== 文件下载器（复用V4） ====================

class FileDownloader:
    """文件下载器"""

    def __init__(self, config: Dict, session, logger, course_name: str = 'Unknown_Course', cookies: Dict = None):
        self.config = config
        self.session = session
        self.logger = logger
        self.course_name = course_name

        # 设置cookies
        if cookies:
            for name, value in cookies.items():
                self.session.cookies.set(name, value)

        self.downloaded_files: Set[str] = set()
        self.failed_files: List[Dict] = []
        self._load_existing_files()

    def _load_existing_files(self) -> None:
        """加载下载记录"""
        meta_dir = os.path.join(self.config['OUTPUT_DIR'], self.config['META_DIR'])
        record_file = os.path.join(meta_dir, 'download_record.json')

        if os.path.exists(record_file):
            try:
                with open(record_file, 'r', encoding='utf-8') as f:
                    self.downloaded_files = set(json.load(f))
                self.logger.info("已加载下载记录，支持断点续传")
            except Exception as e:
                self.logger.warning(f"加载下载记录失败：{e}")

    def _save_download_record(self) -> None:
        """保存下载记录"""
        meta_dir = os.path.join(self.config['OUTPUT_DIR'], self.config['META_DIR'])
        os.makedirs(meta_dir, exist_ok=True)
        record_file = os.path.join(meta_dir, 'download_record.json')

        try:
            with open(record_file, 'w', encoding='utf-8') as f:
                json.dump(list(self.downloaded_files), f, indent=2, ensure_ascii=False)
        except Exception as e:
            self.logger.warning(f"保存下载记录失败：{e}")

    def download_files(self, files: List[Dict]) -> Dict[str, int]:
        """批量下载文件"""
        if not files:
            return {'success': 0, 'failed': 0, 'skipped': 0}

        self._create_directories()
        stats = {'success': 0, 'failed': 0, 'skipped': 0}

        sorted_files = sorted(files, key=lambda x: (-x['priority'], x['filename']))
        self.logger.info(f"开始下载 {len(sorted_files)} 个文件...")

        for i, file_info in enumerate(sorted_files, 1):
            file_hash = hashlib.md5(file_info['url'].encode()).hexdigest()

            if file_hash in self.downloaded_files:
                stats['skipped'] += 1
                continue

            self.logger.info(f"[{i}/{len(files)}] {file_info['filename'][:50]}")

            if self._download_single(file_info):
                stats['success'] += 1
                self.downloaded_files.add(file_hash)
            else:
                stats['failed'] += 1

            time.sleep(self.config['DELAY_BETWEEN_REQUESTS'])

        self._save_download_record()
        return stats

    def _create_directories(self) -> None:
        """创建目录"""
        base = self.config['OUTPUT_DIR']
        course_dir = os.path.join(base, self.course_name)
        os.makedirs(f"{course_dir}/pdf", exist_ok=True)
        os.makedirs(f"{course_dir}/ppt", exist_ok=True)
        os.makedirs(f"{course_dir}/docx", exist_ok=True)

    def _download_single(self, file_info: Dict) -> bool:
        """下载单个文件"""
        url = file_info['url']
        filename = file_info['filename']
        ext = file_info['extension']

        course_dir = os.path.join(self.config['OUTPUT_DIR'], self.course_name)

        if ext == '.pdf':
            target_dir = os.path.join(course_dir, 'pdf')
        elif ext in ('.ppt', '.pptx'):
            target_dir = os.path.join(course_dir, 'ppt')
        elif ext in ('.doc', '.docx'):
            target_dir = os.path.join(course_dir, 'docx')
        else:
            return False

        try:
            filepath = get_safe_filepath(target_dir, filename)
        except RuntimeError:
            return False

        if os.path.exists(filepath):
            return True

        temp_filepath = filepath + '.tmp'

        for attempt in range(self.config['MAX_RETRIES']):
            try:
                with self.session.get(url, timeout=60, stream=True) as response:
                    response.raise_for_status()

                    content_type = response.headers.get('Content-Type', '').lower()
                    if content_type:
                        mime_ok, reason = check_mime_type(
                            content_type,
                            self.config['FORBIDDEN_MIME_PREFIXES']
                        )
                        if not mime_ok:
                            self.logger.warning(f"  ✗ 跳过: {reason}")
                            return False

                    with open(temp_filepath, 'wb') as f:
                        for chunk in response.iter_content(chunk_size=8192):
                            if chunk:
                                f.write(chunk)

                    # 验证下载内容是否正确（检查是否是HTML错误页面）
                    with open(temp_filepath, 'rb') as f:
                        header = f.read(100)
                        if header.startswith(b'<!DOCTYPE html') or header.startswith(b'<html'):
                            self.logger.warning(f"  ✗ 下载内容是HTML页面，可能认证失败")
                            os.unlink(temp_filepath)
                            return False

                    shutil.move(temp_filepath, filepath)

                    file_size = os.path.getsize(filepath)
                    self.logger.info(f"  ✓ 下载完成 ({format_size(file_size)})")
                    return True

            except (RequestsConnectionError, Timeout):
                if attempt < self.config['MAX_RETRIES'] - 1:
                    time.sleep(self.config['DELAY_ON_ERROR'])
                else:
                    self.logger.error(f"  ✗ 下载失败")
                    self.failed_files.append({'file': file_info, 'error': 'Network error'})
                    try:
                        if os.path.exists(temp_filepath):
                            os.unlink(temp_filepath)
                    except OSError:
                        pass
                    return False
            except HTTPError as e:
                # 检查是否是认证错误
                if e.response.status_code in (401, 403):
                    self.logger.error("=" * 60)
                    self.logger.error("❌ 认证失败 - Cookie可能已过期！")
                    self.logger.error("=" * 60)
                    self.logger.error(f"文件: {filename}")
                    self.logger.error("请重新登录浏览器并更新Cookie文件")
                    self.logger.error("")
                    self.logger.error("更新Cookie步骤:")
                    self.logger.error("1. 在浏览器中登录Moodle")
                    self.logger.error("2. 打开开发者工具 (F12)")
                    self.logger.error("3. 进入 Application > Cookies")
                    self.logger.error("4. 找到 MoodleSession 并复制其值")
                    self.logger.error("5. 更新 crawled_files/.meta/moodle_cookies.json")
                    self.logger.error("=" * 60)
                return False

        return False

# ==================== 报告生成器 ====================

class ReportGenerator:
    """报告生成器"""

    def __init__(self, config: Dict, logger):
        self.config = config
        self.logger = logger

    def generate_report(self, scan_result: Dict, stats: Dict, start_time, end_time) -> None:
        """生成报告"""
        meta_dir = os.path.join(self.config['OUTPUT_DIR'], self.config['META_DIR'])
        os.makedirs(meta_dir, exist_ok=True)
        report_path = os.path.join(meta_dir, 'report.txt')

        course_name = scan_result.get('course_name', 'Unknown_Course')

        lines = [
            "=" * 60,
            "Moodle课程文件爬取报告（V5 Selenium版）",
            "=" * 60,
            "",
            f"课程名称：{course_name}",
            f"爬取时间：{start_time.strftime('%Y-%m-%d %H:%M:%S')} ~ {end_time.strftime('%Y-%m-%d %H:%M:%S')}",
            f"耗时：{(end_time - start_time).total_seconds():.2f} 秒",
            f"目标URL：{self.config.get('COURSE_URL', 'N/A')}",
            "",
            "-" * 60,
            "文件统计（仅PDF/PPT/DOCX）",
            "-" * 60,
            "",
            f"发现目标文件：{len(scan_result['files'])} 个",
            f"过滤非目标文件：{len(scan_result['skipped'])} 个",
            "",
            "-" * 60,
            "下载结果",
            "-" * 60,
            "",
            f"下载成功：{stats['success']} 个",
            f"跳过已存在：{stats['skipped']} 个",
            f"下载失败：{stats['failed']} 个",
            "",
            "-" * 60,
            "文件列表",
            "-" * 60,
            "",
        ]

        for f in sorted(scan_result['files'], key=lambda x: x['filename']):
            lines.append(f"- {f['filename']}")

        lines.extend([
            "",
            "-" * 60,
            "文件存储位置",
            "-" * 60,
            "",
            f"根目录：{os.path.abspath(self.config['OUTPUT_DIR'])}",
            f"课程目录：{course_name}/",
            f"  ├── pdf/  (PDF文件)",
            f"  ├── ppt/  (PPT/PPTX文件)",
            f"  └── docx/ (DOC/DOCX文件)",
            "",
            "=" * 60,
            "",
            "声明：本报告及所下载文件仅供学习研究使用，禁止商用",
            "",
        ])

        with open(report_path, 'w', encoding='utf-8') as f:
            f.write('\n'.join(lines))

        self.logger.info(f"报告已生成：{report_path}")
        print("\n" + "\n".join(lines))

# ==================== 主爬虫类 ====================

class MoodleCrawlerV5:
    """Moodle V5 Selenium版爬虫"""

    def __init__(self, config: Dict):
        self.config = config
        self.logger, self.filter_logger = setup_logging(
            config['OUTPUT_DIR'],
            config['META_DIR']
        )
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': config['USER_AGENT'],
        })
        self.report_generator = ReportGenerator(config, self.logger)

    def run(self, use_cookie: Optional[str] = None) -> bool:
        """运行爬虫"""
        start_time = datetime.now()
        self.logger.info("=" * 60)
        self.logger.info("Moodle V5 Selenium版爬虫启动")
        self.logger.info("=" * 60)

        try:
            # 使用Selenium扫描
            self.logger.info("步骤 1/2：使用Selenium扫描页面")
            scanner = SeleniumPageScanner(self.config, self.logger, self.filter_logger)
            scan_result = scanner.scan_course(self.config['COURSE_URL'], use_cookie)

            # 获取课程名称并创建下载器
            course_name = scan_result.get('course_name', 'Unknown_Course')
            self.logger.info(f"课程名称: {course_name}")

            # 下载文件
            self.logger.info("步骤 2/2：下载文件")
            cookies = scan_result.get('cookies', {})
            downloader = FileDownloader(self.config, self.session, self.logger, course_name, cookies)
            stats = downloader.download_files(scan_result['files'])

            # 生成报告
            end_time = datetime.now()
            self.report_generator.generate_report(scan_result, stats, start_time, end_time)

            self.logger.info("=" * 60)
            self.logger.info("爬取完成！")
            self.logger.info("=" * 60)

            return True

        except Exception as e:
            self.logger.error(f"爬取过程中发生错误：{e}", exc_info=True)
            return False

    def close(self) -> None:
        """关闭资源"""
        self.session.close()
        self.logger.info("Session已关闭")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
        return False

# ==================== 命令行入口 ====================

def parse_arguments():
    import argparse
    parser = argparse.ArgumentParser(
        description='Moodle课程文件爬虫（V5 Selenium版）- 自动展开页面'
    )
    parser.add_argument('--course-id', type=str, default='100106')
    parser.add_argument('--cookie', '-c', type=str, required=True)
    parser.add_argument('--output', '-o', type=str, default='./crawled_files')
    parser.add_argument('--delay', '-d', type=float, default=2.0)
    parser.add_argument('--debug', action='store_true', help='调试模式，保存截图和HTML')
    return parser.parse_args()

def validate_course_id(course_id: str) -> bool:
    """验证课程ID格式"""
    if not course_id:
        raise ValueError("课程ID不能为空")
    if not course_id.isdigit():
        raise ValueError(f"课程ID必须是数字: {course_id}")
    course_num = int(course_id)
    if course_num < 1 or course_num > 999999:
        raise ValueError(f"课程ID超出合理范围: {course_id}")
    return True

def main():
    args = parse_arguments()

    # 验证课程ID
    validate_course_id(args.course_id)

    config = DEFAULT_CONFIG.copy()
    config['COURSE_URL'] = f"{config['BASE_URL']}/course/view.php?id={args.course_id}"
    config['OUTPUT_DIR'] = args.output
    config['DELAY_BETWEEN_REQUESTS'] = args.delay
    config['DEBUG'] = args.debug

    os.makedirs(config['OUTPUT_DIR'], exist_ok=True)

    crawler = MoodleCrawlerV5(config)
    success = crawler.run(use_cookie=args.cookie)

    return 0 if success else 1

if __name__ == '__main__':
    import sys
    sys.exit(main())
