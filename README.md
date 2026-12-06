# folder-kb · 本地文件夹知识库

一个**零第三方依赖**的个人知识库：文件以原始格式躺在 `kb/` 文件夹里，SQLite FTS5 负责全文检索，自带一个深色主题的 Web 界面。没有词嵌入、没有向量库、不需要 `pip install` 任何东西。

```
知识库文件夹 (kb/)  ──扫描──▶  切片 + 中文预处理  ──▶  SQLite（元数据 + FTS5 倒排索引）
        ▲                                                     │
        └────────── 上传 / 删除 / 下载 ◀── Web API ◀── 检索 + 高亮片段 ──▶ 浏览器界面
```

## 快速开始

```bat
run.cmd
```

然后打开 <http://127.0.0.1:8777>（端口被占用会自动顺延，控制台会打印实际地址）。

也可以用 PowerShell：

```powershell
.\run.ps1 --port 9000
```

首次启动会自动扫描 `kb/`，把已有文件全部建立索引。

## 环境要求

只有两个：**Python 3.8+**（标准库自带 SQLite FTS5）、**不需要任何第三方包**。

```bash
git clone https://github.com/xiaoyi-suncold/folder-kb.git
cd folder-kb
```

Windows 双击 `run.cmd`；macOS / Linux：

```bash
python3 server.py
```

说明：

- 启动脚本会依次尝试 `.venv` → 环境变量 `FOLDER_KB_PYTHON` → `py -3` / `python` / `python3`，都没有才会报错；
- 端口被占用会自动顺延，控制台会打印实际地址，实际端口写在 `data/kb.port`；
- `data/` 和 `out/` 是运行时产物，不随仓库分发，删掉后重启会自动重建。

## 目录结构

```
kbcore/
  config.py     路径与常量
  textutil.py   中文预处理、查询解析、片段高亮
  extract.py    文本提取（md/docx/html/代码/二进制兜底）与切片
  index.py      SQLite schema、写入、BM25 检索、统计
  library.py    文件夹读写、上传、扫描、删除、展示数据
  keywords.py   关键词抽取（字级 n-gram + 左右熵，无词典）
  graph.py      知识图谱节点/连线构建与缓存
server.py       HTTP 服务（静态资源 + JSON API，标准库实现）
web/            index.html / style.css / app.js / graph.js（原生 JS，无构建）
scripts/
  kb.py         命令行：写笔记 / 检索 / 统计（给 Agent 用，不依赖服务）
  kb_ingest.py  给 Agent 的写入入口：先查重再写入，写完本地 git 提交
  kb_push.py    可选：定时把知识库同步到远端仓库
  smoke_test.py 端到端冒烟测试（上传 → 检索 → 改标签 → 删除 → 重建索引）
docs/           放你自己的截图
kb/             你的知识库：文件原样存放在这里，子文件夹即分类
data/           kb.sqlite3（索引，可随时删除重建）、kb.port
```

## 功能

- **上传**：拖拽或多选文件，可选分类目录与标签，上传后立即建索引。
- **检索**：中文按字短语匹配，英文前缀匹配，多关键词 AND；标题 / 路径 / 标签额外加分；命中片段自动高亮。
- **知识图谱**：分类 / 文档 / 标签 / 关键词四类节点，力导向布局 + 深空视觉，可拖拽、缩放、按类型筛选；搜索时命中的文档会在图里高亮。
- **浏览**：左侧按分类分组的文档列表，右侧 Markdown 渲染（标题、列表、代码块、引用、表格、链接）。
- **维护**：重建索引（按 SHA-256 + mtime 跳过未变化文件）、改标题、改标签、下载原件、删除。
- **深链**：`/?q=关键词` 直接带搜索词打开，`/?upload=1` 直接打开上传框，`/#doc-12` 直接打开某篇文档。

## 检索是怎么做到中文能搜准的

FTS5 的 `unicode61` 分词器把连续的汉字当成一个词元，所以「知识库」只会有这一个 token，搜「知识」永远打不中。解决办法在写索引时完成：把每个汉字用空格隔开。

```python
def prep(text):
    return CJK_RE.sub(lambda m: f" {m.group(0)} ", text)
```

