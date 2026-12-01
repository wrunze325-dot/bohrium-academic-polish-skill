#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""assemble.py — 入口 4：按 case 的 output_contract 组装结果。

产出（写到 --out，默认 /app/output）：
  result.json          唯一机器入口（含 case_id 与合同字段）
  polished.md          润色后全文（保留 Markdown/LaTeX 结构）
  polished.txt         纯文本版，便于贴回原文件
  edits.jsonl          逐句修改记录（一行一句，含未改动句）
  changes.md           人读的原文/改文对照表
  terminology.csv      术语表
  evidence.json        每句的定位与受保护 token 清单
  result.md            一页纸摘要
  artifacts_manifest.json  产物清单（含 sha256 与字节数）

字段映射规则：精确名 → 别名 → 整词模糊。映射不上就写进 unmapped_fields 并把
case_status 降为 partial —— 宁可如实报缺，不要用假内容填合同。
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import polishlib as P  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

FINISHED = {"complete", "partial", "failed"}

ALIASES = {
    "polished_text": ["polished", "polished_text", "revised", "revised_text", "final_text",
                      "output_text", "output", "final", "revision", "revised_document",
                      "润色后文本", "润色文本", "润色结果", "改稿", "修订稿", "修订后文本",
                      "成品"],
    "edits": ["edits", "changes", "modifications", "change_log", "edit_log", "edit_records",
              "修改说明", "修改记录", "逐句修改", "改动清单", "修改清单", "diff"],
    "terminology": ["terminology", "glossary", "terms", "term_table",
                    "术语表", "术语", "术语对照表"],
    "hedge_changes": ["hedge_changes", "strength_changes", "claim_changes",
                      "限定强度变化", "强度变化", "主张强度变化"],
    "uncertainties": ["uncertainties", "open_questions", "open_issues", "manual_review",
                      "flags", "不确定项", "待确认", "需人工确认", "存疑项"],
    "evidence": ["evidence", "sources", "provenance", "locators", "依据", "证据", "来源"],
    "verification": ["verification", "checks", "qa", "核验", "质检"],
    "status": ["status", "state", "状态"],
    "case_id": ["case_id", "caseId", "id", "input_id", "案例编号"],
    "register": ["register", "genre", "document_type", "text_type", "文体", "体裁"],
    "language": ["language", "lang", "target_language", "语言"],
    "polished_paragraphs": ["paragraphs", "polished_paragraphs", "paragraph_edits",
                            "段落", "段落对照"],
    "changelog": ["change_log", "changelog", "changes_summary", "变更记录"],
}


def norm_key(s: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]", "", str(s).lower())


def contract_fields(contract):
    """把各种 output_contract 形状统一成 [(name, spec_dict)]。"""
    if not contract:
        return []
    if isinstance(contract, list):
        return [(str(x), {}) for x in contract]
    if isinstance(contract, dict):
        for key in ("fields", "required_fields", "schema", "output_fields", "properties"):
            val = contract.get(key)
            if isinstance(val, list):
                return [(str(x), {}) for x in val]
            if isinstance(val, dict):
                return [(str(k), v if isinstance(v, dict) else {}) for k, v in val.items()]
        # 退化：顶层键即字段名
        skip = {"version", "schema", "notes", "description", "case_id"}
        return [(k, v if isinstance(v, dict) else {})
                for k, v in contract.items() if k not in skip]
    return []


def resolve_field(name, core):
    """精确 → 别名 → 模糊。返回 (canonical_key or None, value, how)。"""
    nk = norm_key(name)
    # 1 精确
    if nk in core:
        return nk, core[nk], "exact"
    # 2 别名
    for canon, alts in ALIASES.items():
        if nk == norm_key(canon) or nk in {norm_key(a) for a in alts}:
            if canon in core:
                return canon, core[canon], "alias"
    # 3 模糊（互为子串且长度足够）
    for canon, alts in ALIASES.items():
        cands = {norm_key(canon)} | {norm_key(a) for a in alts}
        for c in cands:
            if len(c) >= 4 and (c in nk or nk in c) and canon in core:
                return canon, core[canon], "fuzzy"
    return None, None, "unmapped"


def group_paragraphs(units):
    groups, cur, curkey = [], [], None
    for u in units:
        key = (u.get("source_name"), u.get("page"), u.get("para_index"), u.get("section"))
        if cur and key != curkey:
            groups.append(cur)
            cur = []
        cur.append(u)
        curkey = key
    if cur:
        groups.append(cur)
    return groups


