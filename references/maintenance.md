# 增量生长、下载集成与审计

## 1. 增长循环

```text
读取状态
  → validate
  → 缺口分析
  → 候选 5–10 篇
  → 核验元数据
  → 下载 PDF
  → 校验文件
  → 移动/重命名
  → CSV 回填
  → sync
  → 写 growth log
  → audit
```

每次只做一小批，不要一次性加几十篇。每篇完成后立即回填 CSV，避免中途失败后无法续跑。

## 2. 读取状态

先读：

- `数据库状态.json`
- `README_文献索引.csv`
- `README.md` 第 8 节
- `下载清单_Starter_List.md`

不要使用旧的 `cnki_download_state.json`、`failures/` 或旧脚本日志作为进度依据。以 CSV 的 `文件名` 和目标子目录的实际文件为准。

## 3. 缺口分析

按优先级：

1. 子目录 <2 篇；
2. `待下载` 条目尚未补 PDF；
3. 有文件但 CSV 未回填；
4. `DOI 待核实` 数量；
5. 重复编号、重复 DOI、题名+年份重复；
6. 文件与 CSV 文件名不一致；
7. README 计数与 CSV 不一致；
8. Starter List 中仍写“待下载”的条目。

输出一个缺口表：

| 优先级 | 子目录/条目 | 问题 | 建议动作 |
|---|---|---|---|
| P0 | `2.3` | 只有 1 篇 | 补 1–2 篇收入分配文献 |
| P0 | `06-01` | 待下载 | 核验后下载 PDF |
| P1 | `08-02` | DOI 待核实 | 回原刊/OpenAlex 补 DOI |

## 4. 候选论文来源

候选发现分两层：**广泛检索层**（层 0，负责撒网）和**核验层**（层 1，负责确认）。广泛检索层的输出只是候选池，永远不直接进 CSV。

### 层 0：广泛检索层

按候选类型选工具，`discover` 子命令负责落盘候选池：

| 工具 | 适用 | 特点 |
|---|---|---|
| **Consensus**（MCP/API） | 英文 SSCI/SCI，研究问题式检索 | 返回每篇发现+研究细节（样本/方法），带共识判定；预筛效率高 |
| **Undermind**（MCP/API/网页） | 交叉领域、机制梳理型深选题 | 多轮迭代检索，产出结构化报告；慢、贵，一次一个问题，只在常规检索补不满时用 |
| OpenAlex / Crossref | 关键词检索、元数据权威来源 | 保留，作为层 0 对照源 + 层 1 核验主力 |
| CNKI/CSSCI | 中文文献 | 保留；Consensus 对中文覆盖弱，中文目录必须走 CNKI |

规则：

- 研究问题式检索（"what is the effect of X on Y"）优先于关键词检索，可捞到标题不含关键词的论文；
- 广泛检索一次可撒 10–20 个候选，但进入核验-下载的批量仍是 5–10 篇；
- Consensus/Undermind 返回的元数据（卷期、页码、DOI）偶尔不准，只当线索；
- 把它们的报告/综述输出写进 RAG 索引是禁止的——索引只能来自论文 PDF。

### 层 0 → 层 1 之间的候选池预筛

进入核验前，按以下条件过滤候选池，留 5–10 篇：

1. 贴合子目录边界（include/exclude 明确）；
2. 期刊级别达标：CSSCI/SSCI/SCI；**工作论文（NBER/CEPR/大学 WP）与预印本（SSRN/arXiv/Research Square）可收**，级别标 `工作论文`/`预印本`，备注注明机构/平台与编号（如 `NBER WP 35353`），正式发表后升级并替换文件；
3. 研究细节质量（有可核验的样本、方法、发现，而不是纯观点文）；
4. 共识信号：被多篇确认的方向优先；孤证标“待核实”，不占本批名额；
5. 与现有库无重复（题名+年份、DOI）。

### 层 1：核验层

优先级：

1. **anysearch 全网检索**（元数据未知时首选）：输入标题/作者/关键词，命中期刊官网、NBER/IZA/CEPR/SSRN、arXiv、Google Scholar 等，直接拿 DOI/卷期/页码；
2. CNKI/CSSCI 原刊记录（中文文献优先）；
3. OpenAlex / Crossref（DOI、作者、年份、期刊、卷期、页码）；
4. 期刊 OA 页面、作者主页、机构仓储；
5. 综述/教科书/Consensus/Undermind 报告只作线索，不直接作为入库论文。

