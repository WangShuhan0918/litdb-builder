# 文献综述工作流（lit-review-rag）

本规范把"基于本地文献库写一篇可溯源综述"固化为可重复流程。它复用 litdb-builder 的
CSV/审计/边界规则，复用 RAG（`rag-<topic>/src/`）的检索与生成能力。

前置条件：

1. 一个已通过 `litdb.py audit`（0 blocking）的文献库（CSV + PDF 目录树）；
2. 一个已建索引的 RAG 项目（`src/store.py` 的 `load_index` 可用），索引与 CSV 同步；
3. 环境变量 `ANTHROPIC_BASE_URL` + `ANTHROPIC_AUTH_TOKEN` 已设置（生成与审计用）。

## 硬规则（每条都来自实际踩坑）

1. **顺序不可交换**：覆盖审计 → 补文献 → 全部入库索引完毕 → 才开始生成证据卡。
   证据卡的引用精度取决于索引时机；先写后补会导致摘要级引用二次升级。
2. **暂存文件夹不进索引扫描**：新 PDF 先"移动到正式子目录 + CSV 回填 + sync + audit"，
   再跑增量索引。`rglob('*.pdf')` 会把未命名/重复文件扫进来（实际发生过：同一篇论文
   以未命名副本两次混入索引）。
3. **`文件名` 字段只允许 `待下载` 或真实文件名**：不要写"待下载（摘要级…）"之类的描述
   文字，`litdb.py audit` 会报 FILE_INVALID。摘要级状态记在 `备注`。
4. **无全文的候选也要同步建 CSV 行**：用 Consensus 摘要建 `ABSTRACT_ONLY_*.pdf` 假名
   chunk 时，CSV 行必须同时创建（文件名=`待下载`），否则索引里 doc_id=unknown。
5. **拒答是特性不是缺陷**：RAG 证据卡说"未找到"时保留该结论，它标记库内证据边界，
   是综述"研究空白"的素材；不得为凑引用而硬编。
6. **引用在写作时就是（作者，年份）链接**，不做事后转换。转换 67 处的教训是容易漏检
   非标准路径（如 `待核实_` 前缀文件名）。
7. **每篇新源入库后必须做 1–2 问检索验证**；中文概括查询对英文摘要 chunk 召回弱，
   验证时用原文关键词。
8. **证据卡一律 JSONL，禁止整文件 JSON 数组**：`review_pipeline.py` 直接产出 JSONL
   （每卡一行、带 `section`/`refs`/`citation_precision`），不再有旧格式可迁移。
   旧 JSON 数组卡一旦存在，先用一次性脚本转 JSONL（标 `legacy_format: true`）再并入。

## 流程

### Phase 1 定题与框架

- 读 `README_文献索引.csv` + 目录树，按子目录和主题词筛出候选论文池；
- 向用户提出候选骨架（**理论框架在前，文献综述在后**），等待确认；
- 输出：骨架 + 每节对应的子目录/编号清单。

### Phase 2 覆盖审计（写作前强制）

- 按节列出 doc_ids，标记"在库/已下载/缺失"；
- 主题空白检查：对每个计划的论证主题，用 3–5 个关键词扫 CSV（标题+机制列），
  库内 0 篇的主题即空白；
- 输出缺口表。**有空白 → Phase 3；无空白 → Phase 4。**

### Phase 3 补文献（仅当有缺口）

- `litdb.py discover`（Consensus MCP，研究问题式检索）→ 候选池；
- OpenAlex 层 1 核验（标题匹配 + DOI + OA location）；
- OA 副本脚本下载（出版商 403 则停止，转手动清单——不绕过任何访问控制）；
- 无权限的输出 DOI 清单交用户手动下载到 `下载暂存_*/`；
- 入库纪律（见硬规则 2/3/4）：移动+改名 → CSV 回填 → `sync` → `audit`；
- 无全文候选：用 Consensus 摘要建 `ABSTRACT_ONLY_<year>_<auth>_<venue>.pdf` 假名 chunk
  （`section="摘要（Consensus）"`，CSV 同步行，`文件名=待下载`）；
- 增量索引 `update_index` → 每篇 1–2 问检索验证（用原文关键词）。

### Phase 4 证据卡

```bash
python3 review_pipeline.py \
  --rag-root ~/Documents/rag-<topic> \
  --queries queries.json \
  --outdir evals/review_cards_<主题>.jsonl
```

- `queries.json`：`[{"tag":"A1","section":"3.1","question":"..."}]`，由骨架生成或人工给；
- 每卡：检索 top-6（过滤 Zotero/二手笔记 chunk）→ 生成 → `audit_answer` → 落盘一行 JSONL；
- **每卡即写盘，支持 `--offset` 续跑**；卡片慢（thinking 模型）可分批跑；
- 每卡输出直接使用（作者，年份）+ PDF 相对路径（见硬规则 6）；
- audit<1.0 的卡人工复核，合规拒答保留。

### Phase 5 理论追溯（对话式）

- 与用户协作确定理论脉络（通常 3–4 支）；
- 每支脉络用 RAG 查"核心概念+机制"，理论卡与证据卡同格式落盘；
- 用户纠偏（如"理论在前"）即时反映到骨架。

### Phase 6 写作

写法层转入 `~/.claude/skills/lit-review-weave/SKILL.md`（litdb-builder 只管原料，不管写法）。
交接顺序：brief 四段简介 → readnote RCOS 行 → lit-review-weave 三件套交付。

litdb-builder 产出（原料，已就绪）：

- `文献简介.md`：每篇 brief（主题 / 数据 / 识别 / 结论）；
- `阅读笔记/<ID>_笔记.md`：每篇 readnote（RCOS 行 + POC 清单 + RAT 草稿 + 三问）；
- `RCOS_表.md`：跨篇并排表（ROF/SPL/CPL/GAP/POC/RFW/RAT/主题词/定位）。

lit-review-weave 产出（写法，需交给它）：

- 综述全节文本（一石一柱 + 四拍 + 声音斜坡）；
- 论证拆解表（`assets/argument-map.md`）；
- 审计报告（十三项审计门 Pass/Fail + 声音占比核算）。

litdb-builder 侧保留的约束：

- 引用直接嵌入（作者，年份）链接：`[（作者，年份）](库内 PDF 绝对路径)`；
- 摘要级引用链接 DOI 并带 `摘要†` 标记；
- 对比性段落标注"对话结果"，明确两支证据的调和条件；
- 写完仍跑 `review_check.py` 0 broken 才交付。

### Phase 7 质检（交付前强制）

- **链接校验**：正则提取全部文件链接，0 broken 才交付；
- **编号残留检查**：`re.findall(r'\[\d{2}-\d{2}\]', text)` 必须为空；
- **† 一致性**：`†` 只允许出现在摘要级文献上；
- claim-level 抽检：复用 `evaluate_gold.py` 的 judge 对 5–10 个关键段落跑审计；
- 终检：`litdb.py sync` + `litdb.py audit`。

## 产出物

- 综述 `综述_<主题>.md`（理论框架 → 文献对话 → 研究切口 → 结论）；
- 证据卡 `evals/review_cards_<主题>.jsonl`（每卡带审计分数）；
- 更新后的 CSV/索引状态、`GROWTH.md` 日志。
