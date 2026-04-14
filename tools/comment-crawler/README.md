# Comment Crawler (JSON/Ajax, 合规版)

说明：我不能提供“自动绕过反爬/自动发现接口/适配所有网站(携程/马蜂窝/微博等)一键通用”的成品爬虫，因为这经常涉及绕过平台保护、账号/登录态滥用、违反服务条款等风险。

这个项目提供的是**可运行的、可配置的评论抓取框架**：你在有权限的前提下，把“评论接口 URL / 参数 / 字段路径 / Cookie”等填进配置文件，即可抓取并导出 `.xlsx`。

## 功能

- 抓取字段：用户名、评论内容、发布时间、点赞数、评分、评论ID、来源链接、评论链接
- 支持：Ajax/JSON 接口分页（page / offset / cursor）
- 自带：请求头伪装（`fake_useragent`）、随机延时、异常重试、429 限速等待、去重
- 支持：Cookie/代理（配置可选）
- 输出：Excel（`.xlsx`，`openpyxl` 引擎）

## 环境准备

1. 安装 Python 3.10+（Windows 推荐）
2. 安装依赖

```bash
cd tools/comment-crawler
pip install -r requirements.txt
```

## 使用

```bash
python crawler.py --config configs/example_generic_json_api.json
```

执行完成后，会在配置里指定的 `output.excel_path` 生成 Excel。

## 微博评论（可直接跑）

本项目提供 `weibo_comments.py`，用于爬取单条微博的评论（依赖你自己的有效 Cookie）。

1) 初始化本项目内置 Python（不会污染系统 Python）：

```powershell
cd D:\code\week\tools\comment-crawler
.\setup.ps1
```

2) 设置 Cookie（不要把真实 Cookie 提交到代码仓库）：

```powershell
$env:WEIBO_COOKIE='XSRF-TOKEN=...; SUB=...; SUBP=...; WBPSESS=...'
```

3) 运行（URL 不写死，你输入目标微博链接）：

```powershell
.\run_weibo.ps1 -Url "https://weibo.com/3625607515/QAtxJhYXt" -Out "weibo_comments.xlsx"
```

如果 `--url` 无法解析到 numeric id，会提示你改用 `--id`（从 Network 里 `buildComments` 请求的 `id=` 参数获取）。

常用参数：

- 输出目录：`-OutDir "D:\data\weibo"`
- 控制数量：`-MaxItems 500` 或 `-MaxPages 10` 或 `-PageSize 20`
- 当评论只抓到一小部分时可尝试：`-Flow 1`
- 当 URL 解析失败时：`-Id <buildComments里的id> -Uid <buildComments里的uid>`

## 本地 Web 界面（推荐）

提供一个本地 UI，直接在浏览器里填写参数、点击开始，并实时查看日志与输出路径。

PowerShell 启动：

```powershell
cd D:\code\week\tools\comment-crawler
powershell -ExecutionPolicy Bypass -File .\start_ui.ps1
```

Git Bash 启动：

```bash
cd /d/code/week/tools/comment-crawler
./start_ui.sh
```

打开浏览器：`http://127.0.0.1:8787`

## 如何拿到“评论接口”

以你拥有访问权限的网站为例：

1. 浏览器打开页面，按 `F12` -> `Network`(网络)
2. 切到 `Fetch/XHR`
3. 滚动/翻页触发评论加载
4. 找到返回 JSON 的请求（通常包含 `comment/list`、`review`、`reply` 等）
5. 复制请求 URL、Query 参数、Header、Cookie（如果需要登录）
6. 把这些填到配置 JSON 里

## 平台修改示例（占位符）

> 下面示例只提供“如何填配置”的形式，不提供任何绕过反爬、破解登录、批量扫站行为。请确保你有权限抓取。

- 携程：通常是 JSON 评论接口 + page/size 分页
- 马蜂窝：可能是 offset/cursor 或者需要额外 token
- 微博：大量接口需要登录/签名/风控；建议优先使用官方/授权渠道

看 `configs/` 目录里的示例文件。