**入目录时机**：先下载 PDF，再填 CSV 元数据，最后才定子目录——不要先分类后找文献。working paper（NBER/IZA/CEPR/arXiv/SSRN）常不在 OpenAlex/Crossref 全索引，anysearch 是兜底通道。

核验字段：

- 标题（原文）；
- 作者（完整作者列表）；
- 年份；
- 期刊；
- 卷期、页码；
- DOI；
- 摘要关键词。

至少两条来源交叉确认。只有一条来源时，标“待核实”。

### `discover` 子命令

```bash
python3 litdb.py discover \
  --root "<库根目录>" \
  --subdir "4.2_户籍、教育与劳动力流动" \
  --question "hukou and rural-urban migrant labor market outcomes" \
  --source consensus | openalex | manual \
  --output "<库根目录>/候选池.json"
```

候选池 JSON 结构：

```json
[
  {
    "title": "...",
    "authors": "...",
    "year": "2025",
    "venue": "...",
    "doi": "...",
    "source": "consensus",
    "finding_summary": "一句话研究发现",
    "study_details": "样本/方法要点",
    "consensus_signal": "多文确认 | 孤证 | 无信号",
    "prescreen": {"subdir_fit": true, "journal_level": "SSCI", "quality": "高"},
    "verify_status": "待核验"
  }
]
```

下一轮 grow 从 `候选池.json` 读取，逐条走层 1 核验；核验通过的进下载流程，未通过的把 `verify_status` 改为“不收（理由）”，留痕不删除。

**层 1 兜底**：working paper（NBER/IZA/CEPR/arXiv/SSRN）常不在 OpenAlex/Crossref 全索引，Consensus 也可能漏收。此时用 `anysearch` 全网检索（标题 + 作者 + 关键词），命中期刊官网 / arXiv / SSRN / 作者主页后直接拿 DOI/卷期/页码；仍查不到才标「待核实」。**不要因为数据库查不到就放弃入库**。

## 5. 下载集成

### 复用 `cnki-download`

不要另写爬虫，不要用旧的 `cnki_batch_download.py`。按 `cnki-download` 的流程：

1. 确认论文身份和用户下载请求；
2. 默认 PDF；不静默回退 CAJ；
3. 优先详情页明确标注的 **PDF下载**；
4. 不要用结果列表里不标格式的“下载”；
5. 不要重建文件端点、改 URL 参数、重放 cookies、换代理或购买访问；
6. 下载后校验：`%PDF-` 头、`file` 报 PDF、大小 >50KB、页数与卷期页码一致；
7. 建议在浏览器打开首页截图核验标题、作者、期刊、DOI；
8. 移动到 `2026-12-18/` 暂存目录改名，核验后再移入目标子目录；
9. 回填 CSV：`文件名`、DOI、卷期、`CNKI下载（YYYY-MM-DD）`；
10. 更新 Starter List 的“文件”状态；
11. 运行 `litdb.py sync`；
12. 追加 `GROWTH.md`。

### 已验证的 CNKI 浏览器流程

1. 打开 `https://kns.cnki.net/kns8s/defaultresult/index`，确认机构登录。
2. 不要用高级检索页（`/starter/advanced` 的 DOM 与真实知网不符）。用检索页自带栏：
   - 点「主题」文字 → 菜单点「篇名」；
   - 点输入框 → 输入完整标题（不含标点）；
   - 点检索按钮（a11y 里是无名称的 button）→ 等「条结果」出现。
3. 结果列表标题精确匹配（去掉空白后比较，排除前缀相似干扰项）→ 点标题链接。
4. 详情页在新标签页打开 → 核对期刊、年份、卷期、页码与清单一致。
5. 点详情页的 **PDF下载**（不是 CAJ下载、不是整本下载、不是结果列表的「下载」）。
6. 下载落在 `~/Downloads`，sleep 8 秒后检查新文件。
7. 校验：`%PDF-`、`file` 报 PDF、大小 >50KB；建议浏览器打开首页截图。
8. 移入 `2026-12-18/` 改名为规划文件名 → 核验 → 移入目标子目录。
9. 回填 CSV 和 Starter List。
10. 关闭详情页标签，继续下一篇。

### 安全验证

如果出现「安全验证/拖动下方拼图完成验证」：

- 提醒用户在 Chrome 窗口手动拖滑块；
- 完成后继续；
- 不自动绕过、不换代理、不使用海外镜像；
- 如果用户不在，记录为 blocker，不要假装下载成功。

### 旧脚本

`cnki_batch_download.py` 的 DOM 假设与真实知网不符，已停用。禁止调用。若用户提到它，说明已停用，并改用 `cnki-download` 的浏览器流程。

