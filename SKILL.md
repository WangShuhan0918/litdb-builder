---
name: litdb-builder
description: 构建并维护面向 AI 科研工具的本地两层次文献数据库；支持任意研究主题的两层次目录设计、CSV/README/下载清单生成、PDF 入库校验、增量生长与导师汇报。当用户说“建文献库”“初始化文献库”“给 AI 用的文献库”“补文献”“文献库审计”“研究主题可变的文献库”“自增长文献库”“文献数据库初始化”时使用。
---

# 本地文献数据库构建与维护

## 这个 skill 解决什么问题

把“研究主题 → 两层次目录 → 索引 CSV → README → Starter List → PDF 下载入库 → 计数同步 → 导师汇报”固化成可重复流程。核心不是“搜文献”，而是**维护一个可被 WorkBuddy/Codex 等 AI 工具稳定检索的本地全文知识资产**。

**不可协商边界**（完整清单见文末「硬约束与反例」）：只收 CSSCI/SSCI/SCI 与工作论文/预印本；
只收全文 PDF；不编造文献字段。违反任一条，本次结果作废。

## 为什么它是“自生长”的

- `数据库状态.json` 记录条目数、已下载数、待下载数、唯一论文数、重复数、每个子目录的覆盖率和最近审计结果。
- `sync` 每次重算计数，`audit` 找出缺口，`grow` 只补缺口，不推倒重来。
- 每次调用都从 CSV + 状态文件恢复，不需要记住上一次做了什么。
- 它不是后台常驻程序；每次使用都是一个可续跑的增量会话。用户说“继续补文献”“接着补”时，直接读状态文件继续。

## 输入

开始前先确认：

| 输入 | 说明 | 默认 |
|---|---|---|
| `topic` | 研究主题，必填 | 无 |
| `root` | 库根目录 | `~/Desktop/文献数据库_<topic>/` |
| `scope` | 文献范围：语言、年份、数量、来源 | CSSCI/SSCI/SCI 全部；近 20 年优先 |
| `mode` | `init` / `grow` / `audit` / `report` | 无已有库用 `init`，已有库用 `grow` |
| `existing` | 是否已有库 | 若 `root` 已存在，先 `validate`，不要重建 |

如果用户只给了主题，先做**种子文献扫描**（见 Phase 1 第 0 步），再输出一个**目录提案**，等用户确认后再创建目录。不要一边设计一边写文件。

## 目录提案（Phase 1，暂定可修订）

> 目录不是先验拍定的分类，而是**检索时的投放边界**（每篇论文一个主目录）；它随阅读修订。
> 做法是「先读文献 → 暂定目录 → 边读边改」，不追求一次定死。

### 0. 种子文献扫描（先做）

- **读多少**：10–20 篇（每个候选方向至少 1 篇）；文献少的主题 8–10 篇也可起步
- **读多深**：**只读标题 + 摘要**（必要时看关键词/图表），不读全文——全文阅读在 init 之后走 `readnote`
- **选哪些**：近 10 年为主，经典奠基文献不限年份；CSSCI / SSCI / SCI 优先，工作论文 / 预印本可补充；中英文并行（anysearch `academic`；需要 CNKI 高级筛选时再 fallback）
- **产出**：开放编码——把反复出现的主题词 / 机制 / 对象 / 情境记下来 → 归成初步类别 → 作为目录提案的依据
- 种子文献写入候选池；目录提案中每个子目录列 2–3 篇作为「依据」

### 原则

