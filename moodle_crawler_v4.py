#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Moodle课程文件爬虫脚本（V4 修复版）
====================================
功能：爬取Moodle平台课程页面中的PDF/PPT/DOCX文件

V4 修复内容：
1. 移除硬编码凭证 - 使用环境变量或配置文件
2. 添加上下文管理器 - 自动关闭Session
3. 改进异常处理 - 使用具体异常类型
4. 文件名冲突处理 - 防止文件覆盖
5. MIME类型缓存 - 减少HEAD请求

作者：Claude Code
日期：2026-02-28
声明：仅用于合法学习研究，禁止商用
"""

# 标准库导入
import argparse
import errno
import json
import logging
import os
import re
import shutil
import time
import hashlib
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urljoin, urlparse, unquote

# 第三方库导入
try:
    import requests
    from bs4 import BeautifulSoup
    from requests.exceptions import (
        ConnectionError as RequestsConnectionError,
        HTTPError,
        RequestException,
        Timeout,
    )
except ImportError:
    print("错误：缺少必要依赖库")
    print("请运行：pip install requests beautifulsoup4 lxml")
    import sys
    sys.exit(1)

# ==================== 常量定义 ====================

# 文件名最大长度
MAX_FILENAME_LENGTH = 200

# 默认配置
DEFAULT_CONFIG = {
    'BASE_URL': 'https://moodle.federation.edu.au',
    'LOGIN_URL': 'https://moodle.federation.edu.au/login/index.php',
    'USERNAME': '',  # 通过环境变量 MOODLE_USERNAME 设置
    'PASSWORD': '',  # 通过环境变量 MOODLE_PASSWORD 设置

    'REQUEST_TIMEOUT': 30,
    'MAX_RETRIES': 3,
    'DELAY_BETWEEN_REQUESTS': 2.0,
    'DELAY_ON_ERROR': 5.0,

    'OUTPUT_DIR': './crawled_files',
    'META_DIR': '.meta',

    # 允许的MIME类型
    'ALLOWED_MIME_TYPES': {
        'application/pdf': '.pdf',
        'application/vnd.ms-powerpoint': '.ppt',
        'application/vnd.openxmlformats-officedocument.presentationml.presentation': '.pptx',
        'application/msword': '.doc',
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document': '.docx',
        'application/octet-stream': None,
    },

    # 禁止的MIME类型
    'FORBIDDEN_MIME_PREFIXES': (
        'image/', 'video/', 'audio/',
    ),

    'USER_AGENT': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',

    # 目标文件扩展名
    'TARGET_EXTENSIONS': ('.pdf', '.ppt', '.pptx', '.doc', '.docx'),

    # 优先级关键词
    'PRIORITY_KEYWORDS': (
        'assignment', 'task', 'assessment', 'sample', 'example',
        'rubric', 'guideline', 'criteria', 'marking', 'brief'
    ),
}

# 预编译正则表达式
SECTION_ID_PATTERN = re.compile(r'id=([^&]+)')
SECTION_PATTERN_1 = re.compile(r'/course/section\.php\?id=\d+')
SECTION_PATTERN_2 = re.compile(r'#section-\d+')
FILENAME_PATTERN = re.compile(r'[?&]filename=([^&]+)')
LOGOUT_PATTERN = re.compile(r'logout', re.I)

# ==================== 日志配置 ====================

def setup_logging(output_dir: str, meta_dir: str) -> Tuple[logging.Logger, logging.Logger]:
    """配置日志系统"""
    meta_path = os.path.join(output_dir, meta_dir)
    os.makedirs(meta_path, exist_ok=True)

    # 主日志
    logger = logging.getLogger('MoodleCrawlerV4')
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

    # 过滤日志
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
    """清理文件名，移除非法字符"""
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
    """
    检查MIME类型是否允许

    返回: (是否允许, 原因)
    """
    content_type = content_type.lower().split(';')[0].strip()

    # 检查禁止的MIME类型前缀
    for prefix in forbidden_prefixes:
        if content_type.startswith(prefix):
            return False, f"MIME类型 {content_type} 被禁止"

    return True, f"MIME类型 {content_type} 允许"

def get_safe_filepath(target_dir: str, filename: str) -> str:
    """
    生成安全的文件路径，处理文件名冲突

    返回: 完整的文件路径
    """
    base_name = clean_filename(filename)
    name, ext = os.path.splitext(base_name)
    filepath = os.path.join(target_dir, base_name)

    # 如果文件不存在，直接返回
    if not os.path.exists(filepath):
        return filepath

    # 处理文件名冲突
    counter = 1
    while True:
        new_name = f"{name}_{counter}{ext}"
        new_filepath = os.path.join(target_dir, new_name)
        if not os.path.exists(new_filepath):
            return new_filepath
        counter += 1

        # 防止无限循环
        if counter > 10000:
            raise RuntimeError(f"无法生成唯一文件名: {filename}")

# ==================== 登录处理器 ====================

class MoodleLogin:
    """Moodle登录处理器"""

    def __init__(self, config: Dict[str, Any], session: requests.Session, logger: logging.Logger):
        self.config = config
        self.session = session
        self.logger = logger

    def login_with_cookie(self, cookie_file: str) -> bool:
        """使用Cookie文件登录"""
        self.logger.info(f"尝试使用Cookie文件登录：{cookie_file}")

        if not os.path.exists(cookie_file):
            self.logger.error(f"Cookie文件不存在：{cookie_file}")
            return False

        # 检查文件权限
        try:
            file_stat = os.stat(cookie_file)
            if file_stat.st_mode & 0o077 != 0:
                self.logger.warning("Cookie文件权限过于宽松，建议设置为600")
        except OSError as e:
            self.logger.warning(f"无法检查Cookie文件权限: {e}")

        try:
            with open(cookie_file, 'r', encoding='utf-8') as f:
                cookies = json.load(f)

            for cookie in cookies:
                self.session.cookies.set(
                    cookie['name'],
                    cookie['value'],
                    domain=cookie.get('domain', '.federation.edu.au')
                )

            response = self.session.get(
                self.config['BASE_URL'],
                timeout=self.config['REQUEST_TIMEOUT']
            )

            if self._verify_login(response):
                self.logger.info("✓ Cookie登录成功！")
                return True
            else:
                self.logger.error("✗ Cookie无效或已过期")
                return False

        except (json.JSONDecodeError, IOError) as e:
            self.logger.error(f"加载Cookie文件失败：{e}")
            return False
        except RequestsConnectionError as e:
            self.logger.error(f"网络连接失败：{e}")
            return False
        except Timeout:
            self.logger.error("请求超时")
            return False

    def _verify_login(self, response: requests.Response) -> bool:
        """验证登录状态"""
        final_url = response.url
        if 'dashboard' in final_url or 'my' in final_url or 'course' in final_url:
            return True

        soup = BeautifulSoup(response.text, 'lxml')
        logout_link = soup.find('a', href=LOGOUT_PATTERN)
        if logout_link:
            return True

        return False

# ==================== 页面遍历器 ====================

class MoodlePageScanner:
    """Moodle页面扫描器"""

    def __init__(
        self,
        config: Dict[str, Any],
        session: requests.Session,
        logger: logging.Logger,
        filter_logger: logging.Logger
    ):
        self.config = config
        self.session = session
        self.logger = logger
        self.filter_logger = filter_logger
        self.visited_urls: Set[str] = set()
        self.all_sections: List[Dict[str, Any]] = []
        self.mime_cache: Dict[str, Tuple[bool, str]] = {}

    def scan_course(self, course_url: str) -> Dict[str, Any]:
        """扫描整个课程，返回所有section和文件"""
        self.logger.info(f"开始扫描课程：{course_url}")

        try:
            response = self.session.get(course_url, timeout=self.config['REQUEST_TIMEOUT'])
            response.raise_for_status()
            soup = BeautifulSoup(response.text, 'lxml')
        except (RequestsConnectionError, Timeout, HTTPError) as e:
            self.logger.error(f"获取课程页面失败：{e}")
            return {'sections': [], 'files': [], 'skipped': []}

        # 查找所有section
        sections = self._find_all_sections(soup, course_url)
        self.logger.info(f"找到 {len(sections)} 个课程章节")

        # 遍历每个section
        all_files = []
        skipped_files = []

        for i, section in enumerate(sections, 1):
            self.logger.info(f"[{i}/{len(sections)}] 扫描: {section['name']}")

            try:
                section_files = self._scan_section(section['url'], section['name'])
                all_files.extend(section_files['found'])
                skipped_files.extend(section_files['skipped'])
            except Exception as e:
                self.logger.warning(f"扫描section失败 [{section['name']}]: {e}")

            time.sleep(self.config['DELAY_BETWEEN_REQUESTS'])

        return {
            'sections': sections,
            'files': all_files,
            'skipped': skipped_files,
        }

    def _find_all_sections(self, soup: BeautifulSoup, base_url: str) -> List[Dict[str, Any]]:
        """查找所有课程章节"""
        sections = []
        section_names = set()

        # 查找section链接
        all_links = soup.find_all('a', href=True)

        for link in all_links:
            href = link.get('href', '')
            title = link.get_text(strip=True)

            if SECTION_PATTERN_1.search(href) or SECTION_PATTERN_2.search(href):
                full_url = urljoin(self.config['BASE_URL'], href)
                section_id = self._extract_section_id(href)

                key = f"{section_id}:{title}"
                if key not in section_names and title:
                    section_names.add(key)
                    sections.append({
                        'id': section_id,
                        'name': title,
                        'url': full_url,
                        'type': self._classify_section_type(title)
                    })

        # 解析HTML中的section元素
        section_elements = soup.find_all(['li', 'section'],
                                        class_=lambda x: x and any(k in x.lower() for k in ['section', 'week', 'topic']))

        for elem in section_elements:
            section_id = elem.get('id', '')
            if 'section-' in section_id:
                title_elem = elem.find(['h3', 'h4', 'span'],
                                      class_=lambda x: x and 'title' in x.lower())
                if title_elem:
                    title = title_elem.get_text(strip=True)
                else:
                    title = elem.get_text(strip=True).split('\n')[0][:50]

                numeric_id = section_id.replace('section-', '')
                url = f"{base_url.replace('view.php', 'section.php')}?id={numeric_id}"

                key = f"{numeric_id}:{title}"
                if key not in section_names and title:
                    section_names.add(key)
                    sections.append({
                        'id': numeric_id,
                        'name': title,
                        'url': url,
                        'type': self._classify_section_type(title)
                    })

        return sections

    def _extract_section_id(self, url: str) -> str:
        """从URL中提取section ID（安全版本）"""
        match = SECTION_ID_PATTERN.search(url)
        return match.group(1) if match else 'unknown'

    def _classify_section_type(self, title: str) -> str:
        """分类section类型"""
        title_lower = title.lower()

        if 'week' in title_lower:
            return 'week'
        elif any(kw in title_lower for kw in ['assessment', 'assignment', 'task']):
            return 'assessment'
        elif 'topic' in title_lower:
            return 'topic'
        else:
            return 'other'

    def _scan_section(self, section_url: str, section_name: str) -> Dict[str, Any]:
        """扫描单个section"""
        result: Dict[str, Any] = {'found': [], 'skipped': []}

        try:
            response = self.session.get(section_url, timeout=self.config['REQUEST_TIMEOUT'])
            response.raise_for_status()
            soup = BeautifulSoup(response.text, 'lxml')

            all_links = soup.find_all('a', href=True)

            for link in all_links:
                href = link.get('href', '')
                title = link.get_text(strip=True)

                if self._is_potential_file_link(href):
                    file_info = self._process_file_link(href, title, section_name)
                    if file_info:
                        if file_info['is_target']:
                            result['found'].append(file_info)
                        else:
                            result['skipped'].append(file_info)
                            self._log_filtered_file(file_info)

        except (RequestsConnectionError, Timeout) as e:
            self.logger.warning(f"网络错误扫描section [{section_name}]: {e}")
        except HTTPError as e:
            self.logger.warning(f"HTTP错误扫描section [{section_name}]: {e}")
        except Exception as e:
            self.logger.warning(f"扫描section失败 [{section_name}]: {e}")

        return result

    def _is_potential_file_link(self, url: str) -> bool:
        """判断是否可能是文件链接"""
        file_patterns = (
            'pluginfile.php',
            'forcedownload',
            'mod_resource/content',
            'mod_resource/view.php',
            'webservice/pluginfile.php',
        )

        if any(pattern in url for pattern in file_patterns):
            return True

        parsed = urlparse(url)
        path = parsed.path.lower()
        if path.endswith(self.config['TARGET_EXTENSIONS']):
            return True

        return False

    def _process_file_link(
        self,
        url: str,
        title: str,
        section_name: str
    ) -> Optional[Dict[str, Any]]:
        """处理文件链接，进行MIME类型检查"""
        filename = self._extract_filename(url, title)
        ext = os.path.splitext(filename)[1].lower()

        is_target_ext = ext in self.config['TARGET_EXTENSIONS']

        mime_check_passed = True
        mime_type = None
        skip_reason = None

        # 如果扩展名不是目标类型，检查MIME类型
        if not is_target_ext:
            # 使用缓存
            if url in self.mime_cache:
                mime_check_passed, skip_reason = self.mime_cache[url]
            else:
                try:
                    head_response = self.session.head(url, timeout=10, allow_redirects=True)
                    content_type = head_response.headers.get('Content-Type', '')

                    if content_type:
                        mime_check_passed, skip_reason = check_mime_type(
                            content_type,
                            self.config['FORBIDDEN_MIME_PREFIXES']
                        )
                        mime_type = content_type.split(';')[0].strip()
                        self.mime_cache[url] = (mime_check_passed, skip_reason)

                    if not mime_check_passed:
                        self.filter_logger.info(
                            f"过滤: {filename[:40]}... | "
                            f"Section: {section_name[:30]} | "
                            f"原因: {skip_reason}"
                        )
                        return {
                            'url': url,
                            'title': title,
                            'filename': filename,
                            'section': section_name,
                            'extension': ext,
                            'is_target': False,
                            'mime_type': mime_type,
                            'skip_reason': skip_reason,
                            'priority': 0,
                        }
                except (RequestsConnectionError, Timeout):
                    self.logger.debug(f"HEAD请求超时: {url}")
                except RequestException:
                    self.logger.debug(f"HEAD请求失败: {url}")

        # 修正判断逻辑
        is_target = is_target_ext or (mime_check_passed and mime_type is not None)
        priority_score = self._calculate_priority(filename, title)

        return {
            'url': url,
            'title': title,
            'filename': filename,
            'section': section_name,
            'extension': ext,
            'is_target': is_target,
            'mime_type': mime_type,
            'priority': priority_score,
        }

    def _extract_filename(self, url: str, title: str) -> str:
        """从URL或标题提取文件名"""
        parsed = urlparse(url)
        path_parts = parsed.path.split('/')

        for part in reversed(path_parts):
            lower_part = part.lower()
            if lower_part.endswith(self.config['TARGET_EXTENSIONS'] + ('.xlsx', '.mp4', '.zip', '.png', '.jpg')):
                return unquote(part)

        # 尝试从forcedownload参数
        if 'forcedownload=1' in url:
            match = FILENAME_PATTERN.search(url)
            if match:
                return unquote(match.group(1))

        if title:
            for ext in self.config['TARGET_EXTENSIONS']:
                if ext in url.lower():
                    return clean_filename(title) + ext
            return clean_filename(title)

        return 'unknown_file'

    def _calculate_priority(self, filename: str, title: str) -> int:
        """计算文件优先级分数"""
        combined = (filename + ' ' + title).lower()
        return sum(1 for kw in self.config['PRIORITY_KEYWORDS'] if kw in combined)

    def _log_filtered_file(self, file_info: Dict[str, Any]) -> None:
        """记录被过滤的文件"""
        reason = file_info.get('skip_reason', f"类型 {file_info['extension']} 不在目标列表中")
        self.filter_logger.info(
            f"过滤: {file_info['filename'][:40]}... | "
            f"Section: {file_info['section'][:30]} | "
            f"原因: {reason}"
        )

# ==================== 文件下载器 ====================

class FileDownloader:
    """文件下载器"""

    def __init__(
        self,
        config: Dict[str, Any],
        session: requests.Session,
        logger: logging.Logger
    ):
        self.config = config
        self.session = session
        self.logger = logger
        self.downloaded_files: Set[str] = set()
        self.failed_files: List[Dict[str, Any]] = []
        self._load_existing_files()

    def _load_existing_files(self) -> None:
        """加载已下载的文件记录"""
        meta_dir = os.path.join(self.config['OUTPUT_DIR'], self.config['META_DIR'])
        record_file = os.path.join(meta_dir, 'download_record.json')

        if os.path.exists(record_file):
            try:
                with open(record_file, 'r', encoding='utf-8') as f:
                    self.downloaded_files = set(json.load(f))
                self.logger.info("已加载下载记录，支持断点续传")
            except (json.JSONDecodeError, IOError) as e:
                self.logger.warning(f"加载下载记录失败：{e}")

    def _save_download_record(self) -> None:
        """保存下载记录"""
        meta_dir = os.path.join(self.config['OUTPUT_DIR'], self.config['META_DIR'])
        os.makedirs(meta_dir, exist_ok=True)
        record_file = os.path.join(meta_dir, 'download_record.json')

        try:
            with open(record_file, 'w', encoding='utf-8') as f:
                json.dump(list(self.downloaded_files), f, indent=2, ensure_ascii=False)
        except IOError as e:
            self.logger.warning(f"保存下载记录失败：{e}")

    def download_files(self, files: List[Dict[str, Any]]) -> Dict[str, int]:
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
        """创建分类目录"""
        base = self.config['OUTPUT_DIR']
        os.makedirs(f"{base}/pdf", exist_ok=True)
        os.makedirs(f"{base}/ppt", exist_ok=True)
        os.makedirs(f"{base}/docx", exist_ok=True)

    def _download_single(self, file_info: Dict[str, Any]) -> bool:
        """下载单个文件"""
        url = file_info['url']
        filename = file_info['filename']
        ext = file_info['extension']

        # 确定目标目录
        if ext == '.pdf':
            target_dir = os.path.join(self.config['OUTPUT_DIR'], 'pdf')
        elif ext in ('.ppt', '.pptx'):
            target_dir = os.path.join(self.config['OUTPUT_DIR'], 'ppt')
        elif ext in ('.doc', '.docx'):
            target_dir = os.path.join(self.config['OUTPUT_DIR'], 'docx')
        else:
            return False

        # 获取安全的文件路径（处理冲突）
        try:
            filepath = get_safe_filepath(target_dir, filename)
        except RuntimeError as e:
            self.logger.error(str(e))
            return False

        if os.path.exists(filepath):
            return True

        # 临时文件路径
        temp_filepath = filepath + '.tmp'

        for attempt in range(self.config['MAX_RETRIES']):
            try:
                with self.session.get(url, timeout=60, stream=True) as response:
                    response.raise_for_status()

                    # 检查Content-Type
                    content_type = response.headers.get('Content-Type', '').lower()
                    if content_type:
                        mime_ok, reason = check_mime_type(
                            content_type,
                            self.config['FORBIDDEN_MIME_PREFIXES']
                        )
                        if not mime_ok:
                            self.logger.warning(f"  ✗ 跳过: {reason}")
                            return False

                    # 下载到临时文件
                    with open(temp_filepath, 'wb') as f:
                        for chunk in response.iter_content(chunk_size=8192):
                            if chunk:
                                f.write(chunk)

                    # 下载完成后重命名
                    shutil.move(temp_filepath, filepath)

                    file_size = os.path.getsize(filepath)
                    self.logger.info(f"  ✓ 下载完成 ({format_size(file_size)})")
                    return True

            except (RequestsConnectionError, Timeout) as e:
                if attempt < self.config['MAX_RETRIES'] - 1:
                    time.sleep(self.config['DELAY_ON_ERROR'])
                else:
                    self.logger.error(f"  ✗ 下载失败: {e}")
                    self.failed_files.append({'file': file_info, 'error': str(e)})
                    # 清理临时文件
                    try:
                        if os.path.exists(temp_filepath):
                            os.unlink(temp_filepath)
                    except OSError:
                        pass
                    return False
            except HTTPError as e:
                self.logger.error(f"  ✗ HTTP错误: {e}")
                return False
            except IOError as e:
                self.logger.error(f"  ✗ 文件写入失败: {e}")
                return False
            except Exception as e:
                self.logger.error(f"  ✗ 未知错误: {e}")
                return False

        return False

# ==================== 报告生成器 ====================

class ReportGenerator:
    """报告生成器"""

    def __init__(self, config: Dict[str, Any], logger: logging.Logger):
        self.config = config
        self.logger = logger

    def generate_report(
        self,
        scan_result: Dict[str, Any],
        stats: Dict[str, int],
        start_time: datetime,
        end_time: datetime
    ) -> None:
        """生成爬取报告"""
        meta_dir = os.path.join(self.config['OUTPUT_DIR'], self.config['META_DIR'])
        os.makedirs(meta_dir, exist_ok=True)
        report_path = os.path.join(meta_dir, 'report.txt')

        # 按Section分组
        files_by_section: Dict[str, List[Dict[str, Any]]] = {}
        for f in scan_result['files']:
            section = f['section']
            if section not in files_by_section:
                files_by_section[section] = []
            files_by_section[section].append(f)

        # 按类型统计
        type_count = {'pdf': 0, 'ppt': 0, 'docx': 0}
        for f in scan_result['files']:
            ext = f['extension']
            if ext == '.pdf':
                type_count['pdf'] += 1
            elif ext in ('.ppt', '.pptx'):
                type_count['ppt'] += 1
            elif ext in ('.doc', '.docx'):
                type_count['docx'] += 1

        # 生成报告
        lines = [
            "=" * 60,
            "Moodle课程文件爬取报告（V4 修复版）",
            "=" * 60,
            "",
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
            "按类型分类：",
            f"  - PDF文档: {type_count['pdf']} 个",
            f"  - PPT课件: {type_count['ppt']} 个",
            f"  - DOCX文档: {type_count['docx']} 个",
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
            "按Section分类",
            "-" * 60,
            "",
        ]

        for section, files in sorted(files_by_section.items()):
            lines.append(f"📁 {section}")
            lines.append(f"   文件数: {len(files)} 个")
            for f in sorted(files, key=lambda x: x['filename']):
                lines.append(f"   - {f['filename']}")
            lines.append("")

        lines.extend([
            "-" * 60,
            "文件存储位置",
            "-" * 60,
            "",
            f"根目录：{os.path.abspath(self.config['OUTPUT_DIR'])}",
            f"  - PDF文档：{os.path.join(self.config['OUTPUT_DIR'], 'pdf')}",
            f"  - PPT课件：{os.path.join(self.config['OUTPUT_DIR'], 'ppt')}",
            f"  - DOCX文档：{os.path.join(self.config['OUTPUT_DIR'], 'docx')}",
            f"  - 元数据：{os.path.join(self.config['OUTPUT_DIR'], self.config['META_DIR'])}",
            "",
            "-" * 60,
            "过滤文件记录",
            "-" * 60,
            "",
            f"已过滤 {len(scan_result['skipped'])} 个非目标类型文件",
            f"详情请查看: {os.path.join(self.config['OUTPUT_DIR'], self.config['META_DIR'], 'filtered_files.log')}",
            "",
            "=" * 60,
            "",
            "声明：本报告及所下载文件仅供学习研究使用，禁止商用",
            "",
        ])

        with open(report_path, 'w', encoding='utf-8') as f:
            f.write('\n'.join(lines))

        self.logger.info(f"报告已生成：{report_path}")

        # 输出到控制台
        print("\n" + "\n".join(lines))

# ==================== 主爬虫类 ====================

class MoodleCrawlerV4:
    """Moodle V4 修复版爬虫（支持上下文管理器）"""

    def __init__(self, config: Dict[str, Any]):
        # 从环境变量获取凭证
        config = config.copy()
        config['USERNAME'] = os.getenv('MOODLE_USERNAME', '')
        config['PASSWORD'] = os.getenv('MOODLE_PASSWORD', '')

        self.config = config

        # 设置日志
        self.logger, self.filter_logger = setup_logging(
            config['OUTPUT_DIR'],
            config['META_DIR']
        )

        # 创建session
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': config['USER_AGENT'],
        })

        # 初始化组件
        self.login_handler = MoodleLogin(config, self.session, self.logger)
        self.scanner = MoodlePageScanner(config, self.session, self.logger, self.filter_logger)
        self.downloader = FileDownloader(config, self.session, self.logger)
        self.report_generator = ReportGenerator(config, self.logger)

    def run(self, use_cookie: Optional[str] = None) -> bool:
        """运行爬虫"""
        start_time = datetime.now()
        self.logger.info("=" * 60)
        self.logger.info("Moodle V4 修复版爬虫启动")
        self.logger.info("=" * 60)

        try:
            # 1. 登录
            self.logger.info("步骤 1/4：登录Moodle平台")
            if use_cookie:
                login_success = self.login_handler.login_with_cookie(use_cookie)
            else:
                self.logger.error("请使用Cookie登录方式")
                return False

            if not login_success:
                self.logger.error("登录失败，无法继续")
                return False

            # 2. 扫描课程
            self.logger.info("步骤 2/4：扫描课程页面")
            scan_result = self.scanner.scan_course(self.config['COURSE_URL'])

            # 3. 下载文件
            self.logger.info("步骤 3/4：下载文件")
            stats = self.downloader.download_files(scan_result['files'])

            # 4. 生成报告
            self.logger.info("步骤 4/4：生成报告")
            end_time = datetime.now()
            self.report_generator.generate_report(scan_result, stats, start_time, end_time)

            self.logger.info("=" * 60)
            self.logger.info("爬取完成！")
            self.logger.info("=" * 60)

            return True

        except (RequestsConnectionError, Timeout) as e:
            self.logger.error(f"网络错误：{e}")
            return False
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

def parse_arguments() -> argparse.Namespace:
    """解析命令行参数"""
    parser = argparse.ArgumentParser(
        description='Moodle课程文件爬虫（V4修复版）- 安全+健壮',
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument('--course-id', type=str, default='100106', help='课程ID')
    parser.add_argument('--output', '-o', type=str, default='./crawled_files', help='输出目录')
    parser.add_argument('--cookie', '-c', type=str, help='Cookie文件路径')
    parser.add_argument('--delay', '-d', type=float, default=2.0, help='请求间隔秒数')
    return parser.parse_args()

def main() -> int:
    """主函数"""
    args = parse_arguments()

    config = DEFAULT_CONFIG.copy()
    config['COURSE_URL'] = f"{config['BASE_URL']}/course/view.php?id={args.course_id}"
    config['OUTPUT_DIR'] = args.output
    config['DELAY_BETWEEN_REQUESTS'] = args.delay

    os.makedirs(config['OUTPUT_DIR'], exist_ok=True)

    # 使用上下文管理器确保资源正确释放
    with MoodleCrawlerV4(config) as crawler:
        success = crawler.run(use_cookie=args.cookie)

    return 0 if success else 1

if __name__ == '__main__':
    import sys
    sys.exit(main())
