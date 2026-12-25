# 实战经验池（lessons.md）

每次真实使用后追加一行：日期 | 场景 | 踩坑 | 是否已固化为规则。
Darwin 优化前先读本文件——它比 rubric 更精准。

| 日期 | 场景 | 踩坑 | 已固化为规则 |
|---|---|---|---|
| 2026-12-19 | 建库+导入 67 篇 | 先下载再定目录，反复返工 | ✅ SKILL.md 常见错误 #1 |
| 2026-12-22 | litdb grow（Consensus 补 4.2/5.3/3.2） | 暂存文件夹里未命名/重复 PDF 被 rglob 扫进索引（两次） | ✅ review-workflow 硬规则 2 |
| 2026-12-22 | litdb grow | CSV `文件名` 写成“待下载（摘要级…）”触发 FILE_INVALID | ✅ review-workflow 硬规则 3 |
| 2026-12-22 | 综述证据卡 | 先写卡后补文献，引用从摘要级二次升级 | ✅ review-workflow 硬规则 1 |
| 2026-12-22 | 综述引用转换 | 事后把 [编号] 转（作者，年份）链，漏检 `待核实_` 前缀路径 | ✅ review-workflow 硬规则 6 |
| 2026-12-22 | 增量索引 | abstract-only chunk 无 CSV 行导致 doc_id=unknown | ✅ review-workflow 硬规则 4 |
| 2026-12-22 | 证据卡生成 | glm thinking 吃满 max_tokens 致无参考文献行 | ✅ review_pipeline 截断重试（硬规则 7 配套） |
| 2026-12-22 | Darwin E1 干跑 | `<(...)` 进程替换无 .json 后缀，taxonomy 被当 markdown 解析报非法目录名 | ✅ SKILL.md 失败模式表第 2 行 |
| 2026-12-23 | RP 综述 RAG 核验 | 显式 doc_id 过滤叠加自动 doc_hint 交集空；is_header_footer `DOU?\b`+IGNORECASE 丢含 "do " 的正文行 | ✅ citation-audit-pointers 常见坑 |
| 2026-12-23 | 证据指针定位 | `search_for` 对中文块内空格/弯引号/连字符断行/软连字符/脚注上标失败 | ✅ citation-audit-pointers 字符流规范化匹配 |
| 2026-12-23 | PDF 引用可点击 | WPS 不认 GoToR 页码、不跟随 `file://` URI（把 `x.pdf#page=21` 当文件名） | ✅ GoToR 指向单页摘录 |
| 2026-12-23 | LaTeX `\href{...#page=}` | `#` 触发 Illegal parameter number；detokenize/urldef 也不行 | ✅ 一律 PDF 后处理 |
| 2026-12-24 | 证据指针定位 | LLM 挑中方法描述句（“基于此，本文利用…”）不支撑论断实质分句；`page` 与 quote 所在页不一致 | ✅ citation-audit-pointers 阶段 2 人工复核 |
| 2026-12-24 | 可点击引用 | WPS 沙盒应用：外部 GoToR 打开要授权弹窗、URI 不跟随、GoToR 页码不生效 | ✅ 摘录内嵌 RP PDF 末尾 + 文档内 GoTo + Back 链接 |
| 2026-12-25 | litdb.py sync starter-list | 「编号+文件」表更新循环遇空行 break，模板表后无空行但实际生成时 `{{SECTIONS}}` 后接 `\n\n## 填写说明`，表后就是空行 → 永远更新不进去 | ✅ litdb.py cmd_sync 改为「连续 2 个非表行才 break」 |
| 2026-12-25 | root_within_allowed | macOS `/tmp` 是 `/private/tmp` 的 symlink；`Path("/tmp").resolve()` 与 `Path(tempfile.gettempdir()).resolve()` 通常相等，但库若放在 `/var/folders/...`（ tempfile 真实目录）会误拦 | ✅ litdb.py root_within_allowed 同时允许 home、/tmp、tempfile.gettempdir() 三者 resolve 后的路径 |
| 2026-12-25 | ORPHAN_FILE 误报 | 用户手放 PDF 进子目录但未同步 CSV 时，audit 会报 ORPHAN_FILE warning；这是特性不是 bug——提醒用户要么用 `litdb.py add` 入库，要么删除 | ✅ SKILL.md 失败模式表新增一行「孤儿 PDF」 |
| 2026-12-25 | starter-list 模板缺表 | 旧 starter-list.template.md 没有「编号+文件」表，sync 修好也找不到更新目标；模板必须与 schema.md 第 3 节对齐 | ✅ starter-list.template.md 加「下载进度（编号 + 文件）」表 |
| 2026-12-25 | README 第 8 节占位符 | `{{DOWNLOADED}}` 同时用于「篇」和「PDF 文件数」，但 downloaded 含 duplicates 副本，篇数应 = downloaded - duplicates | ✅ README.template.md 拆为 `{{DOWNLOADED}}` / `{{PDF_FILES}}`；cmd_sync 同步 |
| 2026-12-25 | brief 命令设计 | CSV 12 列把「识别策略与数据」合并成一列，但用户要四段简介（主题/数据/识别/结论）；brief 命令用 `_split_ident_data`启发式（先找 `；`/`。`，再找「数据」关键词）拆开 | ✅ litdb.py cmd_brief + _split_ident_data |
| 2026-12-25 | brief --append 幂等 | 同一文献多次跑 brief 会重复追加；加 `## <ID> |` 字符串检测，已存在则 skip | ✅ litdb.py cmd_brief append 分支 |
| 2026-12-25 | citation-audit-pointers 升级一等公民 | 文件原本 untracked；SKILL.md 路由节+阶段节已接但缺「一等公民」声明；regression 加 5 项校验（4 阶段/GoToR/WPS/路由/声明） | ✅ SKILL.md + regression.py step_12 |
| 2026-12-25 | Dorn et al. 2026 入库 | 只查 NBER 官网 → 404；IZA DP 19192 在 OpenAlex/Crossref/Consensus 都不索引；任何 working paper（NBER/IZA/CEPR/arXiv/SSRN）都可能不在主流库 | ✅ SKILL.md/maintenance.md 层 1 核验优先级加 anysearch 兜底；失败模式表加「查不到不放弃」行 |
| 2026-12-25 | 入库时机 | 原 skill 暗示先分类后下载；IZA DP 案例证明 working paper 入目录前元数据常未知 | ✅ SKILL.md/maintenance.md 明确「先下载 PDF → 填 CSV → 最后定子目录」 |
| 2026-12-25 | readnote 命令设计 | litdb.py 是纯标准库 CLI，不能自己做批判性阅读；readnote 子命令只产出模板（元数据自动填 + 页边密码/ROF/SPL/CPL/GAP/POC/RFW/RAT 占位），由 Agent 读 PDF 后补全 | ✅ litdb.py cmd_readnote + _split_ident_data 复用 |
| 2026-12-25 | readnote --fill env 变量名 | 误用 ANTHROPIC_AUTH_TOKEN；实际环境变量是 ANTHROPIC_API_KEY（与 review_pipeline.py NaiveClient 一致） | ✅ _llm_chat 同时接受 ANTHROPIC_API_KEY / ANTHROPIC_AUTH_TOKEN |
| 2026-12-25 | readnote --fill 伪 PDF | regression 用 b"%PDF-1.4\n"+0 伪 PDF，pypdf 可能抽不出文本；--fill 检测到空文本时 auto-skip | ✅ regression.py step_10_readnote 加 skip 分支 |
| 2026-12-25 | RCOS 表幂等追加 | readnote --rcos 重复跑会重复追加行；加 ID 字符串检测，已含则 skip | ✅ litdb.py cmd_readnote --rcos 分支 |

## 迭代节奏（固化为长期习惯）

1. **每次实战复盘后**：把踩坑追加到本文件；能变成规则的立刻改 SKILL.md / review-workflow.md。
2. **每季度或每次大改后**：跑一轮 darwin-skill（`优化 litdb-builder`）做结构体检；
   优化前先读本文件；不可协商项写进优化指令。
3. **Darwin 收尾**：paired 多数决 keep/revert；review_check.py 对已有综述必须仍 PASS。
