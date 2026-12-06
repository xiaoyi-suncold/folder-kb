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
  params.py     参数级知识库：导入 / 查询 / diff
  paramdict.py  参数语义库：官方含义 / 更名 / 失效标注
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
  kb_judge.py   可选：把会话队列里值得留的轮次自动整理成笔记入库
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

`kb/` 里带了 60 篇可以直接用的文档，来源全是公开资料（ArduPilot / PX4 / MAVLink 官方文档、公开教材与法规条文），不含任何私域数据。不需要就整目录删掉，索引会跟着重建。

| 目录 | 内容 |
|---|---|
| `kb/无人机/` | 入门十篇：参数速查、PID 调参与振荡诊断、飞行日志分析、RTK/GNSS、MAVLink 链路、机架与动力选型、电机电调故障、传感器选型、失控保护、航线规划 |
| `kb/无人机/知识库/` | 系统化知识：姿态控制原理、振动滤波与陷波、位置控制与定高、EKF 与导航融合、动力系统匹配、电池与电源、结构设计与共振、通信链路与地面站、固定翼与 VTOL、油动与混动、集群与编队、飞控生态对比、故障诊断手册、适航与型号审定 |
| `kb/无人机/知识库/系留*` | 系留无人机专题：原理与调参、组装与调试、控制代码实践、标准与一手资料 |
| `kb/无人机/权威资料/` | 官方资料索引：ArduPilot 调参流程、PX4 调参与日志分析、Betaflight/INAV、多旋翼制作与首飞、法规与安全合规 |
| `kb/无人机/方法/` | 方法论：BIN 解析的丢帧陷阱、把真实前飞误判成 SLAM 漂移的五个错误与 30 秒检查单 |
| `kb/无人机/案例/` | 对照案例：雷达定位与双天线 GPS 在同机同参下的差异 |
| `kb/技术笔记/` | 本仓库自身的设计说明：全文检索设计、HTTP API 参考、DSH 插件移植判定 |
| `kb/研究/` | FTS5 排序与列权重的实验记录 |

## 附带的无人机分析脚本

`scripts/` 里除了知识库本体，还有一批独立的工程脚本，全部改成从命令行取输入、写到 `out/`，可以直接拿去跑自己的日志：

| 脚本 | 作用 | 依赖 |
|---|---|---|
| `flight_log_summary.py` | 日志总览：时长、模式、高度、电压、告警 | pymavlink |
| `aircraft_health_check.py` | 整机体检：飞行包线、振动、GPS、EKF、电池，输出 JSON | pymavlink, numpy |
| `flight_plots.py` | 批量出图：姿态跟踪、电机均衡、振动相关性 | pymavlink, numpy, matplotlib |
| `multi_log_compare.py` | 多份日志横向对比：悬停风扰、高度波动 | pymavlink, numpy |
| `turn_pause_analysis.py` | 自动航线转弯：入弯/最低速、速度损失 | pymavlink, numpy |
| `yaw_oscillation_analysis.py` | 偏航打杆回摆：过冲、反向峰、稳定时间 | pymavlink, numpy |
| `hover_drift_analysis.py` | 悬停漂移：位置环与 IMU 的交叉验证 | pymavlink, numpy |
| `loiter_analysis.py` / `df_bin_report.py` | 定点精度与 BIN 报文统计 | pymavlink, numpy |
| `param_audit.py` / `verify_params.py` / `xlsx_param_diff.py` | 参数体检、期望值核对、参数表 diff | openpyxl |
| `make_param_annotation.py` / `make_param_manual_docx.py` | 把 .param 加上官方说明导出 xlsx / docx 手册 | openpyxl, python-docx |
| `build_paramdict.py` / `fetch_official_sections.py` / `parse_official_params.py` | 抓官方文档建参数语义库 | lxml |
| `apj_info.py` | 读 .apj 固件描述文件 | 无 |
| `tuav_model.py` / `tuav_sim.py` / `tether_tension.py` / `yaw_model_sim.py` | 系留机与偏航的简化模型与仿真 | numpy |

用法统一为「给日志路径，输出进 `out/`」，例如：

```bash
python scripts/aircraft_health_check.py flight.bin
python scripts/flight_plots.py flight.bin
set FLIGHT_OUT=out && python scripts/flight_log_summary.py flight.bin
```

这些脚本不进检索索引（`kb/` 之外），是随库附带的工具，删掉不影响知识库功能。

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

## 可选：参数级知识库

除了全文检索，`kbcore/params.py` 与 `kbcore/paramdict.py` 提供一套参数语义库：把 `.param` 文件或参数表导入 SQLite，再用官方文档给的标题、范围、单位补全含义，最后可以按名称查询或两台机做 diff。

```bash
# 导入一份参数文件或 xlsx 参数表（vehicle 是给这台机起的标签）
python scripts/kb.py param-import data/current.param --vehicle my-quad

# 抓官方参数锚点，建立「这个名字现在还是不是官方参数」的判定表
python scripts/fetch_official_sections.py --vehicle copter

# 用参数库里的记录生成语义库（含更名与失效标注）
python scripts/build_paramdict.py

# 查参数含义 / 精确查某一台机的值 / 两个机型 diff
python scripts/kb.py paramdoc ATC_RAT_RLL_P
python scripts/kb.py param ATC_RAT_RLL_P --vehicle my-quad
python scripts/kb.py param-diff a.param b.param
```

服务端对应 `GET /api/param?name=XXX`（不带 name 时按关键词搜）。

## 可选：把会话自动整理成笔记

`scripts/kb_judge.py` 读一个「会话队列」目录（每轮对话一条 JSONL 记录），按规则预筛 + headless 模型判定，把有复用价值的轮次整理成七段式笔记写进 `kb/`，并按标题相似度（默认 0.88）去重，最后本地提交、不推送。适合接在 Agent 的会话记录上做夜间整理。

```bash
python scripts/kb_judge.py --status        # 看积压
python scripts/kb_judge.py --dry-run       # 只看会做什么
python scripts/kb_judge.py --limit 20      # 正式判定
```

要点：

- 队列目录默认 `~/.dsh/kb-queue`，可用 `--queue` 或环境变量指定；没有这个队列就只会空空退出。
- 需要能调用 dsh 的 headless 模式：用环境变量 `DSH_EXE` / `DSH_BIN` 指向 Electron 主程序与 `dsh/lib/bin.js`，或者把 `dsh` 放进 PATH。
- `DSH_JUDGE_HOME` 指向一个可写目录，避免 headless 会话写配置时权限不足。
- 有文件锁 `data/kb-judge.lock`，并发跑第二份会直接退出（退出码 6）。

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
