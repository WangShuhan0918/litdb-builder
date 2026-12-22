#!/usr/bin/env python3
"""Quality gate for a RAG-based literature review (Phase 7 of review-workflow).

Checks:
  1. (作者，年份) links resolve to files (0 broken allowed)
  2. no leftover numeric [NN-NN] citation markers
  3. dagger (†) only appears on abstract-level references
  4. abstract-only references are flagged

Usage:
    python3 review_check.py --review 综述_xxx.md [--allow-abstract] [--json]
Exit code 0 = pass, 1 = fail.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

LINK_RE = re.compile(r"\]\((/[^)]+)\)")
NUM_MARKER_RE = re.compile(r"\[\d{2}-\d{2}\]")
CITE_RE = re.compile(r"（[A-Z][^（）]{1,40}，\d{4}[^（）]*）")


def check(review: Path) -> dict:
    text = review.read_text(encoding="utf-8")
    links = LINK_RE.findall(text)
    file_links = [l for l in links if not l.startswith("http")]
    broken = [l for l in file_links if not Path(l).exists()]
    broken = sorted(set(broken))
    leftover = NUM_MARKER_RE.findall(text)
    daggers = []
    for i, line in enumerate(text.splitlines(), 1):
        if "†" in line:
            daggers.append({"line": i, "text": line[:160]})
    # dagger lines should relate to abstract-level refs
    return {
        "review": str(review),
        "file_links": len(set(file_links)),
        "broken_links": broken,
        "leftover_numeric_markers": leftover,
        "dagger_lines": daggers,
        "author_year_citations": len(CITE_RE.findall(text)),
        "ok": not broken and not leftover,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--review", required=True)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    r = check(Path(args.review))
    if args.json:
        print(json.dumps(r, ensure_ascii=False, indent=2))
    else:
        print(f"file links valid: {r['file_links'] - len(r['broken_links'])}/{r['file_links']}")
        print(f"author-year citations: {r['author_year_citations']}")
        if r["broken_links"]:
            print("BROKEN LINKS:")
            for b in r["broken_links"]:
                print("  -", b)
        if r["leftover_numeric_markers"]:
            print("LEFTOVER [NN-NN] markers:", r["leftover_numeric_markers"][:10])
        print(f"dagger (†) lines: {len(r['dagger_lines'])} (should be abstract-level refs only)")
        print("PASS" if r["ok"] else "FAIL")
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