- **两层次**：总目录 + 子目录，不再细分三级。
- **单一归属**：一篇论文只进一个主目录；方法类论文可在方法目录出现一次，标“方法角色”，在实质目录标“实质角色”，不要重复软链接。
- **可检索**：目录名能独立表达“这个目录收什么”，不要用“其他”“综合”“若干”这类空目录名。
- **有边界**：每个总目录配一句“收录什么 / 不收录什么”的投放边界。
- **可修订**：目录是暂定的——读到放不进、或某子目录长期 <2 篇、或一个子目录出现两类议题时，按「放不进怎么办」处理。
- 总目录 4–6 个，每个总目录下 3 个左右子目录（可 2–4 个）。
- 每个子目录最终至少 2 篇，否则该目录的设计不成立（应合并）。
- 中文名称优先；英文期刊论文的标题保持原文，不翻译。

### 四种可选的总目录骨架（只是启发，不是标准）

> 先完成种子文献的开放编码，再参考下面四种骨架；可完全不用，按文献里涌现的主题定。

1. **理论—机制—情境—方法**：理论基础 / 核心机制 / 中国或制度情境 / 实证方法。
2. **现象—机制—调节—识别**：结果变量 / 作用机制 / 异质性或调节因素 / 识别策略。
3. **微观—中观—宏观—政策**：个体或家庭 / 企业或城市 / 地区或国家 / 政策含义。
4. **概念—测度—因果—异质性**：概念与理论 / 指标测度 / 因果识别 / 群体或地区差异。

### 放不进怎么办（修订规则）

1. **超出主题** → 不收（候选池备注「超出主题」）。
2. **归到相邻子目录** → 把该子目录的「收录什么 / 不收录什么」边界改宽。
3. **加新子目录** → 回查同级是否有重叠、子目录是否 ≥2 篇。
4. **子目录 <2 篇** → 合并到相邻子目录；临时「其他」必须写清边界，不是黑箱。

修订动作必须同步：改 CSV 的 `所属总目录 / 所属子目录` → README 目录树与边界表 → `sync` → `audit` → `GROWTH.md` 记一行。

### 目录修订时机

| 情形 | 动作 | 是否固定 |
|---|---|---|
| 读到一篇放不进任何子目录 | 立即按「放不进怎么办」处理 | 随时 |
| 子目录 <2 篇（首次 audit 后） | 与相邻子目录合并 | audit 后 |
| 一个子目录里明显出现两类议题 | 拆分为两个子目录 | 每轮阅读后 |
| 读完 5–10 篇（一轮 `grow` 或一批 `readnote` 结束） | 目录评审：改名 / 移动 / 合并 / 拆分 | 每轮固定 |
| 首次写完综述提纲（Phase 6 前） | 按论证结构最后一次校准 | 一次 |

### 命名规则

- 格式：`N_NN_中文描述`，例如 `2.3_集聚对收入分配与城乡群体差距的影响`。
- 禁止空格、斜杠、反斜杠、冒号、问号、星号、引号、尖括号、竖线。
- 名称要能独立表达“这个目录收什么”，不要用“其他”“综合”“若干”这类空目录名。
- 中文名称优先；英文期刊论文的标题保持原文，不翻译。

### 输出

给用户一份目录表：

| 总目录 | 子目录 | 收录内容 | 不收录 | 种子文献（依据） |
|---|---|---|---|---|
| `1_...` | `1.1_...` | ... | ... | 2–3 篇 |

🔴 CHECKPOINT：把目录表给用户确认后才进入 Phase 2；用户明确说“直接建”才可跳过确认。

## 初始化（Phase 2）

用 skill 自带的 CLI 创建，不要手写 CSV 和 README：

```bash
python3 <skill_dir>/scripts/litdb.py init \
  --root "<库根目录>" \
  --topic "<研究主题>" \
  --taxonomy "<taxonomy.json>"
```

`taxonomy.json` 格式：

```json
{
  "top_level": [
    {
      "name": "1_理论基础",
      "include": "理论、概念、模型、经典文献",
      "exclude": "中国经验数据估计、政策评估",
      "subdirs": [
        {"name": "1.1_空间经济学", "include": "...", "exclude": "..."},
        {"name": "1.2_空间均衡", "include": "...", "exclude": "..."}
      ]
    }
  ]
}
```

