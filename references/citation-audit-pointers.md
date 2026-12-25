# 引用核验、句子级证据指针与可点击 PDF 引用（RAG）

把一份**已成稿的综述/开题报告/论文**（LaTeX → PDF）逐条对回本地文献库，并把每条论断定位到 PDF 里的具体句子。
与 `review-workflow.md` 的区别：那边是从零写综述；这边是**审计并修订已有文稿**（原稿不动，产出 v2），
并把引用做成「点引用 → 跳原句高亮」。

前置条件：

1. 已通过 `litdb.py audit` 的文献库（CSV + PDF 目录树）；
2. 一个已建索引的 RAG 项目（`~/Documents/rag-<topic>/`，`src/store.py` 可用）；
3. 环境变量 `ANTHROPIC_BASE_URL` + `ANTHROPIC_AUTH_TOKEN`（LLM 抽取/审计用）；
4. 工作目录建议 `~/Projects/<repo>/plans/<task>/`，存放脚本与中间产物。

## 流程

### 阶段 0 抽取引用点（claims）

- 解析 tex：找出每个带引用的论断句（`sentence`）、每个 `\cite{key}` 对应的（作者，年份）与库内 `doc_id`
  （by 文献库 CSV 的「第一作者 + 年份」匹配）。
- 产出 `claims.json`：`{claim_id, section, sentence, citations:[{author, year, doc_id, ...}]}`。
- **不覆盖原稿**：修改写到 `*_v2.tex`；原稿保留。

### 阶段 1 引用核验与修订（RAG 对照）

1. 对每个引用点，用**限定 doc 的 RAG 检索**（`filters={"doc_id": ...}`）+ 摘要/全文核对：
   被引文献是否真的支持这个论断（不是只出现在正文里）；标注 支持 / 部分支持 / 不支持 / 无全文。
2. 输出`引用映射.md`（论断 ↔ 引用 ↔ 库内 doc / 状态）、`引用核验报告.md`、`增补文献.md`。
3. 修订：措辞不准确处修正、引用错位处改引/补引；缺口按 `review-workflow.md` 的 Phase 3 补库
   （新 PDF 入库 → CSV 回填 → `sync` → `audit` → 增量索引）。
4. 产出 `修改说明.md`：逐处列出正文改动、书目增删。
5. 需要 LLM 复核的证据卡可按 `review-workflow.md` Phase 4 落到 `*.jsonl`。

### 阶段 2 句子级证据指针（locate → 校验）

对每个 located 引用点，在 PDF 中找到**逐字支撑句**，写 `证据指针.jsonl`（每引用点一行）：

- 字段：`claim_id, section, line, claim, citation, author, year, doc_id, pdf_path, status, page, quotes:[{page, quote, char_span, sim}]`。
- 定位管道：doc 限定检索 → chunk 对齐全文句子 → bge-m3 相似度排序 → LLM 挑 1–4 句并逐字引用 →
  **规范化后在 PDF 页文本逐字校验**（不符即丢弃）；claim 含小数时追加数字覆盖检查；无结果用分句重查（`--retry`）。
- 状态：`located` / `no_fulltext`（库外或待下载）/ `no_text`（扫描件或仅封面）/ `no_match`。
  未 located 的引用**不加链接**，如实列报。
- 产出 `证据指针.{jsonl,md,html}` + `证据指针_校验.json`：独立于生成过程再校验全部 quote，
  **失配 0 才交付**。HTML 中的引用可点 `file://…pdf#page=N`。
- 复核：quote 里可能混入标题/脚注（如 `…detect.28 8 Conclusion …`）；清洗 `quotes[].quote` 后重跑校验即可。
- **人工复核必须做（locate 的盲点）**：LLM 定位偏爱摘要/方法句（如「本文利用…构建双重差分模型识别影响」），
  这类句**不支撑论断的实质分句**。逐条对「部分支持」的记录检查：该引用自己的分句是否被逐字覆盖
  （多引用句只核对该文献对应部分）。缺的要点到 PDF 里找结论/摘要/结果句补上，删掉纯方法句；
  并核对 `page` 字段 == 主 quote 所在页（曾出现 quote 在 p1 而 `page=2`，导致点击打开无高亮的页）。
  例：He & Li (2026) 原只引方法句，应补「常规职业收缩明显大于非常规职业」「集中于常规认知与
  信息分析与处理型非常规认知职业」「任务效率提升和新任务创造」逐字句。

