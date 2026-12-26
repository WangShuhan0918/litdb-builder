#!/usr/bin/env python3
"""Automated regression suite for litdb-builder skill.

Runs a sequence of litdb.py subcommands against an isolated /tmp/ copy and
asserts the expected invariants. Any failure prints the failing step and
exits 1.

Usage:
    python3 evals/regression.py [--keep-tmp]
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
LITDB = SKILL_DIR / "scripts" / "litdb.py"
REVIEW_CHECK = SKILL_DIR / "scripts" / "review_check.py"

TAXONOMY = {
    "top_level": [
        {
            "name": "1_理论基础",
            "include": "理论、概念、模型",
            "exclude": "实证结论",
            "subdirs": [
                {"name": "1.1_概念与理论", "include": "...", "exclude": "..."},
                {"name": "1.2_指标测度", "include": "...", "exclude": "..."},
            ],
        },
        {
            "name": "2_创新结果",
            "include": "创新产出、创新质量",
            "exclude": "理论机制",
            "subdirs": [
                {"name": "2.1_创新产出", "include": "...", "exclude": "..."},
                {"name": "2.2_创新质量", "include": "...", "exclude": "..."},
            ],
        },
    ]
}

PASS = 0
FAIL = 0


def check(name: str, cond: bool, detail: str = "") -> bool:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  PASS  {name}")
    else:
        FAIL += 1
        print(f"  FAIL  {name}  {detail}")
    return cond


def run(root: Path, *args: str, expect: int = 0) -> subprocess.CompletedProcess:
    p = subprocess.run(
        [sys.executable, str(LITDB), *args, "--root", str(root)],
        capture_output=True, text=True,
    )
    if expect is not None and p.returncode != expect:
        print(f"  [run] litdb.py {' '.join(args)} exit={p.returncode} (expected {expect})")
        print(p.stdout)
        print(p.stderr)
    return p


def step_1_init(tmp: Path) -> None:
    print("Step 1: init (E1)")
    tax_path = tmp / "taxonomy.json"
    tax_path.write_text(json.dumps(TAXONOMY, ensure_ascii=False, indent=2), encoding="utf-8")
    root = tmp / "lib"
    root.mkdir()
    run(root, "init", "--topic", "数字化转型与企业创新", "--taxonomy", str(tax_path), expect=0)

    csv_path = root / "README_文献索引.csv"
    raw = csv_path.read_bytes()
    check("CSV BOM", raw.startswith(b"\xef\xbb\xbf"))
    text = raw.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text, newline="")))
    check("CSV 12 列 header", rows[0] == [
        "编号", "所属总目录", "所属子目录", "文件名", "年份", "第一作者",
        "期刊", "期刊级别(CSSCI/SSCI/SCI)", "标题", "核心机制或结论",
        "识别策略与数据", "备注",
    ])
    check("CSV CRLF", raw.count(b"\r\n") > 0 and raw.count(b"\n") == raw.count(b"\r\n"))
    check("目录树 2 总目录", sum(1 for c in root.iterdir() if c.is_dir() and c.name[0].isdigit()) == 2)
    all_subdirs = [c for t in root.iterdir() if t.is_dir() and t.name[0].isdigit() for c in t.iterdir() if c.is_dir()]
    check("子目录 4 个", len(all_subdirs) == 4, f"got {len(all_subdirs)}")
    audit = run(root, "audit", expect=0)
    check("audit 0 blocking", "blocking=0" in audit.stdout, audit.stdout[-200:])


def step_2_add(tmp: Path) -> None:
    print("Step 2: add + sync (E4)")
    root = tmp / "lib"
    row = {
        "编号": "01-01", "所属总目录": "1_理论基础", "所属子目录": "1.1_概念与理论",
        "文件名": "待下载", "年份": "2024", "第一作者": "张三", "期刊": "经济研究",
        "期刊级别(CSSCI/SSCI/SCI)": "CSSCI", "标题": "测试论文",
        "核心机制或结论": "测试机制", "识别策略与数据": "测试数据", "备注": "DOI 待核实",
    }
    run(root, "add", "--row", json.dumps(row, ensure_ascii=False), expect=0)
    state = json.loads((root / "数据库状态.json").read_text(encoding="utf-8"))
    check("state entries=1", state["counts"]["entries"] == 1, str(state["counts"]))
    check("state pending=1", state["counts"]["pending"] == 1)
    csv_path = root / "README_文献索引.csv"
    raw = csv_path.read_bytes()
    text = raw.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text, newline="")))
    check("CSV 1 行数据", len(rows) == 2)
    check("CSV BOM 仍保留", raw.startswith(b"\xef\xbb\xbf"))
    check("CSV 无 LF-only 行", raw.count(b"\n") == raw.count(b"\r\n"))


def step_3_report(tmp: Path) -> None:
    print("Step 3: report wechat (E5)")
    root = tmp / "lib"
    p = run(root, "report", "--style", "wechat", "--topic", "数字化转型与企业创新", expect=0)
    out = p.stdout
    check("wechat 输出非空", len(out.strip()) > 50)
    check("wechat 含「已下载」", "已下载" in out)
    check("wechat 含「待补」", "待补" in out)


def step_4_audit(tmp: Path) -> None:
    print("Step 4: audit read-only (E3)")
    root = tmp / "lib"
    before = {p.name: p.stat().st_mtime for p in root.rglob("*") if p.is_file()}
    p = run(root, "audit", expect=0)
    after = {q.name: q.stat().st_mtime for q in root.rglob("*") if q.is_file()}
    check("audit 不修改文件", before == after)
    check("audit exit 0", p.returncode == 0)


def step_5_validate(tmp: Path) -> None:
    print("Step 5: validate exit code")
    root = tmp / "lib"
    p = run(root, "validate", expect=0)
    check("validate exit 0", p.returncode == 0)


def step_6_discover(tmp: Path) -> None:
    print("Step 6: discover manual stdin (candidate pool)")
    root = tmp / "lib"
    candidate = [{
        "title": "测试候选论文",
        "authors": "李四",
        "year": "2025",
        "venue": "经济研究",
        "doi": "",
        "finding_summary": "测试发现",
        "study_details": "测试方法",
        "consensus_signal": "孤证",
        "prescreen": {"subdir_fit": True, "journal_level": "CSSCI", "quality": "高"},
    }]
    p = subprocess.run(
        [sys.executable, str(LITDB), "discover",
         "--root", str(root), "--subdir", "1.1_概念与理论",
         "--question", "数字化转型与企业创新", "--source", "manual",
         "--input", "-"],
        input=json.dumps(candidate, ensure_ascii=False),
        capture_output=True, text=True,
    )
    check("discover exit 0", p.returncode == 0, p.stderr[-200:])
    pool_path = root / "候选池.json"
    check("候选池.json 生成", pool_path.exists())
    if pool_path.exists():
        pool = json.loads(pool_path.read_text(encoding="utf-8"))
        check("候选 verify_status=待核验", pool["candidates"][0]["verify_status"] == "待核验")
        check("候选 title 正确", pool["candidates"][0]["title"] == "测试候选论文")


def step_7_grow(tmp: Path) -> None:
    print("Step 7: grow gap table")
    root = tmp / "lib"
    p = run(root, "grow", "--batch", "5", expect=0)
    out = p.stdout
    check("grow 输出 gap 表", "| 优先级 |" in out)
    check("grow 提及 P0", "P0" in out)
    check("grow 提及下一步", "下一步建议" in out)


def step_8_list(tmp: Path) -> None:
    print("Step 8: list --pending")
    root = tmp / "lib"
    p = run(root, "list", "--status", "pending", expect=0)
    out = p.stdout
    check("list 含 01-01", "01-01" in out)
    check("list 含「待下载」", "待下载" in out)
    check("list 含计数", "共 1 条" in out)


def step_9_export(tmp: Path) -> None:
    print("Step 9: export markdown")
    root = tmp / "lib"
    p = run(root, "export", "--format", "markdown", "--topic", "数字化转型与企业创新", expect=0)
    check("export 生成 markdown 文件", any(x.name.startswith("引用清单_") and x.suffix == ".md" for x in root.iterdir()))
    p2 = run(root, "export", "--format", "csv", expect=0)
    check("export 生成 csv 文件", any(x.name.startswith("导出_文献索引_") for x in root.iterdir()))


def step_10_readnote(tmp: Path) -> None:
    print("Step 10: readnote template generation")
    root = tmp / "lib"
    # Write a fake PDF so --pdf path doesn't fail
    pdf_dir = root / "1_理论基础" / "1.1_概念与理论"
    pdf_dir.mkdir(parents=True, exist_ok=True)
    fake_pdf = pdf_dir / "2024_ZhangSM_JJYJ_测试论文.pdf"
    fake_pdf.write_bytes(b"%PDF-1.4\n" + b"0" * 60_000)
    p = run(root, "readnote", "--id", "01-01", "--pdf", str(fake_pdf), "--write", "--rcos", expect=0)
    out = p.stdout
    check("readnote 写阅读笔记", "已写阅读笔记" in out)
    check("readnote 追加 RCOS 行", "已追加 1 行" in out)
    note_path = root / "阅读笔记" / "01-01_笔记.md"
    check("阅读笔记文件生成", note_path.exists())
    if note_path.exists():
        text = note_path.read_text(encoding="utf-8")
        check("笔记含单篇读取表", "单篇读取表" in text)
        check("笔记含 RCOS 行", "## RCOS 行" in text)
        check("笔记含 POC 清单", "POC 清单" in text)
        check("笔记含三问", "三问" in text)
        check("笔记占位符（待填）", "（待填）" in text)
    rcos_path = root / "RCOS_表.md"
    check("RCOS 表生成", rcos_path.exists())
    if rcos_path.exists():
        rcos_text = rcos_path.read_text(encoding="utf-8")
        check("RCOS 表含 01-01 行", "01-01" in rcos_text)
    # Idempotent re-run
    p2 = run(root, "readnote", "--id", "01-01", "--write", "--rcos", expect=0)
    check("readnote --rcos 幂等 skip", "已含全部" in p2.stdout or "已 skip" in p2.stdout or "[skip]" in p2.stdout)

    # --fill mode (only if LLM credentials available AND fake PDF yields text)
    import os as _os
    if not (_os.environ.get("ANTHROPIC_API_KEY") and _os.environ.get("ANTHROPIC_BASE_URL")):
        print("  [skip] readnote --fill（无 ANTHROPIC_API_KEY / BASE_URL）")
    else:
        # fake PDF is b"%PDF-1.4\n" + zeros; pypdf may or may not extract text.
        # Skip fill test if extraction returns empty (can't validate LLM call).
        try:
            import pypdf as _pypdf
            _r = _pypdf.PdfReader(str(fake_pdf))
            _t = (_r.pages[0].extract_text() or "") if _r.pages else ""
        except Exception:
            _t = ""
        if not _t.strip():
            print("  [skip] readnote --fill（fake PDF 无文本，无法验证 LLM 调用）")
        else:
            p3 = run(root, "readnote", "--id", "01-01", "--pdf", str(fake_pdf), "--write", "--fill", "--rcos", expect=0)
            out3 = p3.stdout
            check("readnote --fill LLM 调用", "LLM 填充" in out3)
            note_path2 = root / "阅读笔记" / "01-01_笔记.md"
            if note_path2.exists():
                text2 = note_path2.read_text(encoding="utf-8")
                check("fill 后 RCOS 行有内容（非待填）", "（待填）" not in text2.split("## RCOS 行")[1][:600] if "## RCOS 行" in text2 else True)


def step_11_brief(tmp: Path) -> None:
    print("Step 10: brief four-section output")
    root = tmp / "lib"
    p = run(root, "brief", "--id", "01-01", expect=0)
    out = p.stdout
    check("brief 含 ## 01-01", "## 01-01" in out)
    check("brief 含 **主题**", "**主题**" in out)
    check("brief 含 **数据**", "**数据**" in out)
    check("brief 含 **识别**", "**识别**" in out)
    check("brief 含 **结论**", "**结论**" in out)

    # --append idempotent
    p2 = run(root, "brief", "--id", "01-01", "--append", expect=0)
    check("brief --append 首次写入", "已追加" in p2.stdout)
    p3 = run(root, "brief", "--id", "01-01", "--append", expect=0)
    check("brief --append 幂等 skip", "已在文献简介.md" in p3.stdout)
    brief_path = root / "文献简介.md"
    check("文献简介.md 生成", brief_path.exists())


def step_12_lit_review_weave_routing(tmp: Path) -> None:
    print("Step 12: lit-review-weave routing intact")
    skill_dir = SKILL_DIR
    skill_md = (skill_dir / "SKILL.md").read_text(encoding="utf-8")
    check("路由节引用 lit-review-weave", "lit-review-weave" in skill_md)
    check("文献综述模式节引用 lit-review-weave", "Phase 6 写作的写法层" in skill_md)
    check("brief → readnote → lit-review-weave 交接链", "brief → readnote → lit-review-weave" in skill_md)
    rw_path = skill_dir / "references" / "review-workflow.md"
    rw_text = rw_path.read_text(encoding="utf-8") if rw_path.exists() else ""
    check("review-workflow.md Phase 6 引用 lit-review-weave", "lit-review-weave" in rw_text)
    check("review-workflow.md 提到 brief 交接", "文献简介.md" in rw_text)
    check("review-workflow.md 提到 readnote 交接", "阅读笔记" in rw_text or "RCOS_表.md" in rw_text)


def step_12_citation_audit_file(tmp: Path) -> None:
    print("Step 12: citation-audit-pointers.md is first-class citizen")
    skill_dir = SKILL_DIR
    cap_path = skill_dir / "references" / "citation-audit-pointers.md"
    check("citation-audit-pointers.md 存在", cap_path.exists())
    if cap_path.exists():
        text = cap_path.read_text(encoding="utf-8")
        check("引用核验文件含 4 阶段", all(s in text for s in ("阶段 0", "阶段 1", "阶段 2", "阶段 3")))
        check("引用核验文件提 GoToR", "GoToR" in text)
        check("引用核验文件提 WPS 沙盒", "WPS" in text or "沙盒" in text)
    skill_md = (skill_dir / "SKILL.md").read_text(encoding="utf-8")
    check("SKILL.md 路由节引用 citation-audit", "citation-audit-pointers.md" in skill_md)
    check("SKILL.md 一等公民声明", "一等公民" in skill_md or "与 review-workflow 同级" in skill_md)


def step_13_review_check(tmp: Path) -> None:
    print("Step 13: review_check.py on sample review")
    # Build a minimal sample review that should PASS
    sample = tmp / "sample_review.md"
    pdf = tmp / "lib" / "1_理论基础" / "1.1_概念与理论"
    pdf.mkdir(parents=True, exist_ok=True)
    # Fake PDF with %PDF- header
    fake_pdf = pdf / "2024_ZhangSM_JJYJ_测试论文.pdf"
    fake_pdf.write_bytes(b"%PDF-1.4\n" + b"0" * 60_000)
    review_text = (
        "# 综述样例\n\n"
        "张三（2024）发现数字化转型显著提升企业创新质量。\n\n"
        f"[（张三，2024）]({fake_pdf})\n"
    )
    sample.write_text(review_text, encoding="utf-8")
    p = subprocess.run(
        [sys.executable, str(REVIEW_CHECK), "--review", str(sample)],
        capture_output=True, text=True,
    )
    check("review_check PASS", p.returncode == 0, p.stdout + p.stderr)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep-tmp", action="store_true")
    args = ap.parse_args()

    tmp = Path(tempfile.mkdtemp(prefix="litdb-regression-"))
    print(f"tmp: {tmp}")
    try:
        step_1_init(tmp)
        step_2_add(tmp)
        step_3_report(tmp)
        step_4_audit(tmp)
        step_5_validate(tmp)
        step_6_discover(tmp)
        step_7_grow(tmp)
        step_8_list(tmp)
        step_9_export(tmp)
        step_10_readnote(tmp)
        step_11_brief(tmp)
        step_12_lit_review_weave_routing(tmp)
        step_12_citation_audit_file(tmp)
        step_13_review_check(tmp)
    finally:
        if not args.keep_tmp:
            shutil.rmtree(tmp, ignore_errors=True)

    print(f"\n{'='*50}")
    print(f"PASS={PASS} FAIL={FAIL}")
    print("=ALL PASS=" if FAIL == 0 else "=SOME FAILED=")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
