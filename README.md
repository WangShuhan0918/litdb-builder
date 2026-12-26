# litdb-builder

> 本地两层次文献数据库构建与维护 skill · A local two-level literature database builder skill

<p align="center">
  <a href="#中文"><kbd>中文</kbd></a> &nbsp;&nbsp; <a href="#english"><kbd>English</kbd></a>
</p>

---

## 中文

[English ↓](#english)

把「研究主题 → 两层目录 → 索引 CSV → 全文 PDF → 文献笔记 → 可溯源综述」固化成一个可重复流程。
核心不是「搜一次文献」，而是**维护一个可被各类 AI 研究工具稳定检索的本地全文知识资产**。

### 核心特性

- **唯一入口** `litdb.py`：18 个子命令，纯标准库，不访问网络；`doctor` 列边界，`ask` 做自然语言路由
- **两层目录**：总目录 + 子目录；先读文献再提案、暂定可修订；每篇论文只进一个主目录
- **12 列索引 CSV**（UTF-8 BOM + CRLF）：README、Starter List、`数据库状态.json` 自动同步
- **只收全文 PDF**：校验 `%PDF-` 头与 >50KB；CAJ 改后缀不算
- **增量生长**：每轮 5–10 篇 —— `discover → 层 1 核验 → 下载 → add → sync → brief → readnote`
- **文献笔记**：`brief`（四段简介）+ `readnote`（read2review 模板 + RCOS 行）
- **综述与引用核验**：`review`（RAG 索引 / 检索 / 证据卡 / 写作 / 质检）+ `cite-audit`（GoToR 可点击 PDF）
- **自进化**：`sync` 结束强制问踩坑 → `lessons.md` → 固化规则 → `evals/regression.py` 回归

### 逻辑图

**工作逻辑图** — 从研究主题到文献库，再到综述链路（颜色 = 阶段组，琥珀色 = 产出文件）

![工作逻辑图](assets/architecture.png)

**skill 路由图** — `litdb.py` 是唯一入口，外圈是按阶段调起的 skill（颜色 = 功能簇）

![skill 路由图](assets/skill-map.png)

> 图源文件在 `docs/diagrams/`（HTML + CSS），改图后运行 `bash docs/diagrams/render.sh` 重新出 PNG。

### 目录结构

```text
litdb-builder/
├── SKILL.md                    # 入口：6 个 Phase 流程 + 硬约束 + 失败模式表
├── references/
│   ├── schema.md               # CSV 字段 / README / 命名规范
│   ├── taxonomy.md             # 两层目录设计
│   ├── maintenance.md          # 增量生长、下载集成、审计
│   ├── orchestration.md        # skill 边界 + 路由表 + 调用深度
│   ├── review-workflow.md      # 文献综述工作流（Phase 1–7）
│   ├── citation-audit-pointers.md  # 引用核验 / 证据指针
│   └── advisor-report.md       # 导师汇报模板
├── scripts/
│   ├── litdb.py                # 18 个子命令的 CLI
│   ├── review_pipeline.py      # 证据卡 pipeline
│   └── review_check.py         # 综述质检
├── assets/
│   ├── architecture.png        # 工作逻辑图
│   ├── skill-map.png           # skill 路由图
│   ├── README.template.md      # 文献库 README 模板
│   ├── starter-list.template.md
│   └── growth.template.md
├── evals/
│   ├── regression.py           # 自动化回归（当前 PASS=61 FAIL=0）
│   ├── lessons.md              # 实战经验池
│   └── prompts.md / test-prompts.json  # 测试用例
└── docs/diagrams/              # 图源文件（HTML）+ render.sh
```

### 安装

```bash
git clone https://github.com/WangShuhan0918/litdb-builder.git ~/.claude/skills/litdb-builder
```

（目录已存在时可用 symlink；Claude Code 会自动发现 `~/.claude/skills/` 下的 skill。）

### 快速开始

```bash
# 0. 体检：看边界 + 库状态
python3 scripts/litdb.py doctor

# 1. 初始化（先基于种子文献给目录提案，用户确认后再建）
python3 scripts/litdb.py init --root ~/Desktop/文献数据库_<主题> --topic "<研究主题>" --taxonomy taxonomy.json

# 2. 看缺口（--dry-run 只出计划）
python3 scripts/litdb.py grow --root ~/Desktop/文献数据库_<主题> --dry-run

# 3. 层 0 检索 → 候选池.json（默认 anysearch；CNKI 只做高级筛选 fallback）
python3 scripts/litdb.py discover --root ~/Desktop/文献数据库_<主题> \
    --subdir "<子目录>" --question "<研究问题>" --source anysearch

# 4. 核验后入库
python3 scripts/litdb.py add --root ~/Desktop/文献数据库_<主题> --row '{...12 列 JSON...}' --bib
python3 scripts/litdb.py sync --root ~/Desktop/文献数据库_<主题> --log
python3 scripts/litdb.py audit --root ~/Desktop/文献数据库_<主题>

# 5. 简介与阅读笔记
python3 scripts/litdb.py brief --root ~/Desktop/文献数据库_<主题> --id 01-01 --append
python3 scripts/litdb.py readnote --root ~/Desktop/文献数据库_<主题> --id 01-01 --write --rcos

# 6. 综述 / 引用核验
python3 scripts/litdb.py review --root ~/Desktop/文献数据库_<主题> --topic "<主题>"
python3 scripts/litdb.py cite-audit --root ~/Desktop/文献数据库_<主题> --topic "<主题>"
```

### CLI 速查（18 个子命令）

| 子命令 | 作用 |
|---|---|
| `init` | 初始化新库：两层目录 + CSV 12 列 + README + Starter List + 状态.json |
| `validate` | 校验库（有 blocking 时退出码 1） |
| `sync` | 重算计数、更新 README / 状态 / Starter List；结束强制问踩坑 |
| `add` | 添加一条 CSV 记录；`--bib` 同时写 `<root>/references.bib` |
| `audit` | 只读审计（blocking / warning / info） |
| `report` | 生成进度 / 导师汇报文案（progress / wechat / email） |
| `discover` | 层 0 广泛检索 → 候选池.json（`--source anysearch\|consensus\|undermind\|openalex\|cnki\|econ-lit\|manual`） |
| `list` | 列出 CSV 条目（按子目录 / 状态 / 期刊级别过滤） |
| `export` | 导出引用清单（markdown 或 csv） |
| `grow` | 增量生长：validate + 缺口表 + 下一步引导（`--auto` 前先 `--dry-run`） |
| `brief` | 四段简介（主题 / 数据 / 识别 / 结论）→ `文献简介.md` |
| `readnote` | 单篇阅读笔记 + RCOS 行（`--write` / `--rcos` / `--fill`） |
| `doctor` | 一次性体检：列 skill 边界 + 推荐入口 |
| `ask` | 自然语言 → 子命令的路由 |
| `review` | 综述全流程编排（`--index-only` / `--query` / `--cards` / `--weave` / `--continue`） |
| `cite-audit` | 引用核验 + 证据指针 + 可点击 PDF（GoToR） |
| `analyze` | 调起 lit-analyst 15 维分析 |
| `index` | 增量 RAG 索引（`--incremental` / `--verify '<关键词>'`） |

### 三种模式

| 模式 | 入口 | 说明 |
|---|---|---|
| 初始化 | `init` → `add` → `sync` → `audit` | 种子文献扫描 → 目录提案 → 建库 → 填 Starter List |
| 增量生长 | `grow` → `discover` → 层 1 核验 → 下载 → `add` → `sync` → `brief` → `readnote` | 每轮 5–10 篇，缺口驱动 |
| 文献综述 / 引用核验 | `review` → `review_check.py` → `cite-audit` | 证据卡 → 写作 → 质检 → 可点击 PDF |

### 开发与回归

```bash
python3 evals/regression.py        # 自动化回归，当前 PASS=61 FAIL=0
bash docs/diagrams/render.sh       # 重新渲染两张逻辑图（需要 Chrome + Pillow）
```

### 硬约束

- 只收 CSSCI / SSCI / SCI 与工作论文 / 预印本；只收全文 PDF
- 不编造文献、DOI、年份、卷期、页码——不确定的字段写「待核实」
- 不删除文件；不覆盖已有条目；替换前先备份
- 不绕过登录、验证码、付费墙；不自动上传 GitHub / Zotero
- `文件名 = 待下载` 表示未入库，不能当作已下载

---

## English

[中文 ↑](#中文)

A skill that turns a research topic into a **local two-level literature database that AI research tools can reliably search** — and then into citable, traceable review material.

### What it does

- **Single entry point** `litdb.py`: 18 subcommands, pure standard library, no network access; `doctor` prints skill boundaries, `ask` routes natural-language requests
- **Two-level taxonomy**: top-level folders + subfolders, drafted from a seed reading and revisable; each paper goes into exactly one main folder
- **12-column index CSV** (UTF-8 BOM + CRLF), with README, Starter List and `数据库状态.json` kept in sync
- **Full-text PDFs only**: checks `%PDF-` magic bytes and >50 KB; renamed CAJ files are rejected
- **Incremental growth** in batches of 5–10 papers: `discover → layer-1 verify → download → add → sync → brief → readnote`
- **Reading notes**: `brief` (four-section summary) + `readnote` (read2review template + RCOS row)
- **Review & citation audit**: `review` (index / query / evidence cards / weave / check) + `cite-audit` (GoToR clickable PDF)
- **Self-evolution**: `sync` asks about pitfalls → `lessons.md` → codify rules → `evals/regression.py`

### Diagrams

See the two diagrams embedded above: [`assets/architecture.png`](assets/architecture.png) (workflow) and
[`assets/skill-map.png`](assets/skill-map.png) (skill routing). Sources live in `docs/diagrams/`; re-render with
`bash docs/diagrams/render.sh`.

### Layout

```text
litdb-builder/
├── SKILL.md            # entry: 6 phases + hard constraints + failure modes
├── references/         # schema, taxonomy, maintenance, orchestration, review-workflow, ...
├── scripts/            # litdb.py (18 subcommands), review_pipeline.py, review_check.py
├── assets/             # templates + architecture.png + skill-map.png
├── evals/              # regression.py, lessons.md, prompts
└── docs/diagrams/      # diagram HTML sources + render.sh
```

### Install

```bash
git clone https://github.com/WangShuhan0918/litdb-builder.git ~/.claude/skills/litdb-builder
```

### Quick start

```bash
python3 scripts/litdb.py doctor
python3 scripts/litdb.py init --root ~/Desktop/文献数据库_<topic> --topic "<topic>" --taxonomy taxonomy.json
python3 scripts/litdb.py grow --root ~/Desktop/文献数据库_<topic> --dry-run
python3 scripts/litdb.py discover --root ~/Desktop/文献数据库_<topic> --subdir "<subdir>" --question "<research question>" --source anysearch
python3 scripts/litdb.py add --root ~/Desktop/文献数据库_<topic> --row '{...12-column JSON...}' --bib
python3 scripts/litdb.py sync --root ~/Desktop/文献数据库_<topic> --log
python3 scripts/litdb.py audit --root ~/Desktop/文献数据库_<topic>
python3 scripts/litdb.py brief --root ~/Desktop/文献数据库_<topic> --id 01-01 --append
python3 scripts/litdb.py readnote --root ~/Desktop/文献数据库_<topic> --id 01-01 --write --rcos
python3 scripts/litdb.py review --root ~/Desktop/文献数据库_<topic> --topic "<topic>"
python3 scripts/litdb.py cite-audit --root ~/Desktop/文献数据库_<topic> --topic "<topic>"
```

### CLI cheat sheet (18 subcommands)

| Command | Purpose |
|---|---|
| `init` | Create a new library: two-level tree + 12-column CSV + README + Starter List + state |
| `validate` | Validate the library (exit 1 on blocking issues) |
| `sync` | Recompute counts, update README / state / Starter List; asks about pitfalls |
| `add` | Append a CSV row; `--bib` also writes `<root>/references.bib` |
| `audit` | Read-only audit (blocking / warning / info) |
| `report` | Progress / advisor report (progress / wechat / email) |
| `discover` | Layer-0 broad search → `候选池.json` (`--source anysearch\|consensus\|...`) |
| `list` | List CSV rows (filter by subdir / status / level) |
| `export` | Export a citation list (markdown or csv) |
| `grow` | Incremental growth: validate + gap table + next steps (`--auto` after `--dry-run`) |
| `brief` | Four-section summary (topic / data / identification / conclusion) → `文献简介.md` |
| `readnote` | Per-paper reading note + RCOS row (`--write` / `--rcos` / `--fill`) |
| `doctor` | One-shot check-up: skill boundaries + recommended entry points |
| `ask` | Natural-language → subcommand routing |
| `review` | Full review pipeline (`--index-only` / `--query` / `--cards` / `--weave` / `--continue`) |
| `cite-audit` | Citation audit + evidence pointers + clickable PDF (GoToR) |
| `analyze` | Invoke lit-analyst 15-dimension analysis |
| `index` | Incremental RAG index (`--incremental` / `--verify '<keyword>'`) |

### Development

```bash
python3 evals/regression.py        # automated regression, currently PASS=61 FAIL=0
bash docs/diagrams/render.sh       # re-render both diagrams (needs Chrome + Pillow)
```

### Hard rules

- Only CSSCI / SSCI / SCI and working papers / preprints; full-text PDFs only
- Never fabricate metadata — unverified fields are marked 「待核实」
- Never delete files or overwrite existing entries; back up before replacing
- Never bypass logins, CAPTCHAs or paywalls; never auto-upload to GitHub / Zotero
- `文件名 = 待下载` means not yet downloaded — never treat it as downloaded