def build_polished_text(units, rev):
    lines = []
    for group in group_paragraphs(units):
        head = group[0]
        parts = []
        for u in group:
            t = rev.get(u["pid"])
            t = t if (t and t.strip()) else u["text"]
            parts.append(t.strip())
        if head["kind"] == "heading":
            raw = " ".join(parts)
            if raw.lstrip().startswith("#"):
                lines.append(raw)
            else:
                depth = 2
                sec = head.get("section") or raw
                if re.match(r"^\d+(\.\d+)*", raw):
                    depth = 2 + min(raw.count("."), 3)
                lines.append("#" * max(2, min(depth, 6)) + " " + raw)
        elif head["kind"] == "formula":
            lines.append("\n".join(parts))
        else:
            lines.append(" ".join(parts))
        lines.append("")
    return "\n".join(lines).strip() + "\n"


def collect_edits(units, rev, entries, glossary):
    """逐句修改记录：改动句 + 未改动句都留痕。"""
    edits, hedge_changes = [], []
    for u in units:
        revised = rev.get(u["pid"])
        if revised is None or not revised.strip():
            continue
        e = entries.get(u["pid"]) if entries else None
        changed = P.norm_ws(revised) != P.norm_ws(u["text"])
        typ = (e or {}).get("type") or ("no-change" if not changed else "unclassified")
        reason = (e or {}).get("reason") or (
            "逐字保留：原文在该文体下无硬错误，按最小编辑原则不动" if not changed
            else "")
        rec = {
            "pid": u["pid"],
            "location": u["locator"],
            "section": u["section"],
            "kind": u["kind"],
            "page": u["page"],
            "original": u["text"],
            "revised": revised if changed else u["text"],
            "type": typ,
            "also": (e or {}).get("also") or [],
            "reason": reason,
            "changed": changed,
            "similarity": P.similarity(u["text"], revised),
            "protected": u.get("protected") or [],
            "hedge_level_before": u["hedge_level"],
            "hedge_level_after": P.lex().hedge_levels(revised)[0],
            "diff": P.diff_pairs(u["text"], revised) if changed else [],
        }
        edits.append(rec)
        if changed and rec["hedge_level_before"] != rec["hedge_level_after"]:
            hedge_changes.append({
                "pid": u["pid"], "location": u["locator"],
                "from_level": rec["hedge_level_before"],
                "to_level": rec["hedge_level_after"],
                "note": reason or "改文限定强度与原文不同，需确认是否有意",
                "recorded": bool((e or {}).get("reason")),
            })
    return edits, hedge_changes