## 6. 文件校验

每篇下载后必须：

- [ ] 文件存在；
- [ ] 文件头是 `%PDF-`；
- [ ] `file` 报 PDF；
- [ ] 大小 >50KB；
- [ ] 页数与卷期页码一致；
- [ ] 标题、作者、期刊与 CSV 一致；
- [ ] DOI 与详情页/原刊一致；
- [ ] 文件名符合 `年份_第一作者_期刊缩写_短标题.pdf`。

建议在浏览器打开首页截图，核对标题、作者、期刊、DOI。截图不是入库文件，不要把截图放进库。

## 7. 计数同步

每次入库后运行：

```bash
python3 <skill_dir>/scripts/litdb.py sync --root "<库根目录>"
```

`sync` 计算：

- `entries`：CSV 行数；
- `downloaded`：`文件名 != 待下载` 的行数；
- `pending`：`文件名 == 待下载` 的行数；
- `unique_papers`：按 DOI 或“题名+年份”去重后的数量；
- `duplicates`：`entries - unique_papers`；
- `coverage`：每个子目录的条目数。

并更新：

- `README.md` 第 8 节；
- `数据库状态.json`；
- `GROWTH.md`（如果指定 `--log`）。

## 8. 重复处理

- **DOI 重复**：归一化 DOI（小写、去掉 `https://doi.org/` 前缀），相同 DOI 保留信息最全的一条，其余标“重复”并保留原因，不要直接删除。
- **题名+年份重复**：人工复核；同名不同 DOI 可能是不同论文（如期刊版与工作论文版），保留并标注版本差异。
- **同一论文双处投放**：保留两个 CSV 编号，备注写“同 XX-YY 共用一份 PDF”，文件复制一份。
- **同一子目录重复**：不允许；移动到正确子目录或删除重复条目（删除前确认用户同意）。

## 9. 状态文件

`数据库状态.json`：

```json
{
  "schema_version": "1.0",
  "topic": "...",
  "root": "...",
  "created_at": "2026-12-18T00:00:00+08:00",
  "updated_at": "2026-12-18T16:00:00+08:00",
  "top_level_dirs": ["1_...", "2_..."],
  "counts": {
    "entries": 45,
    "downloaded": 33,
    "pending": 12,
    "unique_papers": 30,
    "duplicates": 3
  },
  "coverage": {"1.1": 2, "1.2": 2},
  "last_audit": {"date": "2026-12-18", "blocking_issues": 0},
  "growth_log": [
    {"date": "2026-12-18", "action": "add", "ids": ["06-01"], "note": "CNKI PDF"}
  ]
}
```

规则：

- `updated_at` 每次写操作更新；
- `last_audit` 只在 `audit` 通过后更新；
- `growth_log` 只追加，不修改历史；
- 不写入敏感信息、cookies、登录凭证。

## 10. `GROWTH.md`

人类可读的增长日志。模板见 `assets/growth.template.md`，首次初始化后可直接复制。

```markdown
# 增长日志

## 2026-12-18
- sync：entries=<N>，downloaded=<D>，pending=<P>，unique_papers=<U>，duplicates=<X>
- add：06-01 万广华（2022）《城乡分割视角下中国收入不均等与消费关系研究》，经济研究，PDF 校验通过。
- verify：02-01 DOI 回填 10.xxxx/xxxx
- fix：03-01 文件名规范化（去空格）
- audit：blocking=0，warning=0，info=1（FLAT_LAYOUT 建议嵌套）
```

字段：日期、动作（add/verify/fix/sync）、编号、文件、备注。只追加，不删除。

## 11. 审计输出

```text
[blocking] 06-01 文件缺失：2.3/2022_WanGH_JJYJ_城乡分割与消费.pdf
[warning] 08-03 DOI 待核实
[info] 3.3 子目录只有 1 篇，建议补 1 篇
```

- blocking：必须修复，否则不能算入库完成；
- warning：建议修复，不影响计数；
- info：可选优化。

`audit` 只读，不修改文件。`validate` 与 `audit` 相同，但 `validate` 返回非零退出码用于门禁。

## 12. 不要做

- 不要自动下载 CAJ；
- 不要把 HTML/摘要页改后缀成 PDF；
- 不要编造 DOI；
- 不要删除文件；
- 不要覆盖已有条目；
- 不要一次性加几十篇；
- 不要用旧脚本；
- 不要自动绕过验证码；
- 不要上传 GitHub/Zotero；
- 不要使用海外镜像；
- 不要在没确认目录的情况下下载。