`init` 会创建：

```text
<root>/
├── 1_.../
│   ├── 1.1_.../
│   ├── 1.2_.../
│   └── 1.3_.../
├── 2_.../
├── ...
├── README.md
├── README_文献索引.csv
├── 下载清单_Starter_List.md
└── 数据库状态.json
```

CSV 固定 12 列（UTF-8 BOM + CRLF），完整字段语义见 `references/schema.md` 第 1 节。文件名规范 `年份_第一作者_期刊缩写_短标题.pdf`（如 `2022_WanGH_JJYJ_城乡分割与消费.pdf`），完整规则也见 schema.md 第 4 节。**`文件名=待下载` 表示未入库，不能当作已下载。**

`init` 不覆盖已有文件。若根目录已存在，要求用户换路径或显式 `--force`；即使 `--force`，也会先备份。

## Starter List（Phase 3）

每个子目录推荐 **2–3 篇**代表性文献。表格列与 CSV schema 对齐（编号/所属子目录/年份/第一作者/期刊/期刊级别/标题/核心机制或结论/文件），完整格式见 `references/schema.md` 第 3 节。

要求：

- 优先 CSSCI/SSCI/SCI 中的高影响、经典或近 5 年高被引论文；
- 每篇至少通过 OpenAlex、Crossref 或 CNKI 中的一条记录核验；
- 不能编造标题、作者、年份、期刊、DOI；不确定的字段写「待核实」；
- 一篇论文只进一个子目录；跨维度论文放最具体的子目录；
- 方法类论文可以同时出现在方法目录和实质目录，但要标「方法角色 / 实质角色」。

把结果写入 `下载清单_Starter_List.md`，同时把对应行写入 `README_文献索引.csv`（`文件名` 先填 `待下载`）。

## 增量生长（Phase 4，核心）

已有库不要重建。每次按这个循环走：

```text
读取状态 → validate → 缺口分析
→ 层0 广泛检索（anysearch 默认；Consensus/Undermind/OpenAlex/CNKI 可选，撒 10–20 个候选）
→ 候选池预筛（贴合度/期刊级别/研究细节/共识信号，留 5–10 篇）
→ 层1 核验（≥2 来源交叉确认，anysearch 兜底）→ 下载 PDF
→ 校验 → 移动/重命名 → CSV 回填 → sync → brief 四段简介 → readnote 单篇阅读笔记 → 写 growth log → audit
```

**brief 四段简介**：每篇入库后跑 `litdb.py brief --id XX-YY [--pdf <路径>] --append`，输出「主题 / 数据 / 识别 / 结论」四段，追加到 `<root>/文献简介.md`。这是给导师和综述写作用的速查卡，不入 CSV 12 列Schema。

**readnote 单篇阅读笔记**：`litdb.py readnote --id XX-YY [--pdf <路径>] [--write] [--rcos]`。产出三件事：
1. **单篇读取表**（章节｜落位密码｜关键句/页码｜我的批注）——read2review-reading 的逐节标注模板；
2. **RCOS 行草稿**（ROF/SPL/CPL/GAP/POC/RFW/RAT/主题词/定位/二手标记）——交接 read2review-notes 的跨篇并排表；
3. **POC 清单 + RAT 一句话草稿 + 三问**——交接 read2review-review 的综述提纲素材。

CSV 元数据自动填；临界阅读字段（ROF/SPL/CPL/GAP/POC/RFW/RAT/主题词/定位）留「待填」占位，由 Agent 阅读 PDF 后补全。`--rcos` 把 RCOS 行追加到 `<root>/RCOS_表.md`（幂等，已含则 skip）。

层 0 的候选池用 `litdb.py discover` 落盘为 `候选池.json`（全部 `verify_status=待核验`），预筛后才进层 1；候选池内容永远不直接进 CSV。

**层 0 检索路由（v2 双轨）**：