### 阶段 3 可点击 PDF 引用（pdf-links）

在 v2 PDF 的正文页（如 Introduction 到 Proposed Method 之间的页）给每个 located 引用实例加链接注释：

1. **高亮副本**（原库 PDF 只读不动）：对每篇被引文献，在其 PDF 的**全部** located quote 所在页加黄色
   Highlight（`annot.set_colors(stroke=(1,1,0))`；`annot.set_info(content="[RP <claim_id>] <claim 前 180 字>")`），
   另存 `~/raglit_pointers/<doc_id>.pdf`。库中原有的用户高亮会一并保留。
   - 句子 → 矩形：不要依赖 `page.search_for`（中文块内空格、弯引号/破折号、连字符断行、软连字符 U+00AD、
     脚注上标会失败）。用**字符流规范化匹配**：`page.get_text("rawdict")` 取每个字符 bbox 与 line_id →
     规范化（连字、引号/破折号归一、去软连字符、行末 hyphen 连接、换行插空格、CJK 邻接不插空格、
     句号后的上标数字脚注跳过）→ 有空格/无空格两路查找 → 最长前缀兜底（≥20 字符）→ 按行合并 bbox 成 rects。
   - 先取 `pg = d[pno]` 再 `annot = pg.add_highlight_annot(rects)` 并 set_colors（否则报 annot 未绑定页）。
2. **单页摘录**：每个（doc, page）对，从高亮副本抽该页到 `~/raglit_pointers/pages/<doc_id>_p<N>.pdf`
   （`out.insert_pdf(src, from_page=p-1, to_page=p-1)`，会带上注释）。
3. **内嵌证据附录（当前方案）**：把全部单页摘录 `insert_pdf` 追加到 RP PDF 末尾（本任务 47 页，14→61 页）。
   `pdf_links_state.json` 记 `base_pages` + 附录页映射；重跑时先 `delete_pages(base_pages, page_count-1)`
   删旧附录再重建（幂等）。
4. **链接注释**：在正文页用「阅读顺序 cursor」匹配引用串（`(Author, Year)` 或 `Author (Year)`；跨行引用
   按行拆多个 rect；找不到回退为作者 + 年份矩形），插入**文档内 GoTo**：
   `{"kind": LINK_GOTO, "from": rect, "page": <附录页索引>, "to": Point(0,0), "zoom": 0}`；
   `xref_set_key(xref,"Border","[0 0 0]")` 隐形，`xref_set_key(xref,"NM","(RP-POINTER)")` 标记（便于清理）。
   每个附录页右上角插 `Back to RP p.N` 文字 + GoTo 链接回引用页（NM `RP-POINTER-BACK`；同一摘录被多个来源页引用则每个来源页一行、落点 `to=Point(0, y0-50)` 靠近引用行）。
   注意：`insert_link` 新插入的注释在内存中可能无 xref，`xref_set_key` 设不上 Border/NM；先保存→重开→给附录页 GOTO 回链补 Border/NM→再保存替换（本任务实测必须两步）。
   保存用整文件另存（`garbage=3, deflate=True`）后 `replace`（增删页后不要 incremental）。
5. **重编译后必须重跑** `pdf-links`（链接/附录都在 PDF 里，tex 不含）。

#### 为什么是内嵌附录（不要走回头路）

- macOS 默认 PDF 应用常是 WPS（`com.kingsoft.wpsoffice.mac.edu`，**app-sandbox**）。外部打开全被堵死：
  WPS 不认 GoToR 的页码目的地（整篇只开第 1 页）；不跟随 `file://` URI（把 `02-28.pdf#page=28` 当文件名）；
  GoToR 指外部单页摘录能打开，但沙盒会要求**用户授权**（点一次弹一次）。
- 文档内 GoTo 不打开任何外部文件 → 无授权弹窗，WPS 正常跳页。代价是 RP PDF 页数增加（本任务 14→61）。
- 方案演进（均已废弃）：GoToR 指整篇（只开不跳）→ URI `#page=N`（WPS 报错）→ URI 无片段（不跟随）
  → GoToR 指外部单页摘录（沙盒要授权）→ 内嵌附录 + 内部 GoTo（当前）。