def collect_terminology(glossary, units, rev):
    terms = (glossary or {}).get("terms") or []
    L = P.lex()
    full_src = "\n".join(u["text"] for u in units)
    full_dst = "\n".join(rev.get(u["pid"], u["text"]) for u in units)
    out = []
    for row in terms:
        en = (row.get("term") or row.get("en") or "").strip()
        final = (row.get("final") or row.get("zh") or en).strip()
        if not en and not final:
            continue
        src_n = P.count_form(en or final, full_src)
        dst_n = P.count_form(final, full_dst)
        first = P.locators_of(en or final, units, limit=1)
        first = first[0] if first else row.get("first_locator")
        out.append({
            "term": en or final,
            "final": final,
            "zh": row.get("zh") or "",
            "abbr": row.get("abbr") or "",
            "locked": bool(row.get("locked", True)),
            "source": row.get("source") or ("seed" if row.get("source") == "seed" else "run"),
            "first_at": first or row.get("first_locator"),
            "occurrences_source": src_n,
            "occurrences_revised": dst_n,
            "unified": src_n == 0 or dst_n >= src_n,
            "variants": row.get("variants") or [],
            "note": row.get("note") or "",
        })
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="组装 result.json 与交付件")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--verify", default=None, help="覆盖 verify.json 路径")
    ap.add_argument("--glossary", default=None)
    ap.add_argument("--polished", default=None)
    args = ap.parse_args(argv)

    os.makedirs(args.out, exist_ok=True)
    os.makedirs(args.work, exist_ok=True)

    case = P.read_json(args.case, default=None)
    if not isinstance(case, dict):
        case = {}
    units_payload = P.read_json(os.path.join(args.work, "units.json"), default=None)
    verify = P.read_json(args.verify or os.path.join(args.work, "verify.json"), default=None)
    glossary = P.read_json(args.glossary or os.path.join(args.work, "glossary.json"), default=None)
    polished_path = args.polished or os.path.join(args.work, "polished.json")

    # ---- 完全没有解析结果：仍要写出带 case_id 的 failed 结果 ----
    if not isinstance(units_payload, dict) or not units_payload.get("units"):
        case_id = case.get("case_id") or case.get("id") or None
        result = {
            "schema": P.SCHEMA_RESULT, "version": P.VERSION,
            "case_id": case_id,
            "status": "failed",
            "status_reason": "没有可用的解析结果（units.json 缺失或为空）：先跑 extract.py；"
                             "材料可能缺失、无文字层或无法解析。未编造任何润色内容。",
            "register": "unknown", "language": "unknown",
            "polished_text": "", "edits": [], "terminology": [],
            "hedge_changes": [], "uncertainties": [
                {"kind": "no_parsed_units",
                 "detail": "extract.py 未产出句子单元；请检查 /input 下的材料与 case.json"}
            ],
            "verification": {"status": "failed", "metrics": {}, "counts": {}},
            "output_contract": {"declared": case.get("output_contract"),
                                "fields": [], "unmapped_fields": [],
                                "satisfied": False},
            "artifacts": {}, "generated_at": P.now_iso(),
        }
        P.write_json(os.path.join(args.out, "result.json"), result)
        P.write_text(os.path.join(args.out, "result.md"),
                     "# 结果\n\n未能解析输入材料，未产出润色内容。\n")
        print(json.dumps({"ok": False, "status": "failed",
                          "reason": result["status_reason"]}, ensure_ascii=False))
        return 4

    units = units_payload["units"]
    units_by_pid = {u["pid"]: u for u in units}

    # ---- 读 polished.json（与 verify 同一套解析规则，避免两处口径不一致）----
    import importlib
    V = importlib.import_module("verify")
    entries, problems, polished_sha = V.load_polished(polished_path, units_by_pid)
    entries = entries or {}
    rev = {pid: (e.get("revised") or "") for pid, e in entries.items()}

    edits, hedge_changes = collect_edits(units, rev, entries, glossary)
    terminology = collect_terminology(glossary, units, rev)
    polished_text = build_polished_text(units, rev)

    required = [u for u in units if u["required"]]
    covered = [u for u in required if (rev.get(u["pid"]) or "").strip()]
    coverage = round(len(covered) / len(required), 4) if required else 1.0

    vstatus = (verify or {}).get("status")
    vcounts = (verify or {}).get("counts") or {}
    vmetrics = (verify or {}).get("metrics") or {}

    # ---- status 由核验决定，不由乐观决定 ----
    status_reason = []
    if coverage < 1.0:
        status = "partial"
        missing = [u["pid"] for u in required if not (rev.get(u["pid"]) or "").strip()]
        status_reason.append(f"覆盖不全：{len(missing)}/{len(required)} 必修单元未处理"
                             f"（{missing[:8]}{'…' if len(missing) > 8 else ''}）")
    elif verify is None:
        status = "partial"
        status_reason.append("未跑 verify.py：保真与限定守恒未经机器核验")
    elif vcounts.get("blocking"):
        status = "failed"
        status_reason.append(f"核验存在 {vcounts['blocking']} 个 blocking 级问题")
    elif vcounts.get("error"):
        status = "partial"
        status_reason.append(f"核验存在 {vcounts['error']} 个 error 级问题未清零")
    else:
        status = "success"

    uncertainties = []
    for w in (units_payload.get("warnings") or []):
        uncertainties.append({"kind": w.get("kind") or "material_warning",
                              "detail": w.get("detail") or str(w)})
    if not units_payload.get("register_detected", True):
        uncertainties.append({
            "kind": "register_inferred",
            "detail": f"文体未在输入中声明，按 {units_payload.get('register')} 处理"
                      f"（依据：{units_payload.get('register_evidence')}）；如不符请指定 register",
        })
    for pr in problems:
        uncertainties.append({"kind": f"polished_{pr['kind']}", "detail": pr["detail"]})
    for f in ((verify or {}).get("findings") or []):
        if f["level"] in ("human_review", "warning", "blocking", "error"):
            uncertainties.append({
                "kind": f["code"], "level": f["level"], "pid": f.get("pid"),
                "locator": f.get("locator"), "detail": f["detail"],
            })

    evidence = [{
        "pid": u["pid"], "location": u["locator"], "page": u["page"],
        "section": u["section"], "kind": u["kind"],
        "source_name": u.get("source_name"), "chars": u["chars"],
        "protected_tokens": u.get("protected") or [],
        "hedge_level": u["hedge_level"], "negators": u.get("negators") or [],
        "source_sha256": u.get("sha256"),
    } for u in units]

    core = {
        "polished_text": polished_text,
        "edits": edits,
        "terminology": terminology,
        "hedge_changes": hedge_changes,
        "uncertainties": uncertainties,
        "evidence": evidence,
        "verification": {
            "status": vstatus, "counts": vcounts, "metrics": vmetrics,
            "report": "verify_report.md",
        },
        "status": status,
        "case_id": case.get("case_id") or case.get("id") or units_payload.get("case_id"),
        "register": units_payload.get("register"),
        "language": units_payload.get("language"),
        "polished_paragraphs": [
            {"section": g[0]["section"], "page": g[0]["page"],
             "kind": g[0]["kind"],
             "units": [{"pid": u["pid"], "original": u["text"],
                        "revised": rev.get(u["pid"]) or u["text"]} for u in g]}
            for g in group_paragraphs(units)
        ],
        "changelog": [],
    }
    core["changelog"] = [
        {"step": 1, "action": "extract.py", "result": f"解析 {len(units)} 个句子单元，"
         f"受保护 token {units_payload.get('stats', {}).get('protected_tokens', 0)} 个"},
        {"step": 2, "action": "glossary.py", "result": f"术语表锁定 {len(terminology)} 条"},
        {"step": 3, "action": "逐句最小编辑", "result": f"改动 {sum(1 for e in edits if e['changed'])} 句，"
         f"保留 {sum(1 for e in edits if not e['changed'])} 句"},
        {"step": 4, "action": "verify.py", "result": f"status={vstatus}, "
         f"blocking={vcounts.get('blocking', 0)}, error={vcounts.get('error', 0)}, "
         f"warning={vcounts.get('warning', 0)}"},
        {"step": 5, "action": "assemble.py", "result": f"case_status={status}"},
    ]

    # ---- 合同映射 ----
    declared = case.get("output_contract") or case.get("contract")
    fields = contract_fields(declared)
    mapped, unmapped = [], []
    for name, spec in fields:
        canon, value, how = resolve_field(name, core)
        if canon is None:
            unmapped.append(name)
            mapped.append({"name": name, "filled": False, "mapped_to": None,
                           "how": "unmapped", "type": (spec or {}).get("type"),
                           "required": bool((spec or {}).get("required", True)),
                           "note": "合同字段无法映射到本 Skill 的产物；未填假内容"})
        else:
            mapped.append({"name": name, "filled": value not in (None, "", [], {}),
                           "mapped_to": canon, "how": how,
                           "type": (spec or {}).get("type"),
                           "required": bool((spec or {}).get("required", True))})

    result = {
        "schema": P.SCHEMA_RESULT,
        "version": P.VERSION,
        "case_id": core["case_id"],
        "status": status,
        "case_status": "complete" if status == "success" else status,
        "status_reason": "；".join(status_reason) if status_reason else
                         "全部必修单元已处理，且机器核验无 blocking/error",
        "register": core["register"],
        "register_detected": units_payload.get("register_detected"),
        "register_evidence": units_payload.get("register_evidence"),
        "language": core["language"],
        "task": units_payload.get("task"),
        "polished_text": core["polished_text"],
        "edits": core["edits"],
        "terminology": core["terminology"],
        "hedge_changes": core["hedge_changes"],
        "uncertainties": core["uncertainties"],
        "evidence": core["evidence"],
        "verification": core["verification"],
        "polished_paragraphs": core["polished_paragraphs"],
        "change_log": core["changelog"],
        "stats": units_payload.get("stats"),
        "materials": units_payload.get("materials"),
        "output_contract": {
            "declared": declared,
            "fields": mapped,
            "unmapped_fields": unmapped,
            "satisfied": len(unmapped) == 0,
            "mapping_rule": "精确名 → 别名 → 整词模糊；映射不上的字段不填假内容",
        },
        "limits": [
            "本 Skill 只做语言层编辑，不判断研究内容是否正确，也不改结论。",
            "限定强度按词表序数判定，不解析句法辖域；human_review 项需人工确认。",
            "机器核验证明保真与覆盖，不证明文采；是否「像同行写的」需人工判断。",
            "未联网核验 DOI/作者/年份；材料之外的事实一律不新增。",
        ],
        "environment": {
            "python": sys.version.split()[0],
            "skill_version": P.VERSION,
            "generated_at": P.now_iso(),
            "network": "none（脚本不联网、不调用模型 API）",
        },
    }
    if unmapped:
        result["status_reason"] += f"；合同字段未映射 {unmapped}，已如实标出未填假内容"
        if result["status"] == "success":
            result["status"] = "partial"
            result["case_status"] = "partial"

    # ---- 落盘 ----
    P.write_json(os.path.join(args.out, "result.json"), result)
    P.write_text(os.path.join(args.out, "polished.md"), polished_text)
    plain = re.sub(r"^#{1,6}\s*", "", polished_text, flags=re.M)
    P.write_text(os.path.join(args.out, "polished.txt"), plain)
    P.write_jsonl(os.path.join(args.out, "edits.jsonl"), edits)
    P.write_json(os.path.join(args.out, "evidence.json"),
                 {"schema": "academic-polish/evidence/v1", "case_id": result["case_id"],
                  "units": evidence})
    write_csv(os.path.join(args.out, "terminology.csv"),
              ["term", "final", "zh", "abbr", "locked", "occurrences_source",
               "occurrences_revised", "unified", "first_at"],
              terminology)
    P.write_text(os.path.join(args.out, "changes.md"),
                 render_changes(result, edits))
    P.write_text(os.path.join(args.out, "result.md"), render_result_md(result))
    if verify:
        P.write_json(os.path.join(args.out, "verification.json"), verify)
        vrep = os.path.join(args.work, "verify_report.md")
        if os.path.isfile(vrep):
            P.write_text(os.path.join(args.out, "verify_report.md"),
                         open(vrep, encoding="utf-8").read())
    gp = args.glossary or os.path.join(args.work, "glossary.json")
    if os.path.isfile(gp):
        P.write_json(os.path.join(args.out, "glossary.json"),
                     P.read_json(gp, default={}))

    manifest = []
    for fn in sorted(os.listdir(args.out)):
        fp = os.path.join(args.out, fn)
        if not os.path.isfile(fp):
            continue
        manifest.append({"file": fn, "bytes": os.path.getsize(fp),
                         "sha256": P.sha256_file(fp)})
    P.write_json(os.path.join(args.out, "artifacts_manifest.json"), {
        "schema": "academic-polish/artifacts/v1",
        "case_id": result["case_id"], "generated_at": P.now_iso(),
        "note": "全部为可直接编辑的文本/Markdown/CSV/JSON 产物，无需 Office 渲染；"
                "机器入口是 result.json",
        "artifacts": manifest,
    })

    print(json.dumps({
        "ok": status in ("success", "partial"),
        "case_id": result["case_id"], "status": status,
        "case_status": result["case_status"],
        "coverage": coverage, "edits": len(edits),
        "changed": sum(1 for e in edits if e["changed"]),
        "terminology": len(terminology),
        "hedge_changes": len(hedge_changes),
        "uncertainties": len(uncertainties),
        "output_contract_fields": len(mapped), "unmapped_fields": unmapped,
        "out": os.path.abspath(args.out),
    }, ensure_ascii=False))
    return 0 if status in ("success", "partial") else 5