| 场景 | 入口 | 说明 |
|---|---|---|
| **任意语言，默认发现** | `anysearch` `--tag academic`（`--language zh-CN` 或 `en`） | 一切补文献需求、用户提供的新文献，都用 anysearch 全网检索 |
| 需 CNKI 高级筛选（指定期刊/年份区间/基金/收录期刊） | `cnki-advanced-search` | anysearch 不支持这些筛选条件，CNKI 保留为 fallback |
| 中文 PDF 下载 | `cnki-download` | |
| 英文 OA PDF 下载 | OA 副本脚本 | |

其他来源：Consensus 查英文 SSCI/SCI（研究问题式检索，带研究细节与共识判定）；Undermind 处理交叉领域/深机制选题（慢，一次一个）；econ-lit-search 作为 `discover --source econ-lit` 选项（v2）。详见 `references/maintenance.md` 第 4 节 + `references/orchestration.md` 第 6 节。

### 1. 读取状态

先读 `数据库状态.json` 和 CSV，确认：

- 当前条目数、已下载数、待下载数、唯一论文数、重复数；
- 每个子目录的篇数；
- 上次审计时间与未解决问题。

不要用旧的 `cnki_download_state.json` 或 `failures/` 作为进度依据；以 CSV 的 `文件名` 和目标子目录的实际文件为准。

### 2. 缺口分析

按优先级检查：

1. 子目录 <2 篇；
2. `待下载` 条目尚未补 PDF；
3. 有文件但 CSV 未回填；
4. DOI 缺失（`DOI 待核实`）；
5. 重复编号、重复 DOI、题名+年份重复；
6. 文件与 CSV 文件名不一致；
7. README 计数与 CSV 不一致；
8. Starter List 中仍写“待下载”的条目。

每次只选 **5–10 篇**，不要一次性塞几十篇。按缺口和主题优先级排序，并说明为什么选它们。
🔴 CHECKPOINT：候选清单（5–10 篇）交用户确认后再进入下载。

### 3. 候选核验（层 1）

优先级：

1. **anysearch 全网检索**（元数据未知时首选）：输入标题/作者/关键词，命中期刊官网、NBER/IZA/CEPR/SSRN、arXiv、Google Scholar 等，直接拿 DOI/卷期/页码；
2. CNKI/CSSCI 原刊记录（中文文献优先）；
3. OpenAlex / Crossref（DOI、作者、年份、期刊、卷期、页码）；
4. 期刊 OA 页面或作者主页（PDF 来源）；
5. Consensus/Undermind 报告只作线索，其元数据偶尔不准，不作为核验来源。

**入目录时机**：先下载 PDF，再填 CSV 元数据，最后才定子目录——不要先分类后找文献。working paper（NBER/IZA/CEPR/arXiv/SSRN）常不在 OpenAlex/Crossref 全索引，anysearch 是兜底通道。

核验字段：标题、作者、年份、期刊、卷期、页码、DOI、摘要关键词。至少两条来源交叉确认；只有一条来源时标“待核实”。

**v2 新增：层 1 并行跑 check-ref（真实性核验）**
现有核验只做「字段完整性」；`check-ref` 补「真实性 + 是否张冠李戴」这一层：
- 检索标题/DOI 是否真实存在；与 OpenAlex/Crossref 字段比对；
- 调用 `~/.claude/skills/check-ref/SKILL.md`（只读审计，产 Markdown 报告）；
- 与 verify 并行跑；报告作为入库决策依据（真实性失败 → 不入库/标「待核实」）。

### 4. 下载 PDF

统一复用 `cnki-download` skill，不要另写爬虫，不要用旧的 `cnki_batch_download.py`：

