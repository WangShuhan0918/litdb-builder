# litdb-builder 编排与路由

> v2 新增。本文件定义 litdb-builder 与其他 skill 的边界 + 路由表，让 litdb 成为唯一入口。

## 1. skill 边界总览

| skill | 职责 | 输入 | 输出 | 与 litdb 的关系 |
|---|---|---|---|---|
| `litdb-builder` | 文献库 orchestrator + 原料层（CSV/候选池/RCOS） | 主题 / CSV | 候选池.json / RCOS_表.md / 文献简介.md | **本 skill** |
| `read2review` | 精读 + 页边密码 + RCOS 行 + 综述提纲 | litdb readnote 输出 | 阅读笔记.md + RCOS 行 + POC/RAT | litdb readnote 调起 |
| `lit-review-weave` | 综述写法层（四拍 + 声音斜坡 + 反检验） | litdb 证据卡 + 提纲 | 综述文本 + 拆解表 + 审计报告 | litdb review --weave 调起 |
| `citation-audit-pointers` | 引用核验 + 证据指针 + 可点击 PDF | 综述 + RP | 证据指针表 + GoToR 链接 | litdb cite-audit 调起 |
| `lit-analyst` | 15 维深度分析 + 知识图谱 + 跨篇比较 | litdb CSV + 可选 PDF | 分析报告（不入 CSV） | litdb analyze 调起 |
| `citation-management` | BibTeX 生成 | litdb add 时调用 | .bib 文件 | litdb add --bib 调起 |
| `check-ref` | 文献真实性审计 | 层 1 核验候选 | 真实性审计报告 | litdb layer1-verify 调起 |
| `anysearch` | 全网检索（英文+中文） | 关键词 | 元数据 + PDF 链接 | litdb discover 默认入口 |
| `cnki-search` / `cnki-advanced-search` | CNKI 检索 + 高级筛选 | 中文关键词 | 候选列表 | anysearch 找不到时 fallback |
| `cnki-download` | CNKI PDF 下载 | 中文候选 | PDF | litdb download 调起 |
| `lit-review` / `literature-review` | **deprecated** | — | — | 全部路由到 lit-review-weave |

## 2. 路由表

### 2.1 litdb 内部路由（按子命令）

| 子命令 | 调起的 skill | 调用深度 |
|---|---|---|
| `litdb init` | 无（纯本地） | — |
| `litdb discover` | anysearch（默认） + consensus/undermind/openalex/cnki（可选） | 浅调用 |
| `litdb add` | citation-management（--bib） | 浅调用 |
| `litdb sync` | 无（纯本地） | — |
| `litdb audit` | 无（纯本地） | — |
| `litdb grow --auto` | discover + add 循环 | 中调用 |
| `litdb brief` | 无（读 CSV + 可选 PDF） | — |
| `litdb readnote` | read2review-reading | **深调用**（页边密码 + RCOS 行 + POC/RAT） |
| `litdb review --index-only` | 现有 RAG 索引 | 中调用 |
| `litdb review --query` | 现有 RAG 索引 | 中调用 |
| `litdb review --cards` | review_pipeline.py | 中调用 |
| `litdb review --weave` | lit-review-weave | **深调用**（四拍 + 声音斜坡 + 反检验） |
| `litdb review --continue` | 状态文件恢复 | — |
| `litdb cite-audit` | citation-audit-pointers + citation-management | **闭环调用** |
| `litdb analyze` | lit-analyst | **深调用**（15 维 + 知识图谱） |
| `litdb index` | 现有 RAG 索引（src/store.py） | 中调用（--incremental / --verify） |
| `litdb ask` | 按路由表动态选择 | — |
| `litdb doctor` | 无（列出边界） | — |

### 2.2 用户自然语言路由（`litdb ask` 内部规则）

| 用户输入模式 | 路由 |
|---|---|
| 「想研究 X」「研究 X 的影响」 | litdb discover → layer1 verify → download → add |
| 「建一个新库」「初始化」 | litdb init |
| 「找文献」「候选」「补文献」「缺 X」 | litdb discover |
| 「下载」「PDF」「入库」 | litdb add + cnki-download |
| 「审计」「检查」 | litdb audit |
| 「继续」「接着」「未完成」 | litdb review --continue |
| 「综述」「写综述」「文献综述」 | litdb review |
| 「引用核验」「GoToR」「跳原文」 | litdb cite-audit |
| 「分析」「15 维」「知识图谱」「批判」 | litdb analyze |
| 「体检」「边界」「不知道做什么」 | litdb doctor |
| 含英文/术语（DOI/SSCI/CSSCI/SCI/CNKI） | litdb discover（fallback） |

## 3. 跨 skill 调用深度（v2 新增）

设计目标：litdb 作为 orchestrator，每个被调 skill 都跑在「深调用」层级——不是走个过场，而是把 skill 的核心能力全部发挥。