于是「知识库」被索引成 `知` `识` `库` 三个 token；查询时把中文词转成短语 `"知 识 库"`，FTS5 的短语查询要求 token 连续出现，等价于一次「按字的短语匹配」。没有结果时自动降级为 `"知" AND "识" AND "库"`。

长文档整篇作为一个检索单元会让 BM25 的长度归一化失真，也无法精确给出命中位置，所以按 Markdown 标题分节、再按段落装箱（目标 1100 字符，硬上限 1800）切成切片，`chunks.id` 直接作为 FTS5 的 `rowid`，检索时一次 JOIN 就能拿回原文生成高亮片段。

细节见 `kb/技术笔记/全文检索设计.md`。

## 自带的示例内容

`kb/` 里放了一批可以直接用的无人机基础知识（来源都是公开文档，不含任何私域数据）：

| 文件 | 内容 |
|---|---|
| `kb/无人机/ArduPilot 常用参数速查.md` | 姿态环、滤波器、定高定点、安全门限的典型值 |
| `kb/无人机/PID 调参流程与振荡诊断.md` | 调参顺序、振荡频率与环节的对应表、症状速查 |
| `kb/无人机/飞行日志分析入门.md` | 日志格式、工具链、关键消息、解析陷阱 |
| `kb/无人机/RTK 与 GNSS 定位配置.md` | 定位等级、ArduPilot 参数、基站架设、精度判据 |
| `kb/无人机/MAVLink 常用消息与链路参数.md` | 消息 ID 表、链路速率参数 |
| `kb/无人机/多旋翼机架与动力选型.md` | 轴距桨径对照、KV 选型、拉力效率合格线 |
| `kb/无人机/电机电调与动力故障排查.md` | 电调协议、故障症状表、Motor Test 顺序 |
| `kb/无人机/常见传感器选型与故障.md` | 定高传感器对比、激光失效条件、毫米波选型 |
| `kb/无人机/失控保护与失效模式.md` | 保护参数、RTL 配置、链式失效分析 |
| `kb/无人机/航线规划与自动作业.md` | 航测重叠率、GSD 公式、航点动作、转弯方式 |

不需要就整目录删掉，索引会跟着重建。

## 知识图谱里的关键词是怎么选的

不是随便切的：先用字级 n-gram 统计候选，再用**左右熵**判断它像不像一个词——「件夹」「识库」这类跨词边界的碎片，一侧邻字几乎固定、熵接近 0，会被直接淘汰；标题（Markdown heading）是作者亲手写的概念，优先入选。

## 作为 Agent 的长期记忆

这个库同时可以当 Agent 的记忆：写笔记不需要开 Web 服务。

```bash
# 写入一条记忆（同名文件会自动追加「补充」小节，不会产生重复文件）
python scripts/kb.py note "SQLite FTS5 中文索引" "把汉字逐个插空格再建索引，查询时用单字短语。" --category 记忆 --tags 检索,sqlite

# 消化一篇长文：先看骨架，再读正文
python scripts/kb.py digest 3 --preview 160
python scripts/kb.py show 3 --chars 4000

# 记一行学习日志（自动建索引）
python scripts/kb.py log "FTS5 列权重" "标题命中会被长文档稀释，用 bm25(t,10,1) 纠正。" --source "SQLite 官方文档"

# 检索自己的记忆
python scripts/kb.py search "检索 原理" --limit 5

# 概况
python scripts/kb.py stats
```

## 可选：定时同步到远端

`scripts/kb_push.py` 会提交未提交的改动并推送到 `origin/main`，失败也写进 `logs/push.log`。不想要自动同步就删掉它，或者只用 `--dry-run` 看它打算做什么。

```bash
python scripts/kb_push.py --status
python scripts/kb_push.py --dry-run
python scripts/kb_push.py
```

## 设计取舍

- **文件是唯一事实来源**：`data/kb.sqlite3` 只是投影，删掉可重建，原件永不改动。
- **不引入向量库**：BM25 + 中文按字短语在几千篇文档规模下够用，且零依赖、零运维。
- **前端无构建**：原生 JS + canvas 力导向，改完刷新即可，不需要 node/npm。

## 许可

MIT
