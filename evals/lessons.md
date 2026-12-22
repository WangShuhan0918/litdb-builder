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

## 迭代节奏（固化为长期习惯）

1. **每次实战复盘后**：把踩坑追加到本文件；能变成规则的立刻改 SKILL.md / review-workflow.md。
2. **每季度或每次大改后**：跑一轮 darwin-skill（`优化 litdb-builder`）做结构体检；
   优化前先读本文件；不可协商项写进优化指令。
3. **Darwin 收尾**：paired 多数决 keep/revert；review_check.py 对已有综述必须仍 PASS。
