#!/usr/bin/env python3
"""Evidence-card batch generator for lit-review-rag workflow.

Reads a queries JSON, retrieves top-k chunks per query from the local RAG,
generates an audited answer card per query, and appends each card as one
JSONL line (crash-safe; --offset to resume).

Usage:
    python3 review_pipeline.py \
        --rag-root ~/Documents/rag-<topic> \
        --queries queries.json \
        --outdir evals/review_cards_<topic>.jsonl \
        [--offset N] [--limit N] [--top-k 6] [--max-tokens 2500]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT_RAG = None


def bootstrap(rag_root: Path):
    """Insert RAG src into sys.path so store/retriever/generate/audit import."""
    global ROOT_RAG
    ROOT_RAG = rag_root.resolve()
    src = ROOT_RAG / "src"
    if not src.is_dir():
        raise SystemExit(f"[error] RAG src not found: {src}")
    sys.path.insert(0, str(src))


def load_queries(path: Path, offset: int, limit: int | None):
    data = json.loads(path.read_text(encoding="utf-8"))
    items = data if isinstance(data, list) else data.get("queries", [])
    if offset:
        items = items[offset:]
    if limit:
        items = items[:limit]
    return items


def is_note_chunk(c: dict) -> bool:
    """Reading notes / Zotero cards are not evidence."""
    text = (c.get("text", "") + c.get("section", "") + c.get("authors", ""))
    return any(m in text for m in ("Zotero", "二手", "精读笔记", "逐句贴码"))


def is_abstract_only(c: dict) -> bool:
    return "ABSTRACT_ONLY" in (c.get("source_file", "") or "")


def card_record(item: dict, answer: str, chunks: list[dict], audit: dict,
                latency: float, model: str) -> dict:
    docs = sorted({c.get("doc_id", "?") for c in chunks})
    refs = []
    for c in chunks:
        refs.append({
            "doc_id": c.get("doc_id"),
            "authors": c.get("authors"),
            "year": c.get("year"),
            "title": c.get("title"),
            "section": c.get("section"),
            "page_start": c.get("page_start"),
            "page_end": c.get("page_end"),
            "source_file": c.get("source_file"),
            "abstract_only": is_abstract_only(c),
        })
    return {
        "tag": item.get("tag", ""),
        "section": item.get("section", ""),
        "question": item["question"],
        "answer": answer,
        "citation_precision": audit.get("citation_precision", 0.0),
        "unsupported": audit.get("unsupported_citations", []),
        "missing_refs": audit.get("missing_reference_numbers", []),
        "retrieved_docs": docs,
        "refs": refs,
        "latency_s": round(latency, 1),
        "model": model,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rag-root", required=True)
    ap.add_argument("--queries", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--offset", type=int, default=0)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--top-k", type=int, default=6)
    ap.add_argument("--max-tokens", type=int, default=2500)
    args = ap.parse_args(argv)

    bootstrap(Path(args.rag_root))
    from store import load_index
    from retriever import Retriever
    from embeddings import embed_texts
    from generate import NaiveClient
    from audit import audit_answer

    items = load_queries(Path(args.queries), args.offset, args.limit)
    if not items:
        raise SystemExit("[error] no queries to run")

    out_path = Path(args.outdir)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    chunks_all, emb, state = load_index(str(ROOT_RAG))
    ret = Retriever(chunks_all, emb)
    client = NaiveClient()

    done_tags = set()
    if out_path.exists():
        for line in out_path.read_text(encoding="utf-8").splitlines():
            try:
                done_tags.add(json.loads(line).get("tag"))
            except Exception:
                continue
    print(f"resume: {len(done_tags)} cards already on disk")

    n_ok = n_reject = 0
    with out_path.open("a", encoding="utf-8") as fh:
        for item in items:
            tag = item.get("tag") or item["question"][:20]
            if tag in done_tags:
                print(f"[{tag}] skip (already done)")
                continue
            t0 = time.time()
            q = item["question"]
            qv = embed_texts([q])[0]
            hits = ret.retrieve(q, qv, top_k=args.top_k)
            hc = [h["chunk"] for h in hits if not is_note_chunk(h["chunk"])]
            if not hc:
                hc = [h["chunk"] for h in hits]
            try:
                res = client.answer(q, hc[: args.top_k], max_tokens=args.max_tokens)
                a = res["answer"]
                aud = audit_answer(a, hc[: args.top_k])
                # Truncation guard: glm-style thinking can eat the budget and cut
                # the reference list. Retry once with double budget when markers
                # exist but no reference lines were produced.
                if aud.get("missing_reference_numbers") and len(a) < 1500:
                    res = client.answer(q, hc[: args.top_k], max_tokens=args.max_tokens * 2)
                    a = res["answer"]
                    aud = audit_answer(a, hc[: args.top_k])
                rec = card_record(item, a, hc[: args.top_k], aud, time.time() - t0, client.model)
            except Exception as exc:
                rec = {
                    "tag": tag, "section": item.get("section", ""), "question": q,
                    "answer": "", "error": f"{type(exc).__name__}: {exc}"[:300],
                    "citation_precision": 0.0, "latency_s": round(time.time() - t0, 1),
                    "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                }
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fh.flush()
            if rec.get("error"):
                mark = "ERR"
            elif rec["citation_precision"] >= 1.0:
                mark = "OK "
                n_ok += 1
            elif len(rec.get("answer", "")) < 50 and "未找到" in rec.get("answer", ""):
                mark = "REJ"  # legitimate abstention
                n_reject += 1
            else:
                mark = f"{rec['citation_precision']:.2f}"
            print(f"[{tag}] {mark} {rec['latency_s']}s docs={rec.get('retrieved_docs', [])[:4]} :: {q[:44]}")

    print(f"\ndone: {n_ok} full-audit, {n_reject} abstentions, file: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