- 默认 PDF；不静默回退 CAJ；
- 用用户已登录的 CNKI 会话；
- 优先详情页明确标注的 **PDF下载**，不要用结果列表里不标格式的“下载”；
- 下载后校验：`%PDF-` 头、`file` 报 PDF、大小 >50KB、页数与卷期页码一致；
- 在浏览器打开首页截图核验标题、作者、期刊、DOI；
- 移动到 `2026-12-18/` 暂存目录改名，核验后再移入目标子目录；
- 回填 CSV 的 `文件名`、DOI、卷期；追加 `CNKI下载（YYYY-MM-DD）`；
- 更新 Starter List 的“文件”状态；
- 运行 `litdb.py sync` 更新计数；
- 追加 `GROWTH.md` 记录。

如果出现「安全验证/拖动下方拼图完成验证」：提醒用户在 Chrome 窗口手动拖滑块，完成后继续。不要自动绕过、不要换代理、不要用海外镜像。

### 5. 入库规则

- 文件名必须符合 `年份_第一作者_期刊缩写_短标题.pdf`；
- 同一论文只保留一个主文件；双处投放时复制一份，不要移动原文件；
- 不删除任何文件；需要替换时先备份；
- 不覆盖已有条目；新增用新编号；
- 编号 `XX-YY` 全局唯一；
- `所属总目录/子目录` 必须与实际目录完全一致。

### 6. 同步与审计

```bash
python3 <skill_dir>/scripts/litdb.py sync --root "<库根目录>"
python3 <skill_dir>/scripts/litdb.py audit --root "<库根目录>"
```

`sync` 重算计数、更新 README 第 8 节、写状态文件；`audit` 只读，输出 blocking / warning / info。

### 高频子命令速查

| 命令 | 用途 | 常用参数 |
|---|---|---|
| `litdb.py list` | 列出 CSV 条目 | `--subdir <名>` `--status pending\|downloaded` `--level CSSCI\|SSCI\|SCI` |
| `litdb.py grow` | 增量生长：validate + 缺口表 + 下一步引导 | `--batch 5`（默认 5，符合「每次 5–10 篇」纪律） |
| `litdb.py export` | 导出引用清单 | `--format markdown`（默认，按总目录分组）或 `--format csv` |
| `litdb.py discover` | 层 0 广泛检索落候选池 | `--subdir <名> --question '<研究问题>' --source anysearch\|consensus\|undermind\|openalex\|cnki\|econ-lit\|manual` |
| `litdb.py add` | 单条入库 | `--row '<JSON 12 列>'` |
| `litdb.py brief` | 生成文献简介（主题/数据/识别/结论 四段式） | `--id XX-YY`（可多次） `--pdf <路径>`（提取首页摘要补充） `--append`（追加到 `文献简介.md`，幂等） |
| `litdb.py readnote` | 生成单篇阅读笔记（read2review 衔接） | `--id XX-YY`（可多次） `--pdf <路径>`（提取前 3 页附后） `--write`（写 `<root>/阅读笔记/<ID>_笔记.md`） `--fill`（调 Anthropic Messages API 自动填页边密码，需 `ANTHROPIC_API_KEY` + `ANTHROPIC_BASE_URL`） `--rcos`（追加一行到 `<root>/RCOS_表.md`，幂等；--fill 覆盖已有行） |
| `litdb.py doctor` | 一次性体检：列 skill 边界 + 推荐入口 | 无参数 |
| `litdb.py ask` | 智能路由：自然语言 → 子命令 | `--query '<自然语言>'` |
| `litdb.py review` | 综述全流程编排（Phase 1-7 + CHECKPOINT） | `--topic <主题>` `--phase <1-7/index/query/cards/weave/check>` `--index-only` `--query '<问题>'` `--cards` `--weave` `--continue` |
| `litdb.py cite-audit` | 引用核验 + 证据指针 + 可点击 PDF（GoToR） | `--topic <主题>` `--root <库根>` |
| `litdb.py analyze` | 调起 lit-analyst 15 维分析 | `--id XX-YY`（可多次） `--root <库根>` |
| `litdb.py index` | 增量 RAG 索引 | `--root <库根>` `--rag-root <RAG目录>` `--incremental` `--verify '<关键词>'` |
| `litdb.py add --bib` | 入库同时追加 BibTeX 到 `<root>/references.bib` | 同上 + `--bib` |
| `litdb.py grow` | 增量生长（v2 加 --auto/--dry-run） | `--batch N` `--auto` `--dry-run` |

