#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""glossary.py — 入口 2：术语候选 + 预填术语表 + 写法一致性体检。

产出三份：
  glossary_candidates.json  候选术语（打分排序，带出现次数与位置）
  glossary_work.json        待确认术语表（种子表命中的已预填 zh / locked）
  glossary_todo.md          人读工作单：候选表 + 写法冲突 + 缩写首现问题

它不做决定。真正生效的是你写出的 `glossary.json`（只保留本文真正用得到的行）。
锁定一个错译名比不锁更糟，所以种子命中只给 locked=true 作为建议，qA 文档里
写清了为什么必须人工过一遍。

用法：
  python3 glossary.py --work /app/work
  python3 glossary.py --work /app/work --max-terms 40
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import polishlib as P  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

CAND_TOKEN = re.compile(r"[A-Za-z][A-Za-z\-]{1,}(?:\s+[A-Za-z][A-Za-z\-]{1,}){0,3}")
CJK_TERM = re.compile(r"[\u4e00-\u9fff]{2,8}")
STOP_EN = {
    "the", "and", "for", "with", "that", "this", "these", "those", "from", "into",
    "were", "was", "are", "is", "been", "have", "has", "had", "not", "but", "also",
    "than", "then", "there", "their", "they", "our", "its", "which", "such", "can",
    "may", "might", "will", "would", "could", "should", "more", "most", "less",
    "however", "therefore", "thus", "here", "we", "it", "as", "at", "by", "in",
    "of", "on", "or", "to", "an", "a", "be", "do", "does", "did", "all", "any",
    "each", "both", "other", "some", "many", "much", "very", "using", "used",
    "use", "based", "showed", "shown", "figure", "table", "results", "result",
}


def norm_term(t: str) -> str:
    t = P.norm_ws(t).lower()
    t = t.replace("\u2019", "'")
    return t


def score_candidate(term: str, count: int, in_title: bool, in_abstract: bool) -> float:
    words = term.split()
    length_bonus = min(len(words), 4) * 0.6
    return round(count * (1.0 + 0.8 * in_title + 0.4 * in_abstract) + length_bonus, 3)


def collect_candidates(units, seed_index):
    counts = Counter()
    first_loc = {}
    in_title = set()
    in_abstract = set()
    for u in units:
        sec = (u["section"] or "").lower()
        is_title = u["kind"] == "heading" and (u["para_index"] <= 2)
        is_abs = "abstract" in sec or "摘要" in sec
        for m in CAND_TOKEN.finditer(u["text"]):
            raw = m.group(0)
            words = raw.split()
            if len(words) > 1 and words[0].lower() in STOP_EN:
                continue
            if len(words) == 1 and (raw.lower() in STOP_EN or len(raw) < 4):
                continue
            key = norm_term(raw)
            counts[key] += 1
            first_loc.setdefault(key, u["locator"])
            if is_title:
                in_title.add(key)
            if is_abs:
                in_abstract.add(key)
        # CJK 术语粗抽：连续汉字片段（2–8 字），按 2–4 字滑窗计数
        if u["language"] == "zh":
            for run in CJK_TERM.findall(u["text"]):
                for n in (4, 3, 2):
                    for i in range(0, max(0, len(run) - n + 1)):
                        g = run[i:i + n]
                        counts[g] += 1
                        first_loc.setdefault(g, u["locator"])
                        if is_title:
                            in_title.add(g)
                        if is_abs:
                            in_abstract.add(g)

    rows = []
    for term, count in counts.items():
        # 只保留：出现≥2次，或在标题/摘要出现，或命中种子表
        seed = seed_index.get(term)
        if count < 2 and term not in in_title and term not in in_abstract and not seed:
            continue
        if len(term.split()) == 1 and len(term) < 4 and not seed:
            continue
        rows.append({
            "term": term,
            "count": count,
            "first_locator": first_loc.get(term),
            "in_title": term in in_title,
            "in_abstract": term in in_abstract,
            "seed": seed,
            "score": score_candidate(term, count, term in in_title, term in in_abstract),
        })
    rows.sort(key=lambda r: (-r["score"], -r["count"], r["term"]))
    return rows


def build_seed_index(seed):
    idx = {}
    for row in seed.get("terms") or []:
        en = (row.get("en") or "").strip()
        if not en:
            continue
        keys = [norm_term(en)] + [norm_term(v) for v in (row.get("variants_en") or [])]
        for k in keys:
            idx[k] = row
    return idx