- LaTeX 侧不要试图 `\href{...#page=}`：`#` 触发 `Illegal parameter number in definition of \Hy@tempa`；
  `\detokenize`/`\urldef` 也不行。一律 PDF 后处理。
- MuPDF 保存副本时会打印 `format error: cannot find object in xref` 警告（原库 PDF 的 xref 瑕疵），
  只要页数与文本核对一致即可忽略。

### 阶段 4 批注内中英对照（translate）

- 新阶段 `translate`：对 located/weak 的每条唯一 claim 句（英→中）与每条唯一 quote（CJK≥5 字判为中文→译英，否则英→中）
  调用与 locate 同一个 LLM（`NaiveClient._post`，`thinking: disabled`，8 条/批，JSON `{"translations":[{"id":i,"text":...}]}`，
  失败逐条重试）；提示要求学术术语一致（task/routine occupation/task efficiency/new-task creation…）、数字与专名原样保留。
- 缓存 `译文.jsonl`：`{kind:"claim"|"quote", text, translation, src_lang, dst_lang, model, ts}`，按 `(kind,text)` 去重、幂等；
  `--force` 重译、`--limit N` 抽样。146 条（29 claim + 117 quote）实测 0 失败、0 空。
- `pdf-links` 组装高亮批注 content（多行、UTF-16 由 MuPDF 处理）：
  `[RP <claim_id>]` / `论断原文：<claim>` / `论断译文：<zh>` / `证据原文：<quote>` / `证据译文：<译>`；
  缺译文时写“（未翻译）”并在输出里报 missing 数。批注不参与排版，页数/链接数/高亮数不变。
- 重建顺序：`translate` → `pdf-links`（改了 quote 文本或重跑 locate 后要重跑 translate；只重跑 pdf-links 会沿用旧缓存）。

## 校验清单（交付前）

1. 独立校验：全部 quote 逐字核对 **0 失配**（`证据指针_校验.json`）。
2. 副本：每篇副本的高亮注释数 == 该 doc 的 located quote 数（只数 `info['content'].startswith('[RP ')` 的，
   区分用户自有高亮）；页数与源 PDF 一致、文本一致。
3. 摘录：数量 == 不同的 (doc,page) 对数，每份 1 页、含 `[RP` 高亮、文本非空。
4. RP PDF：原 base_pages 页文字不变；附录页数 == 不同 (doc,page) 对数；正文链接均为内嵌 GOTO（target>=base_pages，NM=RP-POINTER），附录页各 1 个返回链接（NM=RP-POINTER-BACK），`Border [0 0 0]`，无重复。
5. 端到端：在实际查看器里点一处引用确认可打开并看到高亮（WPS 可用
   `open -a wpsoffice <excerpt>` + `osascript … process "wpsoffice" … name of window` 确认；
   无头 Chrome 不渲染 PDF viewer；chrome-devtools MCP 常被旧 MCP Chrome profile 占住）。

## 常见坑（RAG 项目侧）

- `retriever.py`：显式 `filters={"doc_id": ...}` 时不要再叠加自动 doc_hint（交集会空）。
- `parser.py` `is_header_footer`：`DOU?\b` + IGNORECASE 会把含小写 "do " 的正文行整行丢掉 → 用 `DOI\b`。
  **已有索引 chunks 可能仍是带 bug 过滤器建的**，彻底修复需全量重索引。
- 某些 PDF 的 RAG 索引只有 JSTOR 封面（`parse_sections` 把 REFERENCES 当目录截断）→ 该文献走全文相似度回退。
- 依赖：bge-m3 在 `models/bge-m3/`；`embeddings.py` 优先 `BGE_MODEL_DIR`。

## 产出物

- `claims.json`、`证据指针.{jsonl,md,html}`、`证据指针_校验.json`、`引用映射.md`、`引用核验报告.md`、
  `增补文献.md`、`修改说明.md`（均在 `plans/<task>/`）；
- `*_v2.tex/.pdf`（修订稿，原稿不动）；
- `~/raglit_pointers/<doc_id>.pdf`（完整高亮副本）、`~/raglit_pointers/pages/<doc_id>_p<N>.pdf`（单页摘录，附录源）、`pdf_links_state.json`（base_pages/附录映射）、`译文.jsonl`（claim/quote 译文缓存）；
- 可选：`GROWTH.md` 追记（补库 + 索引变更）。