`grow` 不直接下载论文；它输出 gap 表后，提示用户走 `discover → 层 1 核验 → add → sync → audit` 的标准循环。`--auto` 跑前先 `--dry-run` 输出计划，用户确认再全自动循环。

**v2 新增 orchestrator 能力**：所有路径从 `litdb` 子命令进入，用户不用记 skill 名字。skill 边界 + 路由表见 `references/orchestration.md`。

**v2 新增 踩坑回流硬规则**：`litdb sync` 结束时强制问一次「本次有踩坑吗？」，用户回答则写入 `数据库状态.json` 的 `lessons` 字段 + stdout 输出；`LITDB_SKIP_PITFALL=1` 可跳过（脚本自动化时用）。

## 审计（Phase 5）

`audit` 是只读的，不修改任何文件。检查：

- 目录名是否含非法字符；
- CSV 是否 BOM + CRLF、12 列、编号唯一；
- `所属总目录/子目录` 是否与实际目录一致；
- `文件名 != 待下载` 的文件是否存在、是否 `%PDF-`、是否 >50KB；
- 文件名与 CSV 是否一致；
- 重复 DOI、重复题名+年份；
- 每个子目录是否至少 2 篇；
- README 计数与 CSV 是否一致；
- Starter List 中是否还有“待下载”；
- 状态文件计数是否与 CSV 一致。

输出按 severity 分级：

```text
[blocking] ... 必须修复
[warning]  ... 待修复（非阻断）
[info]     ... 可选优化
```

🔴 CHECKPOINT：不要自动修复 blocking；先报告，等用户确认后再动手。

## 汇报（Phase 6）

用 `references/advisor-report.md` 的模板生成给导师的微信/邮件文案。要求：

- 先说结论，再给数字，最后说需要导师确认的事项；
- 只写已核验的事实，不夸大；
- 明确写出剩余缺口和下一步；
- 微信版 150–250 字，邮件版 300–500 字；
- 不编造“已完成”“全部覆盖”等表述。

## 路由

- 目录设计细节：`references/taxonomy.md`
- CSV / README / 命名规范：`references/schema.md`
- 增量生长、下载集成、审计：`references/maintenance.md`
- 导师汇报模板：`references/advisor-report.md`
- **文献综述工作流**：`references/review-workflow.md`（写综述时按 Phase 1–7 走；
  配套脚本 `scripts/review_pipeline.py` 证据卡生成、`scripts/review_check.py` 质检）
- **引用核验 / 证据指针工作流**：`references/citation-audit-pointers.md`（审计已有综述/开题报告：
  claims → RAG 核验修订 → 句子级证据指针 → PDF 可点击引用高亮；本 skill 一等公民工作流，与 review-workflow 同级）
