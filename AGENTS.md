# AGENTS.md — folder-kb（本地文件夹知识库）

本文件给 AI 助手用：在这个目录里工作时先读这里。

## 这是什么

一个零第三方依赖的个人知识库系统：文件以原始格式存放在 `kb/`，SQLite FTS5 做全文检索，
自带深色 Web 界面。没有向量库、没有 embedding、不需要装包。

## 目录

```
kbcore/      核心库：config / textutil / extract / index / library / keywords / graph
server.py    HTTP 服务（标准库实现，静态资源 + JSON API）
web/         前端 index.html / style.css / app.js / graph.js（原生 JS，无构建）
scripts/kb.py 命令行工具（写笔记 / 检索 / 统计），给 Agent 用，不依赖服务
scripts/kb_ingest.py  写入入口：先查重再写入，写完本地 git 提交（不推送）
scripts/smoke_test.py 端到端冒烟（上传→检索→改标签→删除→重建索引）
kb/          知识库正文，子文件夹即分类
data/        kb.sqlite3（索引，可删可重建）、kb.port
run.cmd / run.ps1   启动脚本（自动挑 .venv、FOLDER_KB_PYTHON 或 PATH 里的 python）
```

## 怎么跑

- 启动：`run.cmd`（或 `.\run.ps1 --port 9000`）。默认端口 8777，被占用会顺延，实际端口写在 `data/kb.port`。
- 已经在跑时不要重复启动：先 `netstat -ano | findstr :8777` 或读 `data/kb.port`。
- 也可以直接 `python server.py --port 8777`。

## 常用命令（在仓库根目录执行）

```bat
python scripts\kb.py stats                       :: 概况：文档数、切片数、分类
python scripts\kb.py search "中文 索引" --limit 5 :: 检索（多词 AND）
python scripts\kb.py note "标题" "正文" --category 记忆 --tags 检索,sqlite
python scripts\kb.py log "一句话结论" "细节" --source "来源"
python scripts\kb.py digest 3 --preview 160      :: 看结构：标题树/切片/关键词
python scripts\kb.py show 3 --chars 4000         :: 读正文
```

HTTP 等价接口：`POST /api/note`、`POST /api/reindex`、`GET /api/search?q=`（服务在跑时可直接 curl）。

## 作答约定

- 答案结构：结论先行 → 机制 → 实现 → 代价与失败模式 → 怎么验证 → 参考；没跑过的写「设计」，不写「实现」。
- 事实性结论尽量两个独立来源；只有一个来源要标注「单一来源，待验证」。
- 涉及删除/覆盖 `kb/` 里的文件时先说明要删什么，等确认。

## 写知识库的规矩

- 只写本地 + 本地 git 提交，不自动 push；推送由人决定。
- 写之前先 `kb_ingest.py --check "关键词"` 查重，避免同一主题多篇文件。
- 一篇文档只讲一件事，标题就是结论；正文里回链原始资料路径。