| 调用层级 | 示例 | 能力发挥 |
|---|---|---|
| 浅调用 | litdb discover 调 consensus MCP 检索 | 只用检索功能 |
| 中调用 | litdb readnote 调 read2review-reading 逐节读 | 用到页边密码 + RCOS 行生成 |
| 深调用 | litdb review --weave 调 lit-review-weave 四拍写作 | 用到声音斜坡 + 反检验 + 拆解表 |
| 闭环调用 | litdb cite-audit 调 citation-management + check-ref | 用到 BibTeX 生成 + 真实性核验 |

## 4. deprecated 技能

| skill | 状态 | 处理 |
|---|---|---|
| `lit-review` | deprecated v2 | 保留 SKILL.md，顶部加「see also litdb-builder」反向声明 + 路由到 lit-review-weave |
| `literature-review` | deprecated v2 | 同上 |
| `litdb-builder/scripts/litdb.py` 里的 review 子命令（旧） | 可删除 | v2 用 `litdb review` 子命令取代 |

## 5. 状态文件 `状态.json` 升级（v2）

```json
{
  "schema_version": "1.1",
  "session_cursor": {
    "last_command": "readnote --rcos",
    "last_output_artifact": "RCOS_表.md",
    "next_suggested": "litdb review --phase=6",
    "status": "未完成",
    "interrupted_by_user": false
  },
  "lessons": [
    {"date": "2026-12-25", "scene": "...", "pitfall": "...", "rule": "..."}
  ],
  "skill_boundary_audit": {
    "litdb": ["library CRUD", "audit", "growth"],
    "read2review": ["reading", "RCOS", "review outline"],
    "lit-review-weave": ["writing method"],
    "citation-audit": ["pointer verification"],
    "lit-analyst": ["15-dim deep analysis"]
  },
  "rag_index_version": "2026-12-26T00:00:00"
}
```

**隐私**：所有字段写本地，默认不联网、不上传。跨 machine 同步用 `litdb sync` 手动触发。

**自动续跑触发条件**：仅当上一轮 `session_cursor.status = "未完成"` 时，下一个 session 启动才自动建议续跑。

## 6. 中文文献发现双轨（v2）

| 场景 | 入口 | fallback |
|---|---|---|
| 任意语言，默认发现 | `anysearch` `--tag academic` + `--language zh-CN`（或 `en`） | — |
| 需要 CNKI 高级筛选（指定期刊/年份区间/基金/收录期刊） | `cnki-advanced-search` | — |
| 中文 PDF 下载 | `cnki-download` | — |
| 英文 OA PDF 下载 | OA 副本脚本（待沉淀） | — |

理由：anysearch academic 域覆盖 OpenAlex/Crossref/Semantic Scholar/arXiv 等主流索引；CNKI 高级筛选（期刊/基金/年份区间）anysearch 暂不支持，保留 CNKI 作为 fallback。

## 7. 综述写作 RAG 闭环（v2 新增，批注 3 回应）

> 批注回应：「索引 ≠ 检索 ≠ 证据卡 ≠ 写作。缺任何一条链路都走不通。」
> **修改**：review-workflow 的 4 个 phase 映射到 4 个 litdb review 子命令，各司其职。

| review 子命令 | 对应 review-workflow phase | 输入 | 输出 | 谁用 |
|---|---|---|---|---|
| `litdb review --index-only` | Phase 3 末尾「增量索引 update_index」 | litdb CSV + PDF | 索引 version 写入 `状态.json` | 每次新加文献后跑 |
| `litdb review --query '...'` | RAG 单问检索（阶段 1） | 自然语言问题 | top-k + 摘要 + 证据指针 | 写综述前探索 |
| `litdb review --cards` | Phase 4 证据卡 pipeline | 索引 + 综述提纲 | `证据卡.jsonl` | 综述写作阶段 |
| `litdb review --weave` | Phase 6 写作 | 证据卡 + 提纲 | `综述_<主题>.md` | 综述成文 |

**4 条各司其职**：索引 ≠ 检索 ≠ 证据卡 ≠ 写作。缺任何一条链路都走不通。

详细流程见 `references/review-workflow.md`（v2 不重写，只加路由声明）。

## 8. 文献库意义（v2 补）

不建库 = 综述写作退回到手动翻 PDF，效率降一个数量级：

| 场景 | 有索引 | 无索引 |
|---|---|---|
| 写综述时检索某主张的证据 | 秒级返回 top-k + 证据指针 | 手动翻 PDF，20 min/篇 |
| 增删一篇文献后检索 | 秒级增量更新 | 全量重建，O(n) |
| 跨篇 RCOS 并排 | 索引 + RCOS 表，10 min | 手动对齐，小时级 |
| 引用核验 | GoToR 链接，1 click | 手动翻 PDF 找页码，易错 |
