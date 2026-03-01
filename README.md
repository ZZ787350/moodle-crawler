# Moodle课程文件爬虫 - 使用指南

## 📋 目录
1. [快速开始](#快速开始)
2. [功能说明](#功能说明)
3. [常用命令](#常用命令)
4. [目录结构](#目录结构)
5. [故障排除](#故障排除)
6. [版本对比](#版本对比)

---

## 快速开始

### 首次使用

1. **安装依赖**
   ```bash
   source venv/bin/activate
   pip install requests beautifulsoup4 lxml playwright
   playwright install chromium
   ```

2. **获取Cookie**
   ```bash
   # 在Windows Edge浏览器中：
   # 1. 访问 https://moodle.federation.edu.au 并登录
   # 2. 按F12打开开发者工具
   # 3. 切换到 Application > Cookies > https://moodle.federation.edu.au
   # 4. 复制 MoodleSession 的值
   # 5. 运行以下命令：
   python get_cookie_interactive.py
   ```

3. **运行V5爬虫（推荐）**
   ```bash
   source venv/bin/activate
   python moodle_crawler_v5.py --course-id 100106 --cookie ./crawled_files/.meta/moodle_cookies.json
   ```

---

## 功能说明

### V5 浏览器版特性（推荐）

| 特性 | 说明 |
|------|------|
| 🌐 **浏览器自动化** | 使用Playwright展开所有折叠内容 |
| 🔍 **完整扫描** | 不遗漏任何隐藏在折叠菜单中的文件 |
| 🛡️ **MIME类型校验** | 下载前检查Content-Type |
| 📂 **元数据分离** | 日志、报告存储在`.meta`目录 |
| 🔄 **断点续传** | 支持中断后继续下载 |
| ⚡ **高效下载** | 扫描用浏览器，下载用requests |

---

## 常用命令

### V5版本（浏览器版）
```bash
# 基本运行
python moodle_crawler_v5.py --course-id 100106 --cookie ./crawled_files/.meta/moodle_cookies.json

# 自定义输出目录
python moodle_crawler_v5.py --course-id 100106 --cookie ./crawled_files/.meta/moodle_cookies.json --output ./my_files

# 显示浏览器窗口（调试用）
python moodle_crawler_v5.py --course-id 100106 --cookie ./crawled_files/.meta/moodle_cookies.json --no-headless
```

### V4版本（轻量版）
```bash
# 不需要浏览器，速度更快但可能遗漏折叠内容
python moodle_crawler_v4.py --course-id 100106 --cookie ./crawled_files/.meta/moodle_cookies.json
```

### 其他命令
```bash
# 清理目录结构
python cleanup_directory.py

# 设置Cookie文件权限（推荐）
chmod 600 ./crawled_files/.meta/moodle_cookies.json

# 统计文件数量
find ./crawled_files/ -type f \( -name "*.pdf" -o -name "*.ppt" -o -name "*.pptx" -o -name "*.doc" -o -name "*.docx" \) | wc -l
```

---

## 目录结构

```
crawled_files/
├── .meta/                    # 元数据目录（隐藏）
│   ├── moodle_cookies.json   # Cookie认证文件
│   ├── report.txt            # 爬取报告
│   ├── filtered_files.log    # 过滤文件日志
│   ├── crawler.log           # 运行日志
│   └── download_record.json  # 下载记录（断点续传）
├── pdf/                      # PDF文档存储目录
├── ppt/                      # PPT课件存储目录
└── docx/                     # Word文档存储目录
```

---

## 故障排除

### Playwright相关问题

**浏览器未安装**
```bash
playwright install chromium
```

**显示浏览器窗口调试**
```bash
python moodle_crawler_v5.py --no-headless ...
```

### 登录失败
- 确保Cookie文件存在且有效
- 重新获取Cookie：`python get_cookie_interactive.py`

### 下载失败
- 检查网络连接
- 增加 `--delay` 参数值
- 查看日志文件：`./crawled_files/.meta/crawler.log`

---

## 版本对比

| 特性 | V4 轻量版 | V5 浏览器版 |
|------|-----------|------------|
| 折叠内容处理 | ❌ | ✅ |
| 动态加载内容 | ❌ | ✅ |
| 扫描速度 | 快 | 较慢 |
| 资源占用 | 低 | 较高 |
| 依赖 | requests | playwright |
| 推荐场景 | 内容已展开 | 内容有折叠 |

**建议**：优先使用V5版本确保完整性，V4版本可作为快速预览使用。

---

## 文件说明

| 文件 | 说明 |
|------|------|
| `moodle_crawler_v5.py` | V5浏览器版（推荐） |
| `moodle_crawler_v4.py` | V4轻量版 |
| `cleanup_directory.py` | 目录清理脚本 |
| `get_cookie_interactive.py` | Cookie获取工具 |

---

## 课程信息

**课程ID**: 100106
**课程名称**: ITECH 1001 NHS1 2025: Communications and Technology HUST-Federation IT Institute
**目标网站**: https://moodle.federation.edu.au/course/view.php?id=100106