- CNKI 下载细节：`~/.claude/skills/cnki-download/SKILL.md`
- CNKI 详情页元数据：`~/.claude/skills/cnki-paper-detail/SKILL.md`
- CNKI 检索：`~/.claude/skills/cnki-search/SKILL.md`
- CNKI 结果解析：`~/.claude/skills/cnki-parse-results/SKILL.md`
- **单篇阅读 + 页边密码**：`~/.claude/skills/read2review/references/capabilities/read2review-reading.md`（litdb.py readnote 生成模板，Agent 读 PDF 后填页边密码）
- **跨篇 RCOS 并排**：`~/.claude/skills/read2review/references/capabilities/read2review-notes.md`（litdb.py readnote --rcos 追加行到 RCOS_表.md）
- **综述提纲**：`~/.claude/skills/read2review/references/capabilities/read2review-review.md`（readnote POC + RAT 交接给 review）
- **综述写法（四拍引擎 + 十三审计门）**：`~/.claude/skills/lit-review-weave/SKILL.md`（litdb.py brief + readnote 产出 → lit-review-weave 消费 → 交付三件套）
- **深度分析 / 理论建构**：`~/.claude/skills/lit-analyst/SKILL.md`（`litdb analyze` 调起；15 维 + 知识图谱 + 跨篇横向比较——与 read2review-reading 的「逐节读」不重叠：read2review-reading 为综述服务，lit-analyst 为理论建构服务。输入 = litdb CSV + 可选 PDF，输出 = 分析报告，不入 litdb CSV）
- **引用管理 / BibTeX**：`~/.claude/skills/citation-management/SKILL.md`（`litdb add --bib` 时调用）
- **文献真实性核验**：`~/.claude/skills/check-ref/SKILL.md`（层 1 核验并行跑；补「真实性」这一层——现有 verify 只做字段完整性）
- **文献检索**：`~/.claude/skills/anysearch/SKILL.md`（层 0 默认入口）+ `~/.claude/skills/econ-lit-search/SKILL.md`（`discover --source econ-lit` 选项）
- **skill 边界 / 路由总表**：`references/orchestration.md`

## 文献综述模式

用户说“写综述”“基于文献库写一篇综述”时，转入 `references/review-workflow.md`：
Phase 1 定题与框架（理论框架在前，文献综述在后）→ Phase 2 覆盖审计 → Phase 3 补文献
→ Phase 4 证据卡（`review_pipeline.py`）→ Phase 5 理论追溯 → Phase 6 写作
（引用直接写（作者，年份）链接）→ Phase 7 质检（`review_check.py` 0 broken 才交付）。

**Phase 6 写作的写法层**：转入 `~/.claude/skills/lit-review-weave/SKILL.md`。
litdb-builder 负责「原料」（brief 四段简介 + readnote RCOS 行 + 证据卡），
lit-review-weave 负责「写法」（四拍引擎 + 声音斜坡 + 三条反检验 + 十三项审计门）。
交接顺序：brief → readnote → lit-review-weave 三件套交付（综述文本 + 论证拆解表 + 审计报告）。

## 引用核验与证据指针模式

用户说“核验/优化已有综述（或开题 RP）的文献综述”“把引用定位到原文句子”“引用可点击跳转原文”时，
转入 `references/citation-audit-pointers.md`：
阶段 0 抽取 claims（原稿不动，改稿另存 v2）→ 阶段 1 限定 doc 的 RAG 核验 + 修订/补库
→ 阶段 2 句子级证据指针（quote 逐字校验 0 失配才交付）→ 阶段 3 PDF 引用加 GoToR 链接 →
单页摘录（带黄色高亮）。要点：高亮用字符流规范化匹配找句子矩形；WPS 不认 URI/跳页，
链接一律 GoToR 指**单页摘录**；重编译 PDF 后重跑 `pdf-links`（幂等）。

本工作流是 litdb-builder 一等公民流程，与 review-workflow 同级；前置条件是文献库已通过 `litdb.py audit`（0 blocking）。

## 持续迭代（本 skill 的维护节奏）

- 每次实战复盘后，把踩坑追加到 `evals/lessons.md`（一行：日期 | 场景 | 踩坑 | 已固化规则）；
- 能变成规则的立刻改本文件或 `references/` 对应章节；
- 每季度或每次大改后跑一轮 darwin-skill 结构体检（优化前先读 `evals/lessons.md`；
  不可协商边界写进优化指令）；配对多数决 keep/revert，回归以 `review_check.py` PASS 为准。
- 测试用例在 `evals/prompts.md`（E1–E8）与 `test-prompts.json`（darwin 用）。

## 失败模式与回退