def spelling_audit(units, seed):
    """UK/US 与连字符写法混用体检：同一文件里同一概念两种写法都出现 → 报告。"""
    counts = defaultdict(Counter)  # canonical_pair -> Counter(member)
    locs = defaultdict(lambda: defaultdict(list))
    pairs = (seed.get("spelling_variants") or {}).get("pairs") or []
    full_text = "\n".join(u["text"] for u in units)
    for a, b in pairs:
        for member in (a, b):
            pat = re.compile(r"(?<![A-Za-z])" + re.escape(member).replace(r"\ ", r"[\s\-]?")
                             + r"(?![A-Za-z])", re.IGNORECASE)
            for u in units:
                for m in pat.finditer(u["text"]):
                    counts[(a, b)][member.lower()] += 1
                    if len(locs[(a, b)][member.lower()]) < 6:
                        locs[(a, b)][member.lower()].append(u["locator"])
    findings = []
    for (a, b), ctr in counts.items():
        if len(ctr) < 2:
            continue
        ca, cb = ctr.get(a.lower(), 0), ctr.get(b.lower(), 0)
        if ca == cb:
            choice, note = None, "两种写法各半，无法判定；请人工指定"
        else:
            choice = a if ca > cb else b
            note = f"多数写法是 {choice!r}（{max(ca, cb)} 次 vs {min(ca, cb)} 次）"
        findings.append({
            "pair": [a, b],
            "counts": {a: ca, b: cb},
            "majority": choice,
            "minority_occurrences": [
                {"form": (b if choice and choice.lower() == a.lower() else a),
                 "locators": locs[(a, b)].get(
                     (b if choice and choice.lower() == a.lower() else a).lower(), [])},
            ],
            "note": note,
            "severity": "warning",
        })
    findings.sort(key=lambda f: f["pair"][0])
    return {"status": "checked", "pairs_checked": len(pairs), "findings": findings,
            "full_text_chars": len(full_text)}


def abbreviation_audit(units):
    """缩写首现体检：先缩写后全称、全称重复展开、从未展开。"""
    text = "\n".join(u["text"] for u in units)
    defs = P.find_abbrev_defs(text)
    problems = []
    pos_def = {}
    for u in units:
        for m in re.finditer(r"([A-Za-z][A-Za-z\-]*(?:\s+[A-Za-z][A-Za-z\-]*){0,5})\s*\(([A-Z][A-Za-z0-9\-]{1,9})\)",
                             u["text"]):
            pos_def.setdefault(m.group(2), []).append(u["locator"])
    bare_first = {}
    for u in units:
        for abbr in P.find_bare_abbrs(u["text"]):
            bare_first.setdefault(abbr, u["locator"])
    for abbr, locs in pos_def.items():
        if len(locs) > 1:
            problems.append({
                "kind": "expansion_repeated", "abbr": abbr, "locators": locs,
                "detail": f"{abbr} 的全称被重复展开 {len(locs)} 次；只需首现展开一次",
            })
        fp = bare_first.get(abbr)
        if fp and locs and fp != locs[0]:
            # 位置粗比较：靠 locator 字符串无法严格排序，仅在首次出现早于定义时提示
            problems.append({
                "kind": "abbr_before_definition", "abbr": abbr,
                "first_bare": fp, "definition": locs[0],
                "detail": f"{abbr} 在定义处之前就已裸用；需人工确认是否真的先于定义",
            })
    for abbr, loc in bare_first.items():
        if abbr not in pos_def and len(abbr) <= 6:
            problems.append({
                "kind": "never_expanded", "abbr": abbr, "first_bare": loc,
                "detail": f"{abbr} 全篇没有出现全称展开；确认是否属于通用缩写",
            })
    return {"status": "checked", "definitions": defs, "problems": problems[:80],
            "problem_count": len(problems)}