def write_csv(path, cols, rows):
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        for r in rows:
            w.writerow([json.dumps(r.get(c), ensure_ascii=False)
                        if isinstance(r.get(c), (list, dict)) else (r.get(c) or "")
                        for c in cols])


def render_changes(result, edits):
    lines = ["# changes.md — 逐句修改说明", "",
             f"- case_id: `{result['case_id']}`　状态：**{result['status']}**",
             f"- 句子总数 {len(edits)}；改动 {sum(1 for e in edits if e['changed'])}，"
             f"保留 {sum(1 for e in edits if not e['changed'])}",
             "",
             "> 每一行都是可复核的：原句逐字来自 units.json，改句逐字写回 polished_text，"
             "类型取自受控表，理由说明「为什么这处该改」。",
             ""]
    changed = [e for e in edits if e["changed"]]
    if not changed:
        lines.append("本次没有任何句子被改动。")
        return "\n".join(lines) + "\n"
    lines.append("| # | 定位 | 类型 | 原句 | 改句 | 理由 | 相似度 |")
    lines.append("|---|---|---|---|---|---|---|")
    for i, e in enumerate(changed, 1):
        o = e["original"].replace("|", "\\|")
        r = e["revised"].replace("|", "\\|")
        rs = (e["reason"] or "").replace("|", "\\|")
        lines.append(f"| {i} | `{e['location']}` | {e['type']} | {o} | {r} | {rs} | "
                     f"{e['similarity']} |")
    lines += ["", "## 未改动的句子（也留痕）", ""]
    for e in [x for x in edits if not x["changed"]][:200]:
        lines.append(f"- `{e['location']}` （{e['type']}）{e['original'][:90]}"
                     + ("…" if len(e["original"]) > 90 else ""))
    return "\n".join(lines) + "\n"


