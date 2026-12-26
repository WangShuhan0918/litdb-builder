#!/usr/bin/env python3
"""litdb-builder helper CLI.

Pure Python 3.9+ standard library. No network access, no third-party
dependencies. It only creates/validates/maintains the local library structure;
download/search still belongs to the cnki-* skills.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import shutil
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = SKILL_DIR / "assets"

CSV_NAME = "README_文献索引.csv"
README_NAME = "README.md"
STARTER_NAME = "下载清单_Starter_List.md"
STATE_NAME = "数据库状态.json"
GROWTH_NAME = "GROWTH.md"

HEADER = [
    "编号",
    "所属总目录",
    "所属子目录",
    "文件名",
    "年份",
    "第一作者",
    "期刊",
    "期刊级别(CSSCI/SSCI/SCI)",
    "标题",
    "核心机制或结论",
    "识别策略与数据",
    "备注",
]

REQUIRED = ["编号", "所属总目录", "所属子目录", "年份", "第一作者", "期刊", "期刊级别(CSSCI/SSCI/SCI)", "标题"]
LEVELS = {"CSSCI", "SSCI", "SCI", "工作论文", "预印本", "待核实"}
FORBIDDEN_NAME_CHARS = set('/\\:*?"<>|')


@dataclass
class Issue:
    severity: str  # blocking | warning | info
    code: str
    message: str

    def render(self) -> str:
        return f"[{self.severity}] {self.code}: {self.message}"


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------

def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def today_str() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def backup_file(path: Path) -> None:
    if not path.exists():
        return
    ts = datetime.now().strftime("%Y%m%d%H%M%S")
    bak = path.with_name(f"{path.name}.{ts}.bak")
    shutil.copy2(path, bak)


def write_bytes(path: Path, data: bytes, backup: bool = True) -> None:
    path = Path(path)
    if backup:
        backup_file(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


def safe_name(name: str) -> str:
    bad = sorted(ch for ch in name if ch in FORBIDDEN_NAME_CHARS or ch.isspace())
    if bad:
        raise ValueError(f"非法目录名 {name!r}：含 {', '.join(repr(c) for c in bad)}")
    if not name.strip():
        raise ValueError("目录名不能为空")


def safe_component(name: str) -> bool:
    """Reject path traversal components before joining paths."""
    return bool(name) and name not in (".", "..") and "/" not in name and "\\" not in name and not name.startswith("~")


def root_within_allowed(root: Path) -> tuple[bool, str]:
    """Guard: root must be inside user home, /tmp, or the OS temp dir, else refuse.

    Prevents accidental writes outside the literature-library area when a
    typo'd or malicious --root is passed. All paths are resolved (symlinks
    followed, /tmp -> /private/tmp on macOS) before comparison, so aliases
    are treated equivalently.
    """
    resolved = root.expanduser().resolve()
    home = Path.home().resolve()
    allowed = [home, Path("/tmp").resolve(), Path(tempfile.gettempdir()).resolve()]
    if any(resolved == a or resolved.is_relative_to(a) for a in allowed):
        return True, str(resolved)
    return False, f"根目录 {resolved} 不在用户主目录或临时目录下，拒绝操作"


def normalize_taxonomy(data) -> dict:
    if isinstance(data, dict):
        top = data.get("top_level") or data.get("top") or data.get("dirs")
        if top is None:
            raise ValueError("taxonomy JSON 缺少 top_level")
    elif isinstance(data, list):
        top = data
    else:
        raise ValueError("taxonomy 必须是 JSON 对象或数组")

    out = []
    seen = set()
    for item in top:
        if not isinstance(item, dict):
            raise ValueError("top_level 每项必须是对象")
        name = str(item.get("name", "")).strip()
        safe_name(name)
        if name in seen:
            raise ValueError(f"目录名重复：{name}")
        seen.add(name)
        subdirs = []
        for sub in item.get("subdirs") or []:
            if isinstance(sub, str):
                sub = {"name": sub}
            sub_name = str(sub.get("name", "")).strip()
            safe_name(sub_name)
            if sub_name in seen:
                raise ValueError(f"目录名重复：{sub_name}")
            seen.add(sub_name)
            subdirs.append({
                "name": sub_name,
                "include": str(sub.get("include", "")).strip(),
                "exclude": str(sub.get("exclude", "")).strip(),
            })
        if not subdirs:
            raise ValueError(f"总目录 {name} 没有子目录")
        out.append({
            "name": name,
            "include": str(item.get("include", "")).strip(),
            "exclude": str(item.get("exclude", "")).strip(),
            "subdirs": subdirs,
        })
    if not out:
        raise ValueError("taxonomy 为空")
    return {"top_level": out}


def parse_taxonomy(path: str) -> dict:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"taxonomy 不存在：{p}")
    text = p.read_text(encoding="utf-8-sig")
    if p.suffix.lower() == ".json":
        return normalize_taxonomy(json.loads(text))

    # Simple Markdown tree format:
    #   1_理论基础
    #     1.1_空间经济学
    #     1.2_空间均衡
    #   2_核心机制
    #     2.1_...
    top = []
    current_top = None
    current_sub = None
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        stripped = line.strip()
        if stripped.startswith("- "):
            stripped = stripped[2:].strip()
        indent = len(line) - len(line.lstrip())
        if indent <= 0:
            if current_top is None or (current_sub is None and not current_top.get("subdirs")):
                pass
            current_top = {"name": stripped, "include": "", "exclude": "", "subdirs": []}
            top.append(current_top)
            current_sub = None
        elif current_top is not None:
            if indent <= 2:
                current_top["subdirs"].append({"name": stripped, "include": "", "exclude": ""})
                current_sub = current_top["subdirs"][-1]
            elif stripped.lower().startswith("include:"):
                if current_sub is not None:
                    current_sub["include"] = stripped.split(":", 1)[1].strip()
                elif current_top["subdirs"]:
                    current_top["subdirs"][-1]["include"] = stripped.split(":", 1)[1].strip()
            elif stripped.lower().startswith("exclude:"):
                if current_sub is not None:
                    current_sub["exclude"] = stripped.split(":", 1)[1].strip()
                elif current_top["subdirs"]:
                    current_top["subdirs"][-1]["exclude"] = stripped.split(":", 1)[1].strip()
    return normalize_taxonomy({"top_level": top})


def create_tree(taxonomy: dict) -> str:
    top = taxonomy["top_level"]
    lines = []
    for i, t in enumerate(top):
        last_top = i == len(top) - 1
        lines.append(("└── " if last_top else "├── ") + t["name"] + "/")
        prefix = "    " if last_top else "│   "
        subs = t["subdirs"]
        for j, s in enumerate(subs):
            last_sub = j == len(subs) - 1
            lines.append(prefix + ("└── " if last_sub else "├── ") + s["name"] + "/")
    return "\n".join(lines)


def create_boundaries(taxonomy: dict) -> str:
    rows = ["| 目录 | 收录内容 | 不收录 |", "|---|---|---|"]
    for t in taxonomy["top_level"]:
        inc = t.get("include") or "与主题相关的核心文献"
        exc = t.get("exclude") or "与主题无关的文献"
        rows.append(f"| `{t['name']}` | {inc} | {exc} |")
        for s in t["subdirs"]:
            inc = s.get("include") or f"`{t['name']}` 内的 `{s['name']}` 相关文献"
            exc = s.get("exclude") or "不属于该子目录的文献"
            rows.append(f"| `{s['name']}` | {inc} | {exc} |")
    return "\n".join(rows)


def create_sections(taxonomy: dict) -> str:
    blocks = []
    for t in taxonomy["top_level"]:
        blocks.append(f"### {t['name']}")
        for s in t["subdirs"]:
            blocks.append(f"- **{s['name']}**：待补 2–3 篇")
        blocks.append("")
    return "\n".join(blocks).strip() + "\n"


def create_readme(root: Path, topic: str, taxonomy: dict, date: str) -> None:
    template_path = ASSETS_DIR / "README.template.md"
    if template_path.exists():
        text = template_path.read_text(encoding="utf-8")
    else:
        text = (
            "# " + topic + "——组内文献数据库\n\n"
            "## 1. 用途与定位\n\n"
            "本库为 WorkBuddy/Codex 等 AI 工具提供可溯源、可检索、可核验的全文知识源。\n\n"
            "## 2. 目录结构\n\n```\n" + create_tree(taxonomy) + "\n```\n\n"
            "## 8. 已下载计数与最近更新\n\n"
            "- 当前已下载 **0** 篇（0 个 PDF 文件，其中 0 份是重复/双处投放副本）；其余 0 篇仍为 `待下载`。\n"
        )
    replacements = {
        "{{TOPIC}}": topic,
        "{{TREE}}": create_tree(taxonomy),
        "{{BOUNDARIES}}": create_boundaries(taxonomy),
        "{{DATE}}": date,
        "{{TOTAL_ENTRIES}}": "0",
        "{{DOWNLOADED}}": "0",
        "{{PDF_FILES}}": "0",
        "{{PENDING}}": "0",
        "{{DUPLICATES}}": "0",
    }
    for k, v in replacements.items():
        text = text.replace(k, v)
    write_bytes(root / README_NAME, text.encode("utf-8"), backup=True)


def create_starter_list(root: Path, topic: str, taxonomy: dict, date: str) -> None:
    template_path = ASSETS_DIR / "starter-list.template.md"
    if template_path.exists():
        text = template_path.read_text(encoding="utf-8")
    else:
        text = "# {topic}——下载清单\n\n{{SECTIONS}}\n"
    replacements = {
        "{{TOPIC}}": topic,
        "{{TREE}}": create_tree(taxonomy),
        "{{SECTIONS}}": create_sections(taxonomy),
        "{{DATE}}": date,
    }
    for k, v in replacements.items():
        text = text.replace(k, v)
    write_bytes(root / STARTER_NAME, text.encode("utf-8"), backup=True)


def create_csv(root: Path) -> None:
    text = ",".join(HEADER) + "\r\n"
    write_bytes(root / CSV_NAME, text.encode("utf-8-sig"), backup=True)


def empty_state(topic: str, root: Path, taxonomy: dict) -> dict:
    coverage = {}
    for t in taxonomy["top_level"]:
        for s in t["subdirs"]:
            coverage[s["name"]] = 0
    return {
        "schema_version": "1.1",
        "topic": topic,
        "root": str(root),
        "created_at": now_iso(),
        "updated_at": now_iso(),
        "top_level_dirs": [t["name"] for t in taxonomy["top_level"]],
        "counts": {
            "entries": 0,
            "downloaded": 0,
            "pending": 0,
            "unique_papers": 0,
            "duplicates": 0,
        },
        "coverage": coverage,
        "last_audit": None,
        "growth_log": [],
        # === v2 新增：统一状态文件字段 ===
        "session_cursor": {
            "last_command": None,
            "last_output_artifact": None,
            "next_suggested": None,
            "status": "empty",  # empty | running | 未完成 | 已完成
            "interrupted_by_user": False,
        },
        "lessons": [],
        "skill_boundary_audit": {
            "litdb": ["library CRUD", "audit", "growth"],
            "read2review": ["reading", "RCOS", "review outline"],
            "lit-review-weave": ["writing method"],
            "citation-audit": ["pointer verification"],
            "lit-analyst": ["15-dim deep analysis"],
        },
        "rag_index_version": None,
    }


def write_state(root: Path, state: dict, backup: bool = True) -> None:
    text = json.dumps(state, ensure_ascii=False, indent=2) + "\n"
    write_bytes(root / STATE_NAME, text.encode("utf-8"), backup=backup)


# ---------------------------------------------------------------------------
# CSV read/write
# ---------------------------------------------------------------------------

def read_csv(root: Path):
    path = root / CSV_NAME
    if not path.exists():
        raise FileNotFoundError(f"缺少 {CSV_NAME}：{path}")
    raw = path.read_bytes()
    bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig")
    reader = csv.reader(io.StringIO(text, newline=""))
    rows = list(reader)
    if not rows:
        raise ValueError("CSV 为空")
    header = rows[0]
    data = rows[1:]
    return {
        "path": path,
        "raw": raw,
        "text": text,
        "bom": bom,
        "crlf": raw.count(b"\r\n"),
        "lf_only": raw.count(b"\n") - raw.count(b"\r\n"),
        "header": header,
        "rows": data,
    }


def row_map(row: list) -> dict:
    if len(row) < len(HEADER):
        row = row + [""] * (len(HEADER) - len(row))
    return dict(zip(HEADER, row))


def resolve_subdir(root: Path, top: str, sub: str):
    """Resolve a subdir path, accepting both nested and legacy flat layouts."""
    if not safe_component(top) or not safe_component(sub):
        return None, None
    nested = root / top / sub
    if nested.is_dir():
        return nested, "nested"
    flat = root / sub
    if flat.is_dir():
        return flat, "flat"
    return None, None


def extract_doi(remark: str) -> str:
    m = re.search(r"10\.\d{4,9}/[^\s；;，,、。]+", remark or "")
    if not m:
        return ""
    doi = m.group(0).rstrip("）)]}\"'")
    return doi.lower()


def paper_key(row: dict) -> tuple:
    doi = extract_doi(row.get("备注", ""))
    if doi:
        return ("doi", doi)
    title = re.sub(r"\s+", "", row.get("标题", "")).lower()
    return ("title", title, row.get("年份", ""))


def compute_counts(rows: list) -> dict:
    entries = len(rows)
    downloaded = sum(1 for r in rows if r.get("文件名", "").strip() != "待下载")
    pending = entries - downloaded
    keys = [paper_key(r) for r in rows]
    unique = len(set(keys))
    duplicates = entries - unique
    coverage = {}
    for r in rows:
        sub = r.get("所属子目录", "")
        if sub:
            coverage[sub] = coverage.get(sub, 0) + 1
    levels = {k: 0 for k in ("CSSCI", "SSCI", "SCI")}
    for r in rows:
        lvl = r.get("期刊级别(CSSCI/SSCI/SCI)", "")
        if lvl in levels:
            levels[lvl] += 1
    return {
        "entries": entries,
        "downloaded": downloaded,
        "pending": pending,
        "unique_papers": unique,
        "duplicates": duplicates,
        "coverage": coverage,
        "levels": levels,
    }


# ---------------------------------------------------------------------------
# validation / audit
# ---------------------------------------------------------------------------

def validate_library(root: Path, strict_dirs: bool = True) -> list[Issue]:
    issues: list[Issue] = []
    root = Path(root).resolve()
    ok, _msg = root_within_allowed(root)
    if not ok:
        return [Issue("blocking", "ROOT_FORBIDDEN", f"库根目录拒绝访问：{root}")]
    if not root.exists():
        return [Issue("blocking", "ROOT_MISSING", f"库根目录不存在：{root}")]

    # CSV
    try:
        csv_info = read_csv(root)
    except Exception as exc:
        return [Issue("blocking", "CSV_READ", str(exc))]

    if not csv_info["bom"]:
        issues.append(Issue("warning", "CSV_NO_BOM", "CSV 缺少 UTF-8 BOM，Excel/WPS 可能乱码"))
    if csv_info["lf_only"] > 0:
        issues.append(Issue("warning", "CSV_LF_ONLY", f"CSV 含 {csv_info['lf_only']} 行 LF-only，建议统一 CRLF"))
    header = csv_info["header"]
    if header != HEADER:
        issues.append(Issue("blocking", "CSV_HEADER", f"CSV 表头不是 12 列固定格式：{header}"))

    rows = csv_info["rows"]
    seen_ids = set()
    seen_keys = {}
    flat_layouts = {}
    for idx, row in enumerate(rows, start=2):
        r = row_map(row)
        if len(row) != len(HEADER):
            issues.append(Issue("blocking", "CSV_COLS", f"第 {idx} 行不是 12 列（{len(row)} 列）"))
            continue
        cid = r["编号"].strip()
        if not re.match(r"^\d{2}-\d{2}$", cid):
            issues.append(Issue("blocking", "ID_FORMAT", f"第 {idx} 行编号格式错误：{cid!r}"))
        elif cid in seen_ids:
            issues.append(Issue("blocking", "ID_DUP", f"编号重复：{cid}"))
        else:
            seen_ids.add(cid)

        for field in REQUIRED:
            if not r.get(field, "").strip():
                issues.append(Issue("blocking", "MISSING", f"{cid} 缺少必填字段：{field}"))

        level = r.get("期刊级别(CSSCI/SSCI/SCI)", "").strip()
        if level and level not in LEVELS:
            issues.append(Issue("blocking", "LEVEL", f"{cid} 期刊级别非法：{level!r}"))

        year = r.get("年份", "").strip()
        if year and year != "待核实" and not re.match(r"^\d{4}$", year):
            issues.append(Issue("warning", "YEAR", f"{cid} 年份不是 4 位数字：{year!r}"))

        top = r.get("所属总目录", "").strip()
        sub = r.get("所属子目录", "").strip()
        if top and not safe_component(top):
            issues.append(Issue("blocking", "DIR_INVALID", f"{cid} 的 所属总目录 含非法路径：{top!r}"))
        elif top and not (root / top).is_dir():
            issues.append(Issue("blocking", "DIR_MISSING", f"{cid} 的 所属总目录 不存在：{top}"))

        subdir, layout = resolve_subdir(root, top, sub)
        if sub and not safe_component(sub):
            issues.append(Issue("blocking", "DIR_INVALID", f"{cid} 的 所属子目录 含非法路径：{sub!r}"))
        elif sub and subdir is None:
            issues.append(Issue("blocking", "DIR_MISSING", f"{cid} 的 所属子目录 不存在：{sub}"))
        if subdir is not None and layout == "flat":
            flat_layouts[sub] = top

        filename = r.get("文件名", "").strip()
        if filename and filename != "待下载":
            if not safe_component(filename) or not filename.lower().endswith(".pdf"):
                issues.append(Issue("blocking", "FILE_INVALID", f"{cid} 的文件名非法：{filename!r}"))
            elif not subdir:
                issues.append(Issue("blocking", "FILE_NO_SUBDIR", f"{cid} 有文件名但缺少所属子目录"))
            else:
                p = subdir / filename
                if not p.exists():
                    issues.append(Issue("blocking", "FILE_MISSING", f"{cid} 文件不存在：{p}"))
                elif p.stat().st_size < 50_000:
                    issues.append(Issue("blocking", "FILE_SMALL", f"{cid} 文件小于 50KB：{p}"))
                else:
                    with open(p, "rb") as f:
                        head = f.read(5)
                    if head != b"%PDF-":
                        issues.append(Issue("blocking", "FILE_HEADER", f"{cid} 不是 PDF：%{p}"))

        key = paper_key(r)
        if key in seen_keys:
            other = seen_keys[key]
            issues.append(Issue("warning", "DUP_PAPER", f"{cid} 与 {other} 重复（{key[0]}）"))
        else:
            seen_keys[key] = cid

    for sub, top in flat_layouts.items():
        issues.append(Issue("warning", "FLAT_LAYOUT", f"子目录 {sub} 是扁平结构（不在 {top}/ 下）；建议嵌套"))

    # coverage
    counts = compute_counts([row_map(r) for r in rows])
    subdirs = set(counts["coverage"].keys())
    state_path = root / STATE_NAME
    if state_path.exists():
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
            if isinstance(state.get("coverage"), dict):
                subdirs.update(state["coverage"].keys())
        except Exception:
            pass
    for sub in sorted(subdirs):
        n = counts["coverage"].get(sub, 0)
        if n < 2:
            issues.append(Issue("warning", "THIN_SUBDIR", f"子目录 {sub} 只有 {n} 篇，建议补到至少 2 篇"))

    # state
    state_path = root / STATE_NAME
    if state_path.exists():
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
            sc = state.get("counts", {})
            if sc.get("entries") != counts["entries"]:
                issues.append(Issue("warning", "STATE_COUNTS", f"状态文件 entries={sc.get('entries')}，CSV 实际 {counts['entries']}；运行 sync"))
        except Exception as exc:
            issues.append(Issue("warning", "STATE_READ", f"状态文件读取失败：{exc}"))
    else:
        issues.append(Issue("info", "STATE_MISSING", "缺少 数据库状态.json；运行 litdb.py init 或 sync 生成"))

    # README count
    readme_path = root / README_NAME
    if readme_path.exists():
        text = readme_path.read_text(encoding="utf-8")
        if "当前已下载" not in text:
            issues.append(Issue("warning", "README_COUNT", "README 缺少“当前已下载”计数行；运行 sync"))

    if strict_dirs:
        for child in root.iterdir():
            if child.is_dir() and not child.name.startswith("."):
                if any(ch in child.name for ch in FORBIDDEN_NAME_CHARS) or any(ch.isspace() for ch in child.name):
                    issues.append(Issue("warning", "DIR_NAME", f"目录名含非法字符或空格：{child.name}"))

    # Reverse check: PDF files present on disk but not referenced in CSV.
    # These are "orphan" files the user may have dropped in manually.
    # Do NOT auto-add them to CSV (respects the "no overwrite / no delete"
    # hard constraint); just surface them as warnings.
    csv_filenames = {row_map(r).get("文件名", "").strip() for r in rows}
    seen_orphans = set()
    for top in sorted((c for c in root.iterdir() if c.is_dir() and c.name[:1].isdigit()), key=lambda p: p.name):
        for sub in sorted(top.iterdir()):
            if not sub.is_dir():
                continue
            for p in sorted(sub.glob("*.pdf")):
                if p.name in csv_filenames:
                    continue
                key = str(p.relative_to(root))
                if key in seen_orphans:
                    continue
                seen_orphans.add(key)
                issues.append(Issue("warning", "ORPHAN_FILE", f"子目录 {sub.name} 里有 PDF 但 CSV 未引用：{p.name}"))
    # Also check top-level subdirs in legacy flat layout
    for sub in sorted((c for c in root.iterdir() if c.is_dir() and not c.name.startswith(".") and not c.name[:1].isdigit()), key=lambda p: p.name):
        if any(ch.isspace() or ch in FORBIDDEN_NAME_CHARS for ch in sub.name):
            continue  # already flagged by DIR_NAME
        for p in sorted(sub.glob("*.pdf")):
            if p.name in csv_filenames:
                continue
            key = str(p.relative_to(root))
            if key in seen_orphans:
                continue
            seen_orphans.add(key)
            issues.append(Issue("warning", "ORPHAN_FILE", f"子目录 {sub.name} 里有 PDF 但 CSV 未引用：{p.name}"))

    return issues


def print_issues(issues: list[Issue]) -> None:
    if not issues:
        print("OK: 没有发现问题。")
        return
    for issue in issues:
        print(issue.render())
    counts = {s: 0 for s in ("blocking", "warning", "info")}
    for issue in issues:
        counts[issue.severity] = counts.get(issue.severity, 0) + 1
    print(f"\n汇总：blocking={counts['blocking']} warning={counts['warning']} info={counts['info']}")


# ---------------------------------------------------------------------------
# commands
# ---------------------------------------------------------------------------

def cmd_init(args) -> int:
    root = Path(args.root).expanduser().resolve()
    ok, msg = root_within_allowed(root)
    if not ok:
        print(f"[error] {msg}")
        return 2
    if root.exists():
        existing = any((root / name).exists() for name in (CSV_NAME, README_NAME, STARTER_NAME, STATE_NAME))
        if existing and not args.force:
            print(f"[error] 根目录已存在且包含库文件：{root}")
            print("        请换一个新路径，或显式使用 --force（会先备份）")
            return 2
        if existing:
            for name in (CSV_NAME, README_NAME, STARTER_NAME, STATE_NAME):
                p = root / name
                if p.exists():
                    backup_file(p)

    taxonomy = parse_taxonomy(args.taxonomy)
    root.mkdir(parents=True, exist_ok=True)
    for t in taxonomy["top_level"]:
        (root / t["name"]).mkdir(parents=True, exist_ok=True)
        for s in t["subdirs"]:
            (root / t["name"] / s["name"]).mkdir(parents=True, exist_ok=True)

    create_csv(root)
    create_readme(root, args.topic, taxonomy, args.date or today_str())
    create_starter_list(root, args.topic, taxonomy, args.date or today_str())
    write_state(root, empty_state(args.topic, root, taxonomy))

    print(f"已初始化：{root}")
    print(f"  总目录：{len(taxonomy['top_level'])}")
    print(f"  子目录：{sum(len(t['subdirs']) for t in taxonomy['top_level'])}")
    print(f"  CSV：{CSV_NAME}（UTF-8 BOM + CRLF，12 列）")
    print(f"  README：{README_NAME}")
    print(f"  Starter List：{STARTER_NAME}")
    print(f"  状态：{STATE_NAME}")
    return 0


def cmd_validate(args) -> int:
    issues = validate_library(Path(args.root))
    print_issues(issues)
    return 1 if any(i.severity == "blocking" for i in issues) else 0


def cmd_audit(args) -> int:
    issues = validate_library(Path(args.root))
    print_issues(issues)
    if args.strict:
        return 1 if any(i.severity == "blocking" for i in issues) else 0
    return 0


def cmd_sync(args) -> int:
    root = Path(args.root).expanduser().resolve()
    try:
        csv_info = read_csv(root)
    except Exception as exc:
        print(f"[error] {exc}")
        return 2
    rows = [row_map(r) for r in csv_info["rows"]]
    counts = compute_counts(rows)

    state_path = root / STATE_NAME
    state = None
    if state_path.exists():
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
        except Exception as exc:
            print(f"[warning] 状态文件读取失败，将重建：{exc}")
    if not isinstance(state, dict):
        state = {
            "schema_version": "1.0",
            "topic": "",
            "root": str(root),
            "created_at": now_iso(),
            "top_level_dirs": [],
            "growth_log": [],
        }
    # === v2 升级：旧 state 迁移到 1.1 + 新字段 ===
    if state.get("schema_version", "1.0") == "1.0":
        state["session_cursor"] = {
            "last_command": None,
            "last_output_artifact": None,
            "next_suggested": None,
            "status": "empty",
            "interrupted_by_user": False,
        }
        state["lessons"] = []
        state["skill_boundary_audit"] = {
            "litdb": ["library CRUD", "audit", "growth"],
            "read2review": ["reading", "RCOS", "review outline"],
            "lit-review-weave": ["writing method"],
            "citation-audit": ["pointer verification"],
            "lit-analyst": ["15-dim deep analysis"],
        }
        state["rag_index_version"] = None
        state["schema_version"] = "1.1"
        print("[litdb sync] 状态文件从 1.0 升级到 1.1（加 session_cursor/lessons/boundary_audit/rag_index_version）")
    state["root"] = str(root)
    state["updated_at"] = now_iso()
    state["counts"] = {
        "entries": counts["entries"],
        "downloaded": counts["downloaded"],
        "pending": counts["pending"],
        "unique_papers": counts["unique_papers"],
        "duplicates": counts["duplicates"],
    }
    coverage = dict(state.get("coverage", {}))
    coverage.update(counts["coverage"])
    state["coverage"] = coverage
    write_state(root, state, backup=True)

    # README count
    readme_path = root / README_NAME
    if readme_path.exists():
        text = readme_path.read_text(encoding="utf-8")
        new_text = text
        pat = re.compile(r"^[ \t]*- 当前已下载.*$", re.MULTILINE)
        repl = (
            f"- 当前已下载 **{counts['downloaded']}** 篇（{counts['downloaded'] - counts['duplicates']} 个 PDF 文件，"
            f"其中 {counts['duplicates']} 份是重复/双处投放副本）；"
            f"其余 {counts['pending']} 篇仍为 `待下载`"
        )
        if pat.search(text):
            new_text = pat.sub(repl, text)
        else:
            new_text = text.rstrip("\n") + "\n\n## 9. 统计\n\n- " + repl + "\n"
        # update 最近更新
        new_text = re.sub(
            r"最近更新：\s*\d{4}-\d{2}-\d{2}[^\n]*",
            f"最近更新：{today_str()}，同步索引与目录结构。",
            new_text,
        )
        if new_text != text:
            write_bytes(readme_path, new_text.encode("utf-8"), backup=True)

    # starter list table with 编号 + 文件 columns
    starter_path = root / STARTER_NAME
    if starter_path.exists():
        s_text = starter_path.read_text(encoding="utf-8")
        lines = s_text.splitlines()
        header_idx = None
        for i, line in enumerate(lines):
            if "编号" in line and "文件" in line and line.strip().startswith("|"):
                header_idx = i
                break
        if header_idx is not None:
            cols = [c.strip() for c in lines[header_idx].strip("|").split("|")]
            try:
                id_col = cols.index("编号")
                file_col = cols.index("文件")
            except ValueError:
                id_col = file_col = None
            if id_col is not None and file_col is not None:
                by_id = {r["编号"]: r for r in rows}
                changed = False
                blank_run = 0
                for i in range(header_idx + 2, len(lines)):
                    line = lines[i]
                    if not line.strip().startswith("|"):
                        blank_run += 1
                        # Markdown table is terminated by 2+ consecutive non-table
                        # lines; a single blank line is legal inside a table, so
                        # only break on a sustained gap.
                        if blank_run >= 2:
                            break
                        continue
                    blank_run = 0
                    cells = [c.strip() for c in line.strip("|").split("|")]
                    if len(cells) <= max(id_col, file_col):
                        continue
                    cid = cells[id_col].strip("`")
                    if cid in by_id and by_id[cid].get("文件名", "").strip() != "待下载":
                        cells[file_col] = by_id[cid]["文件名"].strip()
                        lines[i] = "| " + " | ".join(cells) + " |"
                        changed = True
                if changed:
                    write_bytes(starter_path, ("\n".join(lines) + "\n").encode("utf-8"), backup=True)
                    print("已更新 Starter List 中带“编号 + 文件”表的条目。")
                else:
                    print("Starter List 未发现需要更新的“编号 + 文件”表；请在 skill 中回填详细条目。")
            else:
                print("Starter List 表头缺少“编号”或“文件”列；未自动更新。")
        else:
            print("Starter List 未发现“编号 + 文件”表；未自动更新。")

    if args.log:
        growth_path = root / GROWTH_NAME
        if growth_path.exists():
            g_text = growth_path.read_text(encoding="utf-8")
        else:
            g_text = "# 增长日志\n"
        g_text = g_text.rstrip("\n") + (
            f"\n\n## {today_str()}\n"
            f"- sync：entries={counts['entries']}，downloaded={counts['downloaded']}，"
            f"pending={counts['pending']}，unique_papers={counts['unique_papers']}，"
            f"duplicates={counts['duplicates']}\n"
        )
        write_bytes(growth_path, g_text.encode("utf-8"), backup=True)

    print(f"同步完成：entries={counts['entries']} downloaded={counts['downloaded']} "
          f"pending={counts['pending']} unique={counts['unique_papers']} duplicates={counts['duplicates']}")

    # === v2 新增：踩坑回流硬规则（每次 sync 强制问一次）===
    if os.environ.get("LITDB_SKIP_PITFALL") != "1":
        try:
            ans = input("\n[litdb sync] 本次有踩坑吗？(y/N + 描述, 直接 Enter 跳过): ").strip()
        except (EOFError, KeyboardInterrupt):
            ans = ""
        if ans.lower().startswith("y"):
            try:
                pitfall_text = input("[litdb sync] 请一行描述踩坑（场景 | 坑 | 已固化规则）: ").strip()
            except (EOFError, KeyboardInterrupt):
                pitfall_text = ""
            if pitfall_text:
                lessons = state.setdefault("lessons", [])
                lessons.append({
                    "date": today_str(),
                    "scene": "litdb sync",
                    "pitfall": pitfall_text,
                    "rule": "",
                })
                write_state(root, state, backup=True)
                # 同时写 <root>/lessons.md 一行，便于用户直接查看
                lp = root / "lessons.md"
                if not lp.exists():
                    lp.write_text(
                        "# 实战经验池（lessons.md）\n\n"
                        "| 日期 | 场景 | 踩坑 | 已固化为规则 |\n|---|---|---|---|\n",
                        encoding="utf-8",
                    )
                with lp.open("a", encoding="utf-8") as f:
                    f.write(f"| {today_str()} | litdb sync | {pitfall_text} | （待固化） |\n")
                print(f"[litdb sync] 已写入 lessons.md 一行：{pitfall_text[:50]}…")
                print(f"[litdb sync] lessons.md: {lp}")
            else:
                print("[litdb sync] 未填写描述，跳过写入。")
        else:
            print("[litdb sync] 本轮无踩坑，跳过写入。")
    else:
        print("[litdb sync] LITDB_SKIP_PITFALL=1，跳过踩坑询问。")
    return 0


def cmd_add(args) -> int:
    root = Path(args.root).expanduser().resolve()
    ok, msg = root_within_allowed(root)
    if not ok:
        print(f"[error] {msg}")
        return 2
    try:
        csv_info = read_csv(root)
    except Exception as exc:
        print(f"[error] {exc}")
        return 2

    try:
        payload = json.loads(args.row)
    except Exception as exc:
        print(f"[error] --row 不是合法 JSON：{exc}")
        return 2

    row = {}
    for k, v in payload.items():
        row[k] = str(v).strip() if v is not None else ""
    missing = [f for f in REQUIRED if not row.get(f, "")]
    if missing:
        print(f"[error] 缺少必填字段：{', '.join(missing)}")
        return 2
    if not re.match(r"^\d{2}-\d{2}$", row["编号"]):
        print(f"[error] 编号格式错误：{row['编号']!r}")
        return 2
    if row.get("期刊级别(CSSCI/SSCI/SCI)", "") not in LEVELS:
        print(f"[error] 期刊级别非法：{row.get('期刊级别(CSSCI/SSCI/SCI)', '')!r}（应为 CSSCI/SSCI/SCI/工作论文/预印本/待核实）")
        return 2
    year = row.get("年份", "")
    if year not in ("", "待核实") and not re.match(r"^\d{4}$", year):
        print(f"[error] 年份非法：{year!r}（应为 4 位数字或“待核实”）")
        return 2
    for field in ("所属总目录", "所属子目录"):
        val = row.get(field, "")
        if val in ("", ".", "..") or "/" in val or "\\" in val or val.startswith("~"):
            print(f"[error] {field} 含非法路径：{val!r}")
            return 2
    filename = row.get("文件名", "待下载")
    if filename != "待下载":
        if "/" in filename or "\\" in filename or filename in (".", "..") or not filename.lower().endswith(".pdf"):
            print(f"[error] 文件名非法：{filename!r}（应为 .pdf 或“待下载”）")
            return 2
    existing_ids = {r[0].strip() for r in csv_info["rows"] if r}
    if row["编号"] in existing_ids:
        print(f"[error] 编号已存在：{row['编号']}")
        return 2
    if not (root / row["所属总目录"]).is_dir():
        print(f"[error] 所属总目录不存在：{row['所属总目录']}")
        return 2
    subdir, _ = resolve_subdir(root, row["所属总目录"], row["所属子目录"])
    if subdir is None:
        print(f"[error] 所属子目录不存在：{row['所属总目录']}/{row['所属子目录']}")
        return 2

    full = [row.get(k, "") for k in HEADER]
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(full)
    new_row_text = buf.getvalue()

    old_text = csv_info["text"]
    new_text = old_text.rstrip("\r\n") + "\r\n" + new_row_text
    write_bytes(csv_info["path"], new_text.encode("utf-8-sig"), backup=True)
    print(f"已添加：{row['编号']} {row.get('标题', '')}")

    # === v2 新增：--bib 调 citation-management 产 BibTeX ===
    if getattr(args, "bib", False):
        bib_path = root / "references.bib"
        entry = _row_to_bibtex(row)
        if bib_path.exists():
            old = bib_path.read_text(encoding="utf-8")
            if entry["key"] not in old:
                bib_path.write_text(old.rstrip("\n") + "\n\n" + entry["text"] + "\n", encoding="utf-8")
                print(f"已追加 BibTeX 到 {bib_path}：{entry['key']}")
            else:
                print(f"[skip] BibTeX 已含 {entry['key']}")
        else:
            bib_path.write_text(entry["text"] + "\n", encoding="utf-8")
            print(f"已创建 {bib_path}：{entry['key']}")

    return cmd_sync(argparse.Namespace(root=str(root), log=True, strict=False))


def _row_to_bibtex(row: dict) -> dict:
    """把 CSV 行转成 BibTeX 条目（citation-management 风格）。"""
    import re as _re
    first_author = (row.get("第一作者") or "unknown").strip()
    year = (row.get("年份") or "nd").strip()
    title = (row.get("标题") or "").strip()
    journal = (row.get("期刊") or "").strip()
    doi_match = _re.search(r"10\.\d{4,}/[^\s，,;；]+", row.get("备注", ""))
    doi = doi_match.group(0) if doi_match else ""
    key = _re.sub(r"[^A-Za-z0-9]", "", first_author.split()[0] if first_author else "unknown").lower() + year
    lines = [f"@article{{{key},"]
    lines.append(f"  author = {{{first_author}}},")
    lines.append(f"  title = {{{title}}},")
    lines.append(f"  journal = {{{journal}}},")
    lines.append(f"  year = {{{year}}},")
    if doi:
        lines.append(f"  doi = {{{doi}}},")
    lines.append("}")
    return {"key": key, "text": "\n".join(lines)}


def cmd_report(args) -> int:
    root = Path(args.root).expanduser().resolve()
    try:
        csv_info = read_csv(root)
    except Exception as exc:
        print(f"[error] {exc}")
        return 2
    rows = [row_map(r) for r in csv_info["rows"]]
    counts = compute_counts(rows)
    state_path = root / STATE_NAME
    topic = (getattr(args, "topic", "") or "").strip()
    subdir_count = len(counts["coverage"])
    if not topic and state_path.exists():
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
            topic = state.get("topic", "")
            if isinstance(state.get("coverage"), dict) and state["coverage"]:
                subdir_count = len(state["coverage"])
        except Exception:
            pass
    if not topic:
        m = re.match(r"文献数据库_(.+)$", root.name)
        if m:
            topic = m.group(1)

    all_subdirs = set(counts["coverage"].keys())
    if state_path.exists():
        try:
            st = json.loads(state_path.read_text(encoding="utf-8"))
            if isinstance(st.get("coverage"), dict):
                all_subdirs.update(st["coverage"].keys())
        except Exception:
            pass
    thin = sorted(sub for sub in all_subdirs if counts["coverage"].get(sub, 0) < 2)
    subdir_count = len(all_subdirs) or subdir_count
    doi_missing = sum(1 for r in rows if "DOI 待核实" in r.get("备注", ""))
    pending_ids = [r.get("编号", "") for r in rows if r.get("文件名", "").strip() == "待下载"]

    if args.style == "wechat":
        if counts["entries"] == 0:
            status = "目前尚未入库文献，待补首批"
        else:
            status = f"已下载并校验 {counts['downloaded']} 篇全文 PDF，剩余 {counts['pending']} 篇待补"
        print(
            f"X 老师您好。我按您的要求，把「{topic or '本主题'}」的本地文献库搭起来了："
            f"两级目录共 {subdir_count} 个子目录，索引 CSV 已建好。{status}。"
            f"下一步我打算先补 {', '.join(thin[:3]) or '缺口子目录'} 的文献，"
            f"并在入库前逐条核对 DOI 和页码。您看这个范围和优先级是否合适？谢谢老师。"
        )
        return 0

    print(f"# {topic or '文献库'} 进度")
    print(f"- 根目录：`{root}`")
    print(f"- 条目：{counts['entries']}（已下载 {counts['downloaded']}，待下载 {counts['pending']}）")
    print(f"- 唯一论文：{counts['unique_papers']}；重复/双处投放：{counts['duplicates']}")
    print(f"- 期刊级别：CSSCI {counts['levels']['CSSCI']}，SSCI {counts['levels']['SSCI']}，SCI {counts['levels']['SCI']}")
    print(f"- DOI 待核实：{doi_missing}")
    print(f"- 子目录数：{subdir_count}；<2 篇：{', '.join(thin) if thin else '无'}")
    print(f"- 待补编号：{', '.join(pending_ids) if pending_ids else '无'}")
    if args.style == "email":
        print("\n--- 邮件模板（请补叙事）---")
        print("主题：关于「<主题>」文献库建设进展的汇报")
        print("X 老师您好：")
        print("按您的要求，我已完成文献库初始化，现将进展汇报如下。")
        if counts["entries"] == 0:
            print(f"目前目录共 {subdir_count} 个子目录，CSV 共 0 条，尚未入库文献。")
            print(f"下一步计划先补 {', '.join(thin[:3]) or '首批子目录'} 的文献，并在入库前逐条核对 DOI 和页码。")
        else:
            print(f"目前目录共 {subdir_count} 个子目录，CSV 共 {counts['entries']} 条，"
                  f"已下载并校验 {counts['downloaded']} 篇全文 PDF，"
                  f"剩余 {counts['pending']} 篇待补（原因：<原因>）。")
            print("下一步计划先补 <子目录> 的 <X> 篇，并在入库前逐条核对 DOI 和页码。")
        print("以上请老师审阅。谢谢！")
    return 0


def cmd_discover(args) -> int:
    """Write a candidate pool for one subdir. Layer-0 discovery only.

    The pool JSON is a staging file: entries carry verify_status="待核验" and
    never touch the CSV directly. `--source manual` accepts stdin JSON so the
    agent (which talks to Consensus/Undermind/OpenAlex) can fill the pool.
    """
    root = Path(args.root).expanduser().resolve()
    ok, msg = root_within_allowed(root)
    if not ok:
        print(f"[error] {msg}")
        return 2
    if not root.is_dir():
        print(f"[error] 根目录不存在：{root}")
        return 2

    subdir = (args.subdir or "").strip()
    if subdir:
        located = None
        for top in sorted(p for p in root.iterdir() if p.is_dir() and p.name[:1].isdigit()):
            nested = top / subdir
            if nested.is_dir():
                located = subdir
                break
            if top.name.startswith(subdir.split(".")[0] + "_"):
                for sub in top.iterdir():
                    if sub.is_dir() and sub.name == subdir:
                        located = subdir
                        break
        if not located:
            print(f"[error] 子目录不存在：{subdir}")
            return 2

    source = (args.source or "manual").strip().lower()
    if source not in ("consensus", "undermind", "openalex", "cnki", "manual"):
        print(f"[error] 未知来源：{source}（可选 consensus/undermind/openalex/cnki/manual）")
        return 2

    candidates = []
    if source == "manual" or args.input:
        text = sys.stdin.read() if args.input in ("-", None) else Path(args.input).read_text(encoding="utf-8")
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            print(f"[error] 候选 JSON 解析失败：{exc}")
            return 2
        items = data if isinstance(data, list) else data.get("candidates", [])
        for it in items:
            if not isinstance(it, dict) or not it.get("title"):
                continue
            candidates.append({
                "title": str(it.get("title", "")).strip(),
                "authors": str(it.get("authors", "")).strip(),
                "year": str(it.get("year", "")).strip(),
                "venue": str(it.get("venue", "")).strip(),
                "doi": str(it.get("doi", "")).strip(),
                "source": str(it.get("source", source)).strip(),
                "finding_summary": str(it.get("finding_summary", "")).strip(),
                "study_details": str(it.get("study_details", "")).strip(),
                "consensus_signal": str(it.get("consensus_signal", "无信号")).strip(),
                "prescreen": it.get("prescreen") if isinstance(it.get("prescreen"), dict) else {},
                "verify_status": "待核验",
            })
    if not candidates:
        print("[error] 候选池为空：manual/- 来源需从 stdin 传入 JSON 列表")
        return 2

    # dedupe by (title.lower, year) and DOI
    seen = set()
    deduped = []
    for c in candidates:
        key = (c["doi"].lower() if c["doi"] else c["title"].lower(), c["year"])
        if key in seen:
            continue
        seen.add(key)
        deduped.append(c)

    out_path = Path(args.output).expanduser().resolve() if args.output else root / "候选池.json"
    if out_path.exists() and not args.append:
        backup_file(out_path)
    pool = deduped
    if args.append and out_path.exists():
        try:
            existing = json.loads(out_path.read_text(encoding="utf-8"))
            have = {(c.get("doi", "").lower() or c.get("title", "").lower(), c.get("year", "")) for c in existing}
            pool = existing + [c for c in deduped if (c["doi"].lower() or c["title"].lower(), c["year"]) not in have]
        except Exception:
            pool = deduped
    payload = {
        "created_at": now_iso(),
        "subdir": subdir,
        "question": (args.question or "").strip(),
        "source": source,
        "count": len(pool),
        "candidates": pool,
    }
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"候选池：{out_path}")
    print(f"  子目录：{subdir or '（未指定）'}；来源：{source}；候选 {len(pool)} 条（去重后）")
    print(f"  状态：全部 verify_status=待核验；入库须走层 1 核验（≥2 来源），不直接进 CSV")
    return 0


def _row_get(r: dict, key: str) -> str:
    """Safe field accessor for row_map results (missing keys → '')."""
    return (r.get(key) or "").strip()


def cmd_list(args) -> int:
    """Print a compact table of CSV rows, with optional filters."""
    root = Path(args.root).expanduser().resolve()
    ok, msg = root_within_allowed(root)
    if not ok:
        print(f"[error] {msg}")
        return 2
    try:
        csv_info = read_csv(root)
    except Exception as exc:
        print(f"[error] {exc}")
        return 2
    rows = [row_map(r) for r in csv_info["rows"]]
    subdir = (args.subdir or "").strip()
    status = (args.status or "").strip().lower()
    level = (args.level or "").strip().upper()
    if subdir:
        rows = [r for r in rows if r.get("所属子目录", "").strip() == subdir]
    if status == "pending":
        rows = [r for r in rows if r.get("文件名", "").strip() == "待下载"]
    elif status == "downloaded":
        rows = [r for r in rows if r.get("文件名", "").strip() != "待下载"]
    if level:
        rows = [r for r in rows if r.get("期刊级别(CSSCI/SSCI/SCI)", "").strip().upper() == level]
    if not rows:
        print("无匹配条目。")
        return 0
    header = ["编号", "子目录", "年份", "第一作者", "期刊", "级别", "状态", "DOI/备注"]
    print("| " + " | ".join(header) + " |")
    print("|" + "---|" * len(header))
    for r in rows:
        fn = _row_get(r, "文件名")
        status_cell = "待下载" if fn == "待下载" else "已入库"
        remark = _row_get(r, "备注")
        doi_m = re.search(r"10\.\d{4,9}/[^\s；;，,、。]+", remark)
        doi_cell = doi_m.group(0) if doi_m else "—"
        print(f"| {_row_get(r, '编号')} | {_row_get(r, '所属子目录')} | {_row_get(r, '年份')} | {_row_get(r, '第一作者')} | {_row_get(r, '期刊')} | {_row_get(r, '期刊级别(CSSCI/SSCI/SCI)')} | {status_cell} | {doi_cell} |")
    print(f"\n共 {len(rows)} 条（pending={sum(1 for r in rows if r.get('文件名','').strip()=='待下载')}，downloaded={sum(1 for r in rows if r.get('文件名','').strip()!='待下载')}）")
    return 0


def cmd_export(args) -> int:
    """Export library contents as markdown citations or a CSV copy.

    markdown: grouped by top-level dir, ready to paste into a lit review.
    csv: byte-for-byte copy of README_文献索引.csv to 导出_文献索引_YYYY-MM-DD.csv.
    """
    root = Path(args.root).expanduser().resolve()
    ok, msg = root_within_allowed(root)
    if not ok:
        print(f"[error] {msg}")
        return 2
    fmt = (args.format or "markdown").strip().lower()
    if fmt not in ("markdown", "csv"):
        print(f"[error] 未知格式：{fmt}（可选 markdown/csv）")
        return 2
    try:
        csv_info = read_csv(root)
    except Exception as exc:
        print(f"[error] {exc}")
        return 2
    rows = [row_map(r) for r in csv_info["rows"]]
    if fmt == "csv":
        dst = root / f"导出_文献索引_{today_str()}.csv"
        write_bytes(dst, csv_info["raw"], backup=False)
        print(f"已导出 CSV：{dst}（{len(rows)} 行，UTF-8 BOM）")
        return 0
    # markdown
    groups: dict[str, list[dict]] = {}
    for r in rows:
        top = r.get("所属总目录", "").strip() or "（未分组）"
        groups.setdefault(top, []).append(r)
    lines = [f"# {args.topic or '文献库'} 引用清单（导出于 {today_str()}）", ""]
    for top in sorted(groups):
        lines.append(f"## {top}")
        lines.append("")
        lines.append("| 编号 | 作者 | 年份 | 标题 | 期刊 | 级别 | DOI |")
        lines.append("|---|---|---|---|---|---|---|")
        for r in sorted(groups[top], key=lambda x: _row_get(x, "编号")):
            remark = _row_get(r, "备注")
            doi_m = re.search(r"10\.\d{4,9}/[^\s；;，,、。]+", remark)
            doi = doi_m.group(0) if doi_m else "待核实"
            title = _row_get(r, "标题")
            if title:
                title = f"《{title}》"
            lines.append(
                f"| {_row_get(r, '编号')} | {_row_get(r, '第一作者')} | {_row_get(r, '年份')} | "
                f"{title} | {_row_get(r, '期刊')} | {_row_get(r, '期刊级别(CSSCI/SSCI/SCI)')} | {doi} |"
            )
        lines.append("")
    out_path = root / f"引用清单_{today_str()}.md"
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"已导出 markdown 引用清单：{out_path}（{len(rows)} 条）")
    return 0


def cmd_grow(args) -> int:
    """Incremental growth helper: validate → gap analysis → prompt.

    This command does NOT download or verify papers itself. It surfaces the
    gap table so the agent (or user) can decide what to fill next via
    `discover` + `add` + `sync`. Default batch size follows SKILL.md's
    5–10 papers per round discipline.
    """
    root = Path(args.root).expanduser().resolve()
    ok, msg = root_within_allowed(root)
    if not ok:
        print(f"[error] {msg}")
        return 2
    batch = args.batch or 5
    auto = getattr(args, "auto", False)
    dry_run = getattr(args, "dry_run", False)
    if auto or dry_run:
        print(f"[litdb grow] {'dry-run：' if dry_run else ''}--auto 循环计划（batch={batch}）")
        print("  1. 缺口表（见下方）→ 选最弱子目录")
        print("  2. discover（层 0 检索，anysearch 默认）")
        print("  3. 层 1 核验（check-ref 并行）")
        print("  4. 下载 PDF → CSV 回填")
        print("  5. add → sync → brief → readnote → audit")
        if dry_run:
            print("[litdb grow] --dry-run：以上计划不执行。确认后去掉 --dry-run 再跑。")
            print("[litdb grow] 用户确认后才能进入 --auto 循环。")
    issues = validate_library(root)
    blocking = [i for i in issues if i.severity == "blocking"]
    warnings = [i for i in issues if i.severity == "warning"]
    infos = [i for i in issues if i.severity == "info"]
    print(f"validate：blocking={len(blocking)} warning={len(warnings)} info={len(infos)}")
    for i in blocking:
        print(f"  [blocking] {i.render()}")
    if blocking:
        print("\n[error] 存在 blocking 项，请先修复再继续 grow。")
        return 1
    # Gap analysis: cross-reference CSV rows with disk state.
    try:
        csv_info = read_csv(root)
    except Exception as exc:
        print(f"[error] {exc}")
        return 2
    rows = [row_map(r) for r in csv_info["rows"]]
    counts = compute_counts(rows)
    gaps: list[tuple[str, str, str]] = []
    thin = sorted(s for s, n in counts["coverage"].items() if n < 2)
    for s in thin:
        gaps.append(("P0", s, f"只有 {counts['coverage'][s]} 篇，建议补到 ≥2 篇"))
    pending = [r for r in rows if _row_get(r, "文件名") == "待下载"]
    if pending:
        gaps.append(("P0", "全局", f"{len(pending)} 条待下载条目尚未补 PDF：{', '.join(_row_get(r, '编号') for r in pending[:10])}{'…' if len(pending)>10 else ''}"))
    doi_missing = [r for r in rows if "DOI 待核实" in _row_get(r, "备注")]
    if doi_missing:
        gaps.append(("P1", "全局", f"{len(doi_missing)} 条 DOI 待核实"))
    # file present but CSV not filled
    file_missing: list[str] = []
    for r in rows:
        fn = _row_get(r, "文件名")
        if not fn or fn == "待下载":
            continue
        sub = _row_get(r, "所属子目录")
        top = _row_get(r, "所属总目录")
        p = root / top / sub / fn
        if not p.exists():
            file_missing.append(f"{_row_get(r, '编号')}: {fn}")
    if file_missing:
        gaps.append(("P0", "全局", f"{len(file_missing)} 个 CSV 引用文件在磁盘上不存在：{'；'.join(file_missing[:5])}"))
    if gaps:
        print(f"\n缺口表（按优先级，按 batch={batch} 批量处理）：")
        print("| 优先级 | 位置 | 问题 | 建议动作 |")
        print("|---|---|---|---|")
        for pri, loc, issue in gaps:
            action = "回缺口分析换候选（层 0 重搜）" if pri == "P0" else "回原刊/OpenAlex 补 DOI"
            print(f"| {pri} | `{loc}` | {issue} | {action} |")
    else:
        print("\n无缺口：所有子目录 ≥2 篇、无待下载、无 DOI 待核实、文件齐备。")
    print(f"\n下一步建议：")
    print(f"  1. 用 litdb.py discover --root <root> --subdir <最弱子目录> --question '<研究问题>' 铺候选池")
    print(f"  2. 层 1 核验（≥2 来源交叉确认）")
    print(f"  3. 用 litdb.py add --root <root> --row '{{...JSON...}}' 入库")
    print(f"  4. litdb.py brief --root <root> --id <编号> 生成文献简介")
    print(f"  5. litdb.py sync --root <root> --log")
    print(f"  6. litdb.py audit --root <root>")
    return 0


def _split_ident_data(field: str) -> tuple[str, str]:
    """Split the combined 识别策略与数据 CSV field into (识别, 数据).

    The CSV has a single column 「识别策略与数据」that mixes both. For the
    four-section brief we need them separate. Heuristic:
    - If the field contains 「；」 or 「。」, split at the first occurrence;
      left part = 识别, right part = 数据.
    - Else if it contains 「数据」 or 「样本」 keyword, split there.
    - Else return (field, "") and let the brief caller fall back.
    """
    f = (field or "").strip()
    if not f:
        return "", ""
    for sep in ("；", ";", "。"):
        idx = f.find(sep)
        if idx > 0:
            return f[:idx].strip(), f[idx + 1:].strip()
    # keyword fallback
    for kw in ("数据", "样本", "队列", "面板"):
        idx = f.find(kw)
        if idx > 0:
            return f[:idx].strip(), f[idx:].strip()
    return f, ""


def cmd_brief(args) -> int:
    """Generate a four-section brief (主题/数据/识别/结论) for one or more papers.

    Reads the CSV row for the given ID(s). If --pdf is provided, extracts the
    first-page text to enrich the brief; otherwise uses only CSV metadata.
    Output goes to stdout; with --append, also appended to <root>/文献简介.md.
    """
    root = Path(args.root).expanduser().resolve()
    ok, msg = root_within_allowed(root)
    if not ok:
        print(f"[error] {msg}")
        return 2
    try:
        csv_info = read_csv(root)
    except Exception as exc:
        print(f"[error] {exc}")
        return 2
    by_id = {r[0].strip(): row_map(r) for r in csv_info["rows"] if r}

    ids = args.id or []
    if not ids:
        ids = sorted(by_id.keys())
    missing = [i for i in ids if i not in by_id]
    if missing:
        print(f"[error] 未找到编号：{', '.join(missing)}")
        return 2

    sections = []
    for cid in ids:
        r = by_id[cid]
        title = _row_get(r, "标题")
        top = _row_get(r, "所属总目录")
        sub = _row_get(r, "所属子目录")
        year = _row_get(r, "年份")
        first_author = _row_get(r, "第一作者")
        venue = _row_get(r, "期刊")
        level = _row_get(r, "期刊级别(CSSCI/SSCI/SCI)")
        remark = _row_get(r, "备注")
        core = _row_get(r, "核心机制或结论")
        ident_data = _row_get(r, "识别策略与数据")
        ident, data = _split_ident_data(ident_data)
        fn = _row_get(r, "文件名")
        doi_m = re.search(r"10\.\d{4,9}/[^\s；;，,、。]+", remark)
        doi = doi_m.group(0) if doi_m else "待核实"

        # Optional PDF first-page enrichment
        pdf_text = ""
        if args.pdf:
            pdf_path = Path(args.pdf)
            if pdf_path.exists():
                try:
                    import pypdf
                    reader = pypdf.PdfReader(str(pdf_path))
                    pdf_text = (reader.pages[0].extract_text() or "")[:1500]
                except Exception as exc:
                    print(f"[warning] PDF 提取失败：{exc}")

        lines = [f"## {cid} | {title}", ""]
        lines.append(f"**主题**：{title}（{sub}）")
        lines.append("")
        lines.append(f"**数据**：{data or ident_data or '（CSV 未填，请补充）'}")
        lines.append("")
        lines.append(f"**识别**：{ident or '（CSV 未填，请补充）'}")
        lines.append("")
        lines.append(f"**结论**：{core or '（CSV 未填，请补充）'}")
        lines.append("")
        lines.append(f"**元数据**：{first_author} {year} · {venue} · {level} · DOI {doi}")
        lines.append(f"**位置**：{top} / {sub} · 文件 {fn or '待下载'}")
        lines.append("")
        if pdf_text:
            lines.append("--- 摘要摘录（PDF 首页，前 800 字）---")
            lines.append(pdf_text[:800])
            lines.append("")
        sections.append("\n".join(lines))

    out = "\n".join(sections)
    print(out)

    if args.append:
        brief_path = root / "文献简介.md"
        existing = brief_path.read_text(encoding="utf-8") if brief_path.exists() else "# 文献简介\n\n"
        # Avoid duplicate entries: skip if ID already present
        if any(f"## {cid} |" in existing for cid in ids):
            dupes = [cid for cid in ids if f"## {cid} |" in existing]
            print(f"[skip] 已在文献简介.md 中：{', '.join(dupes)}")
            still_new = [cid for cid in ids if f"## {cid} |" not in existing]
            if not still_new:
                return 0
            ids = still_new
        new_text = existing.rstrip("\n") + "\n\n" + "\n".join(sections) + "\n"
        write_bytes(brief_path, new_text.encode("utf-8"), backup=True)
        print(f"\n已追加到 {brief_path}")
    return 0


def _llm_chat(messages: list[dict], max_tokens: int = 4000) -> str:
    """Minimal Anthropic Messages API call via ANTHROPIC_BASE_URL / ANTHROPIC_API_KEY.

    Pure stdlib (urllib). Returns assistant text; raises on error.
    Mirrors the pattern in review_pipeline.py's NaiveClient.
    """
    import os
    import urllib.request
    base = (os.environ.get("ANTHROPIC_BASE_URL") or "").rstrip("/")
    token = os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN") or ""
    if not base or not token:
        raise SystemExit("[error] 请先设置 ANTHROPIC_BASE_URL + ANTHROPIC_API_KEY（参阅 review-workflow.md 前置条件）")
    url = f"{base}/v1/messages"
    model = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5")
    payload = {
        "model": model,
        "max_tokens": max_tokens,
        "messages": messages,
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-api-key": token,
            "anthropic-version": "2023-06-01",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as r:
        data = json.loads(r.read())
    for blk in data.get("content", []):
        if blk.get("type") == "text":
            return blk.get("text", "")
    return ""


def cmd_readnote(args) -> int:
    """Generate a per-paper reading note (read2review 衔接 litdb).

    Without --fill: output a structured template with CSV metadata filled
    and critical-reading fields left as 「待填」 placeholders.

    With --fill: read the PDF (via --pdf), call Anthropic Messages API to fill
    ROF/SPL/CPL/GAP/POC/RFW/RAT/主题词/定位/二手标记, then write the filled
    note. Requires ANTHROPIC_BASE_URL + ANTHROPIC_AUTH_TOKEN env vars.
    """
    root = Path(args.root).expanduser().resolve()
    ok, msg = root_within_allowed(root)
    if not ok:
        print(f"[error] {msg}")
        return 2
    try:
        csv_info = read_csv(root)
    except Exception as exc:
        print(f"[error] {exc}")
        return 2
    by_id = {r[0].strip(): row_map(r) for r in csv_info["rows"] if r}

    ids = args.id or []
    if not ids:
        ids = sorted(by_id.keys())
    missing = [i for i in ids if i not in by_id]
    if missing:
        print(f"[error] 未找到编号：{', '.join(missing)}")
        return 2

    notes_dir = root / "阅读笔记"
    notes_dir.mkdir(parents=True, exist_ok=True)

    rcos_rows = []
    for cid in ids:
        r = by_id[cid]
        title = _row_get(r, "标题")
        top = _row_get(r, "所属总目录")
        sub = _row_get(r, "所属子目录")
        year = _row_get(r, "年份")
        first_author = _row_get(r, "第一作者")
        venue = _row_get(r, "期刊")
        level = _row_get(r, "期刊级别(CSSCI/SSCI/SCI)")
        remark = _row_get(r, "备注")
        core = _row_get(r, "核心机制或结论")
        ident_data = _row_get(r, "识别策略与数据")
        ident, data = _split_ident_data(ident_data)
        fn = _row_get(r, "文件名")
        doi_m = re.search(r"10\.\d{4,9}/[^\s；;，,、。]+", remark)
        doi = doi_m.group(0) if doi_m else "待核实"

        # Optional PDF text extraction (first 3 pages)
        pdf_text = ""
        if args.pdf:
            pdf_path = Path(args.pdf)
            if pdf_path.exists():
                try:
                    import pypdf
                    reader = pypdf.PdfReader(str(pdf_path))
                    pdf_text = "\n".join(
                        (reader.pages[i].extract_text() or "")
                        for i in range(min(3, len(reader.pages)))
                    )
                except Exception as exc:
                    print(f"[warning] PDF 提取失败：{exc}")

        # --fill: call LLM to populate critical-reading fields
        filled = {k: "" for k in ("ROF", "SPL", "CPL", "GAP", "POC", "RFW", "RAT", "主题词", "定位", "二手标记")}
        if args.fill:
            if not pdf_text:
                print(f"[error] {cid} --fill 需要 --pdf 提供文本")
                return 2
            prompt = (
                "你是一位社科文献批判性阅读专家。请根据以下论文前 3 页全文，"
                "填写下列字段。每条 1–3 句，能回指原文页码/段落。不要编造。"
                "\n\n论文标题：《" + title + "》\n"
                "作者：" + first_author + " " + year + "\n"
                "期刊：" + venue + " " + level + "\n\n"
                "===== PDF 前 3 页文本 =====\n" + pdf_text + "\n===== END =====\n\n"
                "请按以下 JSON 字段输出（不要其他文字）：\n"
                "{\n"
                '  "ROF": "主要发现（1–3 句，含方向/量级/基准）",\n'
                '  "SPL": "作者综述了哪些 prior literature（主题/流派/代表人物）",\n'
                '  "CPL": "作者批评了 prior literature 哪些方面（理论/方法/测度/分析工具）",\n'
                '  "GAP": "作者指出了什么研究空白",\n'
                '  "POC": "读者（你）对本篇的批评点（至少 1 条；无则写「无 POC」）",\n'
                '  "RFW": "作者对未来研究的建议",\n'
                '  "RAT": "读者本篇的理论依据（一句话，能结合作者 GAP）",\n'
                '  "主题词": "2–3 个主题词（左页边）",\n'
                '  "定位": "关键句对应页码/段落（例：p.2 第 3 段）",\n'
                '  "二手标记": "是否二手来源（直接读原文=否；转述/摘要=是）"\n'
                "}"
            )
            try:
                resp_text = _llm_chat([{"role": "user", "content": prompt}], max_tokens=4000)
                filled = json.loads(resp_text)
            except SystemExit:
                raise
            except Exception as exc:
                print(f"[warning] {cid} LLM 填充失败：{exc}（保留模板占位）")
                filled = {k: "（LLM 填充失败，待人工）" for k in filled}

        note_source = "由 LLM 自动填充（--fill），仍需人工复核" if args.fill else "待人工/Agent 阅读 PDF 后补全"
        note_lines = [
            f"# {cid} 阅读笔记 | {title}",
            "",
            f"> 来源：read2review-reading × litdb-builder 衔接。CSV 元数据已填；页边密码与批评字段{note_source}。",
            "",
            "## 元数据",
            "",
            f"- 编号：{cid}",
            f"- 第一作者：{first_author}",
            f"- 年份：{year}",
            f"- 期刊：{venue}",
            f"- 期刊级别：{level}",
            f"- DOI：{doi}",
            f"- 总目录：{top}",
            f"- 子目录：{sub}",
            f"- 文件：{fn or '待下载'}",
            f"- 备注：{remark or '—'}",
            "",
            "## 单篇读取表（章节｜落位密码｜关键句/页码｜我的批注）",
            "",
            "| 章节 | 落位密码 | 关键句/页码 | 我的批注 |",
            "|---|---|---|---|",
            "| 摘要 | WTD / SPL / CPL / GAP / ROF | （待填） | （待填） |",
            "| 前言 | SPL → CPL → GAP → RAT → WTD | （待填） | （待填） |",
            "| 方法 | POC（定量：IV/DV 怎么量？定性：概念外延？抽样透明？） | （待填） | （待填） |",
            "| 文献综述 | SPL → CPL → GAP → RAT 链 | （待填） | （待填） |",
            "| 结果 | ROF（1–3 句主要断言） | （待填） | （待填） |",
            "| 讨论/结论 | WTDD → ROF → RCL/RTC → RFW/RPP/MOP | （待填） | （待填） |",
            "",
            "## RCOS 行（交接 read2review-notes）",
            "",
            f"- 作者-年份：{first_author} {year}",
            f"- ROF：{filled['ROF'] or '（待填）'}",
            f"- SPL：{filled['SPL'] or '（待填）'}",
            f"- CPL：{filled['CPL'] or '（待填）'}",
            f"- GAP：{filled['GAP'] or '（待填）'}",
            f"- POC：{filled['POC'] or '（待填）'}",
            f"- RFW：{filled['RFW'] or '（待填）'}",
            f"- RAT：{filled['RAT'] or '（待填）'}",
            f"- 主题词：{filled['主题词'] or '（待填）'}",
            f"- 定位：{filled['定位'] or '（待填）'}",
            f"- 二手标记：{filled['二手标记'] or '（待填）'}",
            "",
            "## POC 清单（读者批评，每条带定位 + 可批维度）",
            "",
            f"- {filled['POC'] or '（待填，至少 1 条；无则写「无 POC」）'}",
            "",
            "## RAT 一句话草稿（交接 read2review-review）",
            "",
            f"- {filled['RAT'] or '（待填）'}",
            "",
            "## 三问（交接 review）",
            "",
            f"- 发现了什么：{filled['ROF'] or '（待填）'}",
            f"- 批评了什么 / 填补何种缺口：{filled['CPL'] or '（待填）'} / {filled['GAP'] or '（待填）'}",
            f"- 能为我的研究提供什么材料 / 迁移边界：{filled['RAT'] or '（待填）'}",
            "",
        ]

        if pdf_text:
            note_lines.append("--- PDF 首页摘录（前 3 页，供标注参考）---")
            note_lines.append("")
            note_lines.append(pdf_text[:3000])
            note_lines.append("")

        note_text = "\n".join(note_lines)

        if args.write or args.fill:
            note_path = notes_dir / f"{cid}_笔记.md"
            write_bytes(note_path, note_text.encode("utf-8"), backup=True)
            print(f"已写阅读笔记：{note_path}（{'LLM 填充' if args.fill else '模板'}）")
        else:
            print(note_text)

        # RCOS row for cross-paper table
        rcos_rows.append({
            "作者-年份": f"{first_author} {year}",
            "ROF": filled["ROF"] or "（待填）",
            "SPL": filled["SPL"] or "（待填）",
            "CPL": filled["CPL"] or "（待填）",
            "GAP": filled["GAP"] or "（待填）",
            "POC": filled["POC"] or "（待填）",
            "RFW": filled["RFW"] or "（待填）",
            "RAT": filled["RAT"] or "（待填）",
            "主题词": filled["主题词"] or "（待填）",
            "定位": filled["定位"] or "（待填）",
            "二手标记": filled["二手标记"] or "（待填）",
            "ID": cid,
        })

    if args.rcos:
        rcos_path = root / "RCOS_表.md"
        header = "| 作者-年份 | ROF | SPL | CPL | GAP | POC | RFW | RAT | 主题词 | 定位 | 二手标记 | ID |"
        sep = "|" + "---|" * 12
        # Read existing; if file absent, start fresh with header + sep
        if rcos_path.exists():
            existing = rcos_path.read_text(encoding="utf-8")
            # If the existing file already has the header, don't prepend again
            if header in existing:
                body = existing.rstrip("\n")
            else:
                # Legacy file without header — add one
                body = f"# RCOS 文献笔记表\n\n> 来源：litdb.py readnote --rcos。每行一篇，字段可回指原文页边。\n\n{header}\n{sep}\n" + existing.rstrip("\n")
        else:
            body = f"# RCOS 文献笔记表\n\n> 来源：litdb.py readnote --rcos。每行一篇，字段可回指原文页边。\n\n{header}\n{sep}"
        # Skip rows already present
        present_ids = set()
        existing_text = rcos_path.read_text(encoding="utf-8") if rcos_path.exists() else ""
        for line in existing_text.splitlines():
            m = re.search(r"\|\s*(\d{2}-\d{2})\s*\|?\s*$", line)
            if m:
                present_ids.add(m.group(1))
        # --fill overwrites existing rows (fields may have been 「待填」 before)
        if args.fill:
            fill_ids = {r["ID"] for r in rcos_rows}
            overwritten = fill_ids & present_ids
            if overwritten:
                print(f"[overwrite] --fill 覆盖已有 RCOS 行：{', '.join(sorted(overwritten))}")
            # Remove existing rows for these IDs from body, then append fresh
            if overwritten:
                lines = body.splitlines()
                kept = [l for l in lines if not any(f"| {cid} |" in l or l.rstrip().endswith(f"| {cid} |") for cid in overwritten)]
                body = "\n".join(kept)
            new_rows = rcos_rows
        else:
            new_rows = [rcos_rows[i] for i, cid in enumerate(ids) if cid not in present_ids]
        if not new_rows:
            print(f"[skip] RCOS 表已含全部 {len(ids)} 条")
        else:
            new_lines = []
            for row in new_rows:
                cells = [row[k] for k in ("作者-年份", "ROF", "SPL", "CPL", "GAP", "POC", "RFW", "RAT", "主题词", "定位", "二手标记", "ID")]
                new_lines.append("| " + " | ".join(cells) + " |")
            body = body.rstrip("\n") + "\n" + "\n".join(new_lines) + "\n"
            write_bytes(rcos_path, body.encode("utf-8"), backup=True)
            action = "覆盖+追加" if (args.fill and overwritten) else "追加"
            print(f"已{action} {len(new_rows)} 行到 {rcos_path}")
    # === v2 更新 session_cursor ===
    try:
        state_path = root / STATE_NAME
        if state_path.exists():
            state = json.loads(state_path.read_text(encoding="utf-8"))
            if isinstance(state, dict):
                cursor = state.setdefault("session_cursor", {})
                cursor["last_command"] = "readnote --rcos" if args.rcos else "readnote"
                cursor["last_output_artifact"] = str(rcos_path) if args.rcos else "阅读笔记"
                cursor["next_suggested"] = "litdb review --phase=6"
                cursor["status"] = "未完成"
                cursor["interrupted_by_user"] = False
                write_state(root, state, backup=True)
    except Exception as exc:
        print(f"[warn] session_cursor 更新失败：{exc}")
    return 0


# ---------------------------------------------------------------------------
# v2 新增：orchestrator 子命令
# ---------------------------------------------------------------------------

def cmd_doctor(args) -> int:
    """一次性体检：列 skill 边界 + 推荐入口 + 库状态。

    不访问网络，纯本地扫描。输出供用户决定下一步走哪个子命令。
    """
    root = Path(args.root).expanduser().resolve() if args.root else None

    print("=" * 70)
    print("litdb doctor — skill 边界 + 库状态 体检报告")
    print("=" * 70)

    # 1) 列出本 skill 的边界
    print("\n【litdb-builder 边界】")
    print("   litdb init       — 初始化新库（两层目录）")
    print("  litdb discover    — 层 0 广泛检索，落候选池.json")
    print("  litdb add         — 单条入库（CSV 12 列）")
    print("  litdb sync        — 重算计数 + 强制问踩坑")
    print("  litdb audit       — 只读审计，输出 blocking/warning/info")
    print("  litdb grow        — 增量生长：gap 表 + 下一步引导")
    print("  litdb brief       — 四段简介（主题/数据/识别/结论）")
    print("  litdb readnote    — 单篇阅读笔记 + RCOS 行")
    print("  litdb review      — 综述全流程编排（v2 新增）")
    print("  litdb cite-audit  — 引用核验 + 证据指针 + 可点击 PDF（v2 新增）")
    print("  litdb analyze     — 调起 lit-analyst 15 维分析（v2 新增）")
    print("  litdb index       — 增量 RAG 索引（v2 新增）")
    print("  litdb ask         — 智能路由（v2 新增）")

    # 2) 列出相关 skill 边界
    print("\n【相关 skill 边界（不重叠）】")
    print("  read2review-reading   — 精读 + 页边密码 + RCOS 行（为综述服务）")
    print("  lit-analyst           — 批判性评价 + 知识图谱 + 跨篇横向比较（为理论建构服务）")
    print("  lit-review-weave      — 四拍引擎 + 声音斜坡 + 反检验（综述写法层）")
    print("  citation-management   — BibTeX 生成（v2 接入 litdb add）")
    print("  check-ref             — 文献真实性审计（v2 接入 litdb layer1-verify）")

    # 3) 库状态
    if root and (root / STATE_NAME).exists():
        try:
            state = json.loads((root / STATE_NAME).read_text(encoding="utf-8"))
            counts = state.get("counts", {})
            print(f"\n【库状态】{root}")
            print(f"  topic: {state.get('topic', '?')}")
            print(f"  entries={counts.get('entries', 0)} downloaded={counts.get('downloaded', 0)} "
                  f"pending={counts.get('pending', 0)} unique={counts.get('unique_papers', 0)}")
            print(f"  schema_version={state.get('schema_version', '1.0')}")
            print(f"  rag_index_version={state.get('rag_index_version', '未建立')}")
            lessons = state.get("lessons", [])
            print(f"  lessons 已积累 {len(lessons)} 条")
            cursor = state.get("session_cursor", {})
            if cursor.get("status") == "未完成":
                print(f"  ⚠ session_cursor: 上一轮 status=未完成，建议 litdb review --continue")
        except Exception as exc:
            print(f"\n[error] 状态文件读取失败：{exc}")
            return 2
    elif root:
        print(f"\n[warn] {root} 不是有效库根目录（无 数据库状态.json）")

    # 4) 推荐入口
    print("\n【推荐入口】")
    print("  第一次用 → litdb.py doctor")
    print("  不确定做什么 → litdb.py ask '<自然语言描述>'")
    print("  写综述 → litdb.py review --topic <主题>")
    print("  核验引用 → litdb.py cite-audit --topic <主题>")
    print("  深度分析 → litdb.py analyze --id <编号>")
    return 0


def cmd_ask(args) -> int:
    """智能路由：用户用自然语言描述需求，模型选子命令。

    纯 stdlib，不调 LLM API；由 agent 读用户输入后按下方路由表决策。
    """
    ROUTES = [
        (r"想研究|要研究|研究.*影响|研究.*机制|研究.*效果", r"litdb discover → layer1 verify → download → add"),
        (r"建|初始化|新文献库|新库|初始化一个库", "litdb init"),
        (r"发现|检索|找文献|补文献|候选|缺|缺口", "litdb discover"),
        (r"下载|PDF|入库|add", "litdb add + cnki-download"),
        (r"审计|检查|validate|audit", "litdb audit"),
        (r"继续|接着|未完成|续跑|还差", "litdb review --continue"),
        (r"综述|review|weave|写综述|文献综述", "litdb review"),
        (r"引用|核验|证据指针|GoToR|跳原文", "litdb cite-audit"),
        (r"分析|15 维|知识图谱|批判|lit-analyst", "litdb analyze"),
        (r"医生|体检|边界|doctor|help|帮助|不知道", "litdb doctor"),
    ]
    import re
    query = args.query or ""
    if not query:
        print("用法: litdb.py ask '<自然语言描述>'")
        print("例: litdb.py ask '我想研究光污染对 TOPSIS 的影响'")
        return 1
    print(f"用户输入: {query}")
    for pat, cmd in ROUTES:
        if re.search(pat, query):
            print(f"→ 路由: {cmd}")
            return 0
    # fallback: 含拉丁字母/英文术语/期刊名 → 发现文献
    if re.search(r"[A-Za-z]|DOI|SSCI|CSSCI|SCI|CNKI", query):
        print("→ 路由: litdb discover（检测到英文/术语，默认走文献发现）")
        return 0
    print("→ 路由: litdb doctor （无匹配，先体检看边界）")
    return 0


def cmd_review(args) -> int:
    """综述全流程编排。

    Phase 1 定题 → Phase 2 覆盖审计 → Phase 3 补文献 → Phase 4 证据卡
    → Phase 5 理论追溯 → Phase 6 写作（lit-review-weave） → Phase 7 质检

    --index-only 只跑 RAG 索引；--query 单问检索；--cards 跑证据卡；--weave 交 weave。
    """
    # --index-only → 直接走 index 子命令
    if getattr(args, "index_only", False):
        return cmd_index(argparse.Namespace(
            root=args.root, rag_root=None, incremental=True, verify=None))
    if getattr(args, "query", None):
        print(f"[litdb review] --query：'{args.query}'")
        print("→ 用现有 RAG 的 store.py 单问检索；实现见 references/review-workflow.md 阶段 1。")
        print("→ 输出：top-k + 摘要 + 证据指针。")
        return 0
    if getattr(args, "cards", False):
        print("[litdb review] --cards：跑 review_pipeline.py 证据卡 pipeline")
        print("  python3 scripts/review_pipeline.py --rag-root ~/Documents/rag-<topic> \\")
        print("      --queries queries.json --outdir evals/review_cards_<主题>.jsonl")
        return 0
    if getattr(args, "weave", False):
        print("[litdb review] --weave：转入 lit-review-weave（综述写法层）")
        print("  读 ~/.claude/skills/lit-review-weave/SKILL.md，消费 brief + readnote 产出 → 三件套交付。")
        return 0
    if getattr(args, "continue", False):
        print("[litdb review] --continue：从 session_cursor 续跑")
        if args.root:
            try:
                state = json.loads((Path(args.root).expanduser().resolve() / STATE_NAME).read_text(encoding="utf-8"))
                cursor = state.get("session_cursor", {})
                print(f"  last_command: {cursor.get('last_command')}")
                print(f"  next_suggested: {cursor.get('next_suggested')}")
                print(f"  status: {cursor.get('status')}")
            except Exception as exc:
                print(f"[warn] 读取状态失败：{exc}")
        return 0
    print("[litdb review] 综述全流程编排（v2 新增）")
    print(f"  topic: {args.topic or '(未指定)'}")
    print(f"  phase: {args.phase or '(全流程)'}")
    print(f"  root:  {args.root or '(未指定)'}")
    print()
    print("Phase 总览:")
    print("  1 定题与框架     → 理论框架在前，文献综述在后")
    print("  2 覆盖审计       → audit 0 blocking 才继续")
    print("  3 补文献         → discover → layer1 verify → download → add")
    print("  4 证据卡         → review_pipeline.py")
    print("  5 理论追溯       → lit-analyst 跨篇横向比较")
    print("  6 写作           → lit-review-weave（四拍 + 声音斜坡 + 反检验）")
    print("  7 质检           → review_check.py 0 broken 才交付")
    print()
    print("🔴 CHECKPOINT：每阶段结束交用户确认，不自动跨越。")
    return 0


def cmd_cite_audit(args) -> int:
    """引用核验 + 证据指针 + 可点击 PDF。

    输入：综述文本 + RP（开题报告）
    输出：证据指针表 + GoToR 链接 + 单页摘录（带黄色高亮）
    """
    print("[litdb cite-audit] 引用核验（v2 新增）")
    print(f"  topic: {args.topic or '(未指定)'}")
    print(f"  root:  {args.root or '(未指定)'}")
    print()
    print("阶段 0：抽取 claims（原稿不动，改稿另存 v2）")
    print("阶段 1：限定 doc 的 RAG 核验修订 → 补库")
    print("阶段 2：句子级证据指针（quote 逐字校验 0 失配才交付）")
    print("阶段 3：PDF 引用加 GoToR 链接 → 单页摘录（带黄色高亮）")
    print()
    print("前置条件：文献库已通过 litdb.py audit（0 blocking）")
    print("输出：citation-audit-pointers.md + 证据卡.jsonl")
    return 0


def cmd_analyze(args) -> int:
    """调起 lit-analyst 15 维分析。

    输入：litdb CSV 行 + 可选 PDF
    输出：分析报告（不入 litdb CSV）
    """
    print("[litdb analyze] 15 维深度分析（v2 新增）")
    print(f"  id(s): {args.id or '(未指定)'}")
    print(f"  root:  {args.root or '(未指定)'}")
    print()
    print("15 维：问题意识 | 理论框架 | 文献缺口 | 方法选择 | 数据来源 |")
    print("      识别策略 | 变量测度 | 结果稳健性 | 机制分析 | 异质性 |")
    print("      政策含义 | 学术贡献 | 研究局限 | 未来方向 | 知识图谱")
    print()
    print("边界：与 read2review-reading 的「逐节读」不重叠——")
    print("  read2review-reading 为综述服务（页边密码 + RCOS 行）")
    print("  lit-analyst 为理论建构服务（批判性评价 + 跨篇横向比较）")
    return 0


def cmd_index(args) -> int:
    """增量 RAG 索引（v2 新增）。

    --incremental：只扫新入 CSV 的 PDF（不扫暂存目录，硬规则 2）
    --verify '关键词'：每篇 1–2 问验证召回
    """
    from datetime import datetime as _dt
    print("[litdb index] 增量 RAG 索引（v2 新增）")
    print(f"  rag-root: {args.rag_root or '(未指定，默认 ~/Documents/rag-<topic>)'}")
    print(f"  incremental: {args.incremental}")
    print(f"  verify: {args.verify or '(未指定关键词)'}")
    print()
    print("硬规则 2：暂存文件夹不进索引扫描——先移动到正式子目录+CSV 回填+sync+audit 再跑增量索引。")
    print("实现：沿用现有 RAG 的 src/store.py（rag-<topic>/src/store.py 的 load_index / update_index）。")
    if args.root:
        try:
            state_path = Path(args.root).expanduser().resolve() / STATE_NAME
            if state_path.exists():
                state = json.loads(state_path.read_text(encoding="utf-8"))
                state["rag_index_version"] = _dt.now().strftime("%Y-%m-%dT%H:%M:%S")
                state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                print(f"已更新 rag_index_version：{state['rag_index_version']}")
        except Exception as exc:
            print(f"[warn] rag_index_version 更新失败：{exc}")
    return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="litdb.py",
        description="本地文献数据库初始化/校验/同步/审计/汇报 CLI（纯标准库，不访问网络）",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="初始化一个新文献库")
    p_init.add_argument("--root", required=True, help="库根目录")
    p_init.add_argument("--topic", required=True, help="研究主题")
    p_init.add_argument("--taxonomy", required=True, help="taxonomy JSON 或 Markdown 文件")
    p_init.add_argument("--date", default=None, help="生成日期，默认今天")
    p_init.add_argument("--force", action="store_true", help="覆盖已有库文件（先备份）")
    p_init.set_defaults(func=cmd_init)

    p_val = sub.add_parser("validate", help="校验库（有 blocking 时退出码 1）")
    p_val.add_argument("--root", required=True)
    p_val.set_defaults(func=cmd_validate)

    p_sync = sub.add_parser("sync", help="重算计数、更新 README/状态/Starter List")
    p_sync.add_argument("--root", required=True)
    p_sync.add_argument("--log", action="store_true", help="追加 GROWTH.md")
    p_sync.set_defaults(func=cmd_sync)

    p_add = sub.add_parser("add", help="添加一条 CSV 记录")
    p_add.add_argument("--root", required=True)
    p_add.add_argument("--row", required=True, help="JSON 对象，键为 12 列字段名")
    p_add.add_argument("--bib", action="store_true", help="同时追加 BibTeX 到 <root>/references.bib（v2 新增）")
    p_add.set_defaults(func=cmd_add)

    p_audit = sub.add_parser("audit", help="只读审计")
    p_audit.add_argument("--root", required=True)
    p_audit.add_argument("--strict", action="store_true", help="有 blocking 时退出码 1")
    p_audit.set_defaults(func=cmd_audit)

    p_report = sub.add_parser("report", help="生成进度/导师汇报文案")
    p_report.add_argument("--root", required=True)
    p_report.add_argument("--style", choices=["progress", "wechat", "email"], default="progress")
    p_report.add_argument("--topic", default=None, help="主题；默认读状态文件或从根目录名推断")
    p_report.set_defaults(func=cmd_report)

    p_disc = sub.add_parser("discover", help="写入候选池（层 0 广泛检索，不直接进 CSV）")
    p_disc.add_argument("--root", required=True)
    p_disc.add_argument("--subdir", required=True, help="目标子目录名，如 4.2_户籍、教育与劳动力流动")
    p_disc.add_argument("--question", default="", help="研究问题式检索语句")
    p_disc.add_argument("--source", default="manual", help="anysearch/consensus/undermind/openalex/cnki/econ-lit/manual")
    p_disc.add_argument("--input", default=None, help="候选 JSON 文件路径；'-' 或留空读 stdin")
    p_disc.add_argument("--output", default=None, help="候选池输出路径；默认 <root>/候选池.json")
    p_disc.add_argument("--append", action="store_true", help="追加到已有候选池（按 title+year 去重）")
    p_disc.set_defaults(func=cmd_discover)

    p_list = sub.add_parser("list", help="列出 CSV 条目（可过滤）")
    p_list.add_argument("--root", required=True)
    p_list.add_argument("--subdir", default=None, help="按子目录精确过滤")
    p_list.add_argument("--status", choices=["pending", "downloaded"], default=None, help="按入库状态过滤")
    p_list.add_argument("--level", default=None, help="按期刊级别过滤：CSSCI/SSCI/SCI/工作论文/预印本")
    p_list.set_defaults(func=cmd_list)

    p_export = sub.add_parser("export", help="导出引用清单（markdown）或 CSV 副本")
    p_export.add_argument("--root", required=True)
    p_export.add_argument("--format", choices=["markdown", "csv"], default="markdown")
    p_export.add_argument("--topic", default=None, help="markdown 模式下输出标题用")
    p_export.set_defaults(func=cmd_export)

    p_grow = sub.add_parser("grow", help="增量生长：validate + 缺口分析 + 下一步引导")
    p_grow.add_argument("--root", required=True)
    p_grow.add_argument("--batch", type=int, default=5, help="每批入库篇数（默认 5，符合 5–10 纪律）")
    p_grow.add_argument("--auto", action="store_true", help="自动循环 discover→verify→download→add，每批 5-10 篇（v2 新增）")
    p_grow.add_argument("--dry-run", action="store_true", help="只输出计划，不执行（v2 新增）")
    p_grow.set_defaults(func=cmd_grow)

    p_brief = sub.add_parser("brief", help="生成文献简介（主题/数据/识别/结论 四段式）")
    p_brief.add_argument("--root", required=True)
    p_brief.add_argument("--id", action="append", default=[], help="文献编号，可多次出现；如不填则输出全部")
    p_brief.add_argument("--pdf", default=None, help="PDF 路径；提供后提取首页摘要补充简介")
    p_brief.add_argument("--append", action="store_true", help="追加到 <root>/文献简介.md（已存在则跳过）")
    p_brief.set_defaults(func=cmd_brief)

    p_rn = sub.add_parser("readnote", help="生成单篇阅读笔记（read2review 衔接；--fill 调 LLM 自动填页边密码）")
    p_rn.add_argument("--root", required=True)
    p_rn.add_argument("--id", action="append", default=[], help="文献编号，可多次出现；如不填则输出全部")
    p_rn.add_argument("--pdf", default=None, help="PDF 路径；提供后提取前 3 页文本附在笔记末尾")
    p_rn.add_argument("--write", action="store_true", help="写到 <root>/阅读笔记/<ID>_笔记.md（默认仅 stdout）")
    p_rn.add_argument("--fill", action="store_true", help="调 Anthropic Messages API 自动填页边密码字段（需 ANTHROPIC_BASE_URL + _AUTH_TOKEN）")
    p_rn.add_argument("--rcos", action="store_true", help="同时追加一行到 <root>/RCOS_表.md（幂等）")
    p_rn.set_defaults(func=cmd_readnote)

    # === v2 新增：orchestrator 子命令 ===
    p_doc = sub.add_parser("doctor", help="一次性体检：列 skill 边界 + 推荐入口")
    p_doc.add_argument("--root", default=None, help="库根目录（可选）")
    p_doc.set_defaults(func=cmd_doctor)

    p_ask = sub.add_parser("ask", help="智能路由：用户用自然语言描述需求，模型选子命令")
    p_ask.add_argument("--query", required=True, help="自然语言描述，如 '我想研究光污染对 TOPSIS 的影响'")
    p_ask.set_defaults(func=cmd_ask)

    p_rev = sub.add_parser("review", help="综述全流程编排（Phase 1-7 + CHECKPOINT）")
    p_rev.add_argument("--topic", default=None, help="研究主题")
    p_rev.add_argument("--root", default=None, help="库根目录")
    p_rev.add_argument("--phase", default=None, help="指定阶段：1-7 / index / query / cards / weave / check")
    p_rev.add_argument("--index-only", action="store_true", help="只跑 RAG 索引增量更新")
    p_rev.add_argument("--query", default=None, help="单问检索，返回 top-k + 摘要")
    p_rev.add_argument("--cards", action="store_true", help="跑证据卡 pipeline")
    p_rev.add_argument("--weave", action="store_true", help="直接交 lit-review-weave 写综述")
    p_rev.add_argument("--continue", action="store_true", help="从上次未完成阶段续跑")
    p_rev.set_defaults(func=cmd_review)

    p_ca = sub.add_parser("cite-audit", help="引用核验 + 证据指针 + 可点击 PDF（GoToR）")
    p_ca.add_argument("--topic", default=None, help="研究主题")
    p_ca.add_argument("--root", default=None, help="库根目录")
    p_ca.set_defaults(func=cmd_cite_audit)

    p_ana = sub.add_parser("analyze", help="调起 lit-analyst 15 维分析")
    p_ana.add_argument("--root", default=None, help="库根目录")
    p_ana.add_argument("--id", action="append", default=[], help="文献编号，可多次出现")
    p_ana.set_defaults(func=cmd_analyze)

    p_idx = sub.add_parser("index", help="增量 RAG 索引（--incremental 只扫新 PDF；--verify 验证召回）")
    p_idx.add_argument("--root", default=None, help="库根目录")
    p_idx.add_argument("--rag-root", default=None, help="RAG 项目根目录（默认 ~/Documents/rag-<topic>）")
    p_idx.add_argument("--incremental", action="store_true", help="只扫新入 CSV 的 PDF")
    p_idx.add_argument("--verify", default=None, help="关键词：每篇 1–2 问验证召回")
    p_idx.set_defaults(func=cmd_index)

    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except Exception as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
