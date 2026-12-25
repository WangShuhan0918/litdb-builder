# 增长日志

> 每次入库 / sync / audit 后追加一行；只追加，不删除。
> 格式：日期 | 动作 | 编号 | 文件 | 备注。

## 2026-12-25

- sync：entries=<N>，downloaded=<D>，pending=<P>，unique_papers=<U>，duplicates=<X>
- add：01-01《示例标题》 economic research CSSCI，PDF 校验通过
- verify：02-01 DOI 回填 10.xxxx/xxxx
- fix：03-01 文件名规范化（去空格）
- audit：blocking=0，warning=0，info=1（FLAT_LAYOUT 建议嵌套）