def render_result_md(result):
    m = (result.get("verification") or {}).get("metrics") or {}
    lines = ["# result.md — 一页纸摘要", "",
             f"- **case_id**: `{result['case_id']}`",
             f"- **状态**: {result['status']}（{result['status_reason']}）",
             f"- **文体**: {result['register']}"
             f"（detected={result.get('register_detected')}）　**语言**: {result['language']}",
             f"- **句子**: 共 {len(result['edits'])}；改动 "
             f"{sum(1 for e in result['edits'] if e['changed'])}；"
             f"保留 {sum(1 for e in result['edits'] if not e['changed'])}",
             ""]
    if m:
        lines += ["## 核验指标", "", "| 指标 | 值 |", "|---|---|"]
        for k in ("coverage_rate", "number_preservation_rate", "citation_preservation_rate",
                  "xref_preservation_rate", "hedge_preservation_rate",
                  "negation_preservation_rate", "term_consistency_rate",
                  "edit_record_completeness", "minimal_edit_mean_similarity", "overall"):
            if k in m:
                lines.append(f"| {k} | {m[k]} |")
        lines.append("")
    c = (result.get("verification") or {}).get("counts") or {}
    if c:
        lines += [f"核验计数：blocking {c.get('blocking', 0)} / error {c.get('error', 0)} / "
                  f"warning {c.get('warning', 0)} / human_review {c.get('human_review', 0)}", ""]
    lines += ["## 术语表（锁定）", ""]
    if result["terminology"]:
        lines += ["| 术语 | 最终写法 | 原文出现 | 改文出现 | 已统一 |", "|---|---|---|---|---|"]
        for t in result["terminology"][:40]:
            lines.append(f"| `{t['term']}` | {t['final']} | {t['occurrences_source']} | "
                         f"{t['occurrences_revised']} | {t['unified']} |")
    else:
        lines.append("未锁定术语（本次未提供 glossary.json）。")
    lines += ["", "## 限定强度变化（若为空说明全部守恒）", ""]
    if result["hedge_changes"]:
        for h in result["hedge_changes"]:
            lines.append(f"- `{h['location']}` L{h['from_level']} → L{h['to_level']}：{h['note']}")
    else:
        lines.append("无。全部改动句的限定强度与原文同级。")
    lines += ["", "## 需人工确认", ""]
    hr = [u for u in result["uncertainties"] if u.get("level") in ("human_review", "warning")]
    hard = [u for u in result["uncertainties"] if u.get("level") in ("blocking", "error")]
    if hard:
        lines.append("**必须先处理：**")
        for u in hard[:30]:
            lines.append(f"- `{u.get('pid') or '-'}` {u['kind']}：{u['detail']}")
    if hr:
        for u in hr[:30]:
            lines.append(f"- `{u.get('pid') or '-'}` {u['kind']}：{u['detail']}")
    if not hr and not hard:
        lines.append("无。")
    other = [u for u in result["uncertainties"] if not u.get("level")]
    if other:
        lines += ["", "## 材料与范围说明", ""]
        for u in other[:20]:
            lines.append(f"- {u['kind']}：{u['detail']}")
    lines += ["", "## 产物", "",
              "`result.json`（机器入口）、`polished.md` / `polished.txt`（润色后全文）、"
              "`edits.jsonl`（逐句记录）、`changes.md`（对照表）、`terminology.csv`、"
              "`evidence.json`、`verification.json` + `verify_report.md`、"
              "`artifacts_manifest.json`"]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    sys.exit(main())