def main(argv=None):
    ap = argparse.ArgumentParser(description="术语候选 + 预填术语表")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--max-terms", type=int, default=40, help="工作单里最多列多少候选")
    args = ap.parse_args(argv)

    units_path = os.path.join(args.work, "units.json")
    payload = P.read_json(units_path)
    if not isinstance(payload, dict) or not payload.get("units"):
        print(json.dumps({"ok": False, "reason": "缺少 units.json，先跑 extract.py",
                          "hint": units_path}, ensure_ascii=False))
        return 4

    units = payload["units"]
    seed = P.load_resource("terminology_seed.json")
    seed_index = build_seed_index(seed)
    rows = collect_candidates(units, seed_index)

    work_rows = []
    for r in rows[: max(args.max_terms, 120)]:
        seed_row = r["seed"]
        work_rows.append({
            "term": r["term"],
            "variants": (seed_row or {}).get("variants_en") or [],
            "zh": (seed_row or {}).get("zh") or "",
            "abbr": (seed_row or {}).get("abbr") or "",
            "locked": bool(seed_row),
            "keep_original": bool((seed_row or {}).get("keep_original")),
            "source": "seed" if seed_row else "candidate",
            "count": r["count"],
            "first_locator": r["first_locator"],
            "in_title": r["in_title"],
            "in_abstract": r["in_abstract"],
            "note": (seed_row or {}).get("note") or "",
            "score": r["score"],
        })

    spelling = spelling_audit(units, seed)
    abbrev = abbreviation_audit(units)

    P.write_json(os.path.join(args.work, "glossary_candidates.json"), {
        "schema": "academic-polish/glossary_candidates/v1",
        "generated_at": P.now_iso(),
        "case_id": payload.get("case_id"),
        "total_candidates": len(rows),
        "candidates": rows,
        "spelling_audit": spelling,
        "abbreviation_audit": abbrev,
    })
    P.write_json(os.path.join(args.work, "glossary_work.json"), {
        "schema": P.SCHEMA_GLOSSARY,
        "target_language": "zh" if payload.get("language") != "en" else "en",
        "generated_at": P.now_iso(),
        "instructions": [
            "只保留本文真正需要统一的术语（建议 10–40 行）；删掉用不到的行。",
            "一条术语只对应一个最终写法；verify.py 会在每一处出现位置检查它。",
            "种子命中的行（source=seed）只是建议，确认后再保留；锁错译名比不锁更糟。",
            "人名、机构名、仪器型号、软件名保留原文，不译也不锁。",
        ],
        "terms": work_rows,
    })
    P.write_text(os.path.join(args.work, "glossary_todo.md"),
                 render_todo(payload, rows[: args.max_terms], spelling, abbrev))

    print(json.dumps({
        "ok": True,
        "candidates": len(rows),
        "prefilled_from_seed": sum(1 for r in work_rows if r["source"] == "seed"),
        "spelling_conflicts": len(spelling["findings"]),
        "abbrev_problems": abbrev["problem_count"],
        "wrote": ["glossary_candidates.json", "glossary_work.json", "glossary_todo.md"],
    }, ensure_ascii=False))
    return 0


def render_todo(payload, rows, spelling, abbrev):
    out = ["# glossary_todo.md — 术语与写法工作单", ""]
    out.append(f"- case_id: `{payload.get('case_id')}`　语言：**{payload.get('language')}**")
    out.append(f"- 候选 {len(rows)} 条（已按 频次×标题摘要加权×短语长度 排序）")
    out.append("")
    out.append("## 1. 候选术语（保留你真正要锁的，写进 glossary.json）")
    out.append("")
    out.append("| # | 术语 | 次数 | 首现 | 种子建议 | 状态 |")
    out.append("|---|---|---|---|---|---|")
    for i, r in enumerate(rows, 1):
        sug = (r["seed"] or {}).get("zh") or ""
        st = "种子预填" if r["seed"] else "待填"
        out.append(f"| {i} | `{r['term']}` | {r['count']} | {r['first_locator']} | {sug} | {st} |")
    out.append("")
    out.append("## 2. 写法一致性（UK/US、连字符）")
    out.append("")
    if not spelling["findings"]:
        out.append("未发现同一概念两种写法混用。")
    else:
        out.append("| 写法对 | 次数 | 建议 | 说明 |")
        out.append("|---|---|---|---|")
        for f in spelling["findings"]:
            a, b = f["pair"]
            out.append(f"| `{a}` / `{b}` | {f['counts'][a]} / {f['counts'][b]} | "
                       f"{f['majority']} | {f['note']} |")
    out.append("")
    out.append("## 3. 缩写首现")
    out.append("")
    if not abbrev["problems"]:
        out.append("未发现缩写首现问题。")
    else:
        for p in abbrev["problems"][:40]:
            out.append(f"- **{p['kind']}** `{p['abbr']}` — {p['detail']}")
    out.append("")
    out.append("## 4. 下一步")
    out.append("")
    out.append("```bash")
    out.append("# 写 glossary.json（只保留要锁的行）与 polished.json（逐句改文），然后：")
    out.append("python3 verify.py --work " + "${WORK}")
    out.append("```")
    return "\n".join(out)


if __name__ == "__main__":
    sys.exit(main())