遇到下表情形，按「触发条件 → 一线修复 → 仍失败兜底」三步处理；兜底后仍无解就停下报用户。

| 触发条件 | 一线修复 | 仍失败兜底 |
|---|---|---|
| `init` 报错 `根目录已存在` | 确认是否已有库；有则转 `grow`（不重建）；确需覆盖才加 `--force`（会自动备份） | 换新路径，等用户确认 |
| `taxonomy` 解析出非法目录名（常见：`<(...)` 进程替换没有 `.json` 后缀，被当 markdown 读） | 写入真实 `.json` 文件再传 `--taxonomy` | 让用户提供 taxonomy JSON |
| 下载文件头不是 `%PDF-` 或 <50KB | 不删除文件；移到暂存；改用 `cnki-download` 流程重下 | 标 `待下载`，备注写原因，报用户 |
| 页面出现「安全验证/拖动下方拼图」 | 停下，提醒用户在 Chrome 手动完成验证后继续 | 本轮跳过该篇，标 `待下载` |
| `audit` 出现 blocking | 按 blocking 项逐条修复（先只读确认，不猜） | 不能修的（如缺文件）标 `待下载`，留痕 |
| CSV 列数不对 / BOM+CRLF 丢失 | 从备份恢复，或用 `litdb.py sync` 重写 | 备份坏文件为 `.bak`，报用户 |
| 子目录 <2 篇 / 候选核验不过 | 回缺口分析换候选（层 0 重搜） | 接受缺口，在 `audit` 中如实标注 |
| `sync`/`audit` 计数仍对不上 | 重新读 CSV 重算，核对编号唯一性 | 报告差异明细，等用户确认 |
| 文献查不到 OpenAlex/Crossref/Consensus 记录（working paper 常见） | 用 `anysearch` 全网检索（标题+作者），命中期刊官网/NBER/IZA/SSRN/arXiv 即拿 DOI/卷期/页码 | 仍查不到标「待核实」，先入库留痕，别因为数据库漏索引就放弃 |

## 硬约束与反例（不可协商）

**边界（不可协商）**

- 只收 CSSCI、SSCI、SCI 中的主要/高影响文献；工作论文（NBER/CEPR/大学 WP）与预印本
  （SSRN/arXiv/Research Square）可收——标“工作论文/预印本”级别、注明机构/平台和编号，
  正式发表后更新级别并替换文件；
- 只收全文 PDF；不把 CAJ、HTML、摘要页改后缀当 PDF；
- 不编造文献、DOI、年份、卷期、页码；不确定的字段标“待核实”；
- 不删除任何文件；不覆盖已有条目；需要替换时先备份；
- 不自动上传 GitHub、Zotero 或其他服务；
- 不绕过登录、验证码、付费墙；不自动使用海外镜像；所有外部检索和下载必须用户可见、可干预；
- 现有库只作为只读参考/测试样本，`init` 永远写入用户指定的新根目录。

**反例黑名单（不要做 → 正确做法）**

| 不要做 | 正确做法 |
|---|---|
| 先下载再设计目录 | 目录提案（基于种子文献）、用户确认后再入库 |
| 硬塞进不合适的子目录 | 按「放不进怎么办」处理（拒收 / 改边界 / 加子目录 / 合并） |
| 把“待下载”当“已下载” | 只认 CSV 里填了实际文件名且文件存在的条目 |
| 用 `cnki_batch_download.py` 或另写爬虫 | 走 `cnki-download` 浏览器流程 |
| 把 CAJ 改后缀当 PDF | 文件头 `%PDF-` 才算，改后缀一律失败 |
| 编造 DOI、年份、页码 | 写“待核实” |
| `init` 覆盖现有库 | 已有库走 `grow`；确需覆盖才 `--force`（先备份） |
| 手算计数 | 每次入库后 `sync` + `audit` |
| 目录做到三级 | 坚持两层次 |
