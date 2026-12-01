#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""extract.py — 入口 1：材料 → 句子单元（units.json / units.md）。

不做判断，只做还原与登记。所有下游脚本（glossary / verify / assemble）
都只认 units.json 里的 pid，所以 pid 必须稳定：同输入同顺序必然同 pid。

用法：
  python3 extract.py --input /input --out /app/work
  python3 extract.py --text path/to/paper.md --out /app/work     # 指定材料
  python3 extract.py --input /input --out /app/work --max-units 200
退出码：0 成功（含部分覆盖） / 4 没有可用材料 / 5 材料无法解析出文本
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import polishlib as P  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass


def load_case(input_dir: str):
    case = P.read_json(os.path.join(input_dir, "case.json"), default=None)
    if not isinstance(case, dict):
        case = {}
    task_md = ""
    for name in ("task.md", "task.txt", "TASK.md"):
        p = os.path.join(input_dir, name)
        if os.path.isfile(p):
            task_md, _ = P.read_text_any(p)
            break
    return case, task_md


def detect_register(case: dict, task_md: str, units):
    """register 检测顺序：case 显式 → task.md 关键词 → 内容启发 → unknown。"""
    profiles = P.load_resource("register_profiles.json").get("profiles") or {}
    for key in ("register", "genre", "document_type", "text_type", "体裁", "文体", "doc_type"):
        val = case.get(key)
        if isinstance(val, str) and val.strip():
            v = val.strip().lower().replace("_", "-")
            for pid in profiles:
                if v == pid or pid in v or v in pid:
                    return pid, f"case.json 字段 {key}={val!r}", True
            alias = {
                "paper": "journal", "journal-article": "journal", "article": "journal",
                "thesis": "thesis", "dissertation": "thesis", "学位论文": "thesis",
                "grant": "grant", "proposal": "grant", "基金": "grant",
                "response": "referee-response", "rebuttal": "referee-response",
                "审稿回复": "referee-response", "回复": "referee-response",
                "abstract": "abstract", "摘要": "abstract",
                "conference": "conference", "会议": "conference",
                "论文": "journal", "期刊": "journal",
            }
            for k, vv in alias.items():
                if k in v:
                    return vv, f"case.json 字段 {key}={val!r}（按别名映射）", True
            return "unknown", f"case.json 字段 {key}={val!r} 无法映射到已知文体", True

    text = (task_md or "").lower()
    task_rules = [
        ("referee-response", ["审稿回复", "回复审稿", "rebuttal", "response to reviewer",
                              "respond to reviewer", "审稿意见", "reviewer comment"]),
        ("grant", ["基金申请", "申请书", "标书", "grant proposal", "proposal",
                   "研究计划", "申请项目"]),
        ("thesis", ["学位论文", "毕业论文", "硕士论文", "博士论文", "thesis",
                    "dissertation", "章节"]),
        ("abstract", ["摘要", "abstract"]),
        ("conference", ["会议论文", "conference paper", "camera-ready"]),
        ("journal", ["期刊论文", "期刊", "journal", "manuscript", "论文投稿", "投稿"]),
    ]
    for pid, keys in task_rules:
        if any(k in text for k in keys):
            return pid, f"task.md 命中关键词 {keys[0]!r}", True

    heads = " ".join((u.get("section") or "") for u in units[:40]).lower()
    if any(k in heads for k in ("references", "bibliography")):
        if any(k in heads for k in ("chapter", "chapter 1", "第")):
            return "thesis", "章节标题显示学位论文结构", False
    return "journal", "未声明文体，按期刊论文处理（register_detected=false）", False


def find_resources_entry(input_dir: str):
    """读取题面声明的资源入口 environment/resources.yaml（存在才读，缺失不影响主流程）。

    题面写的是 "Resource entry point: environment/resources.yaml. Bundled files are relative to
    that directory; declared preinstalled runtime paths describe the pinned image."
    也就是说镜像里预装了什么工具由这个文件声明——读它能让 Skill 知道自己能用哪些后端，
    而不是盲目假设。这里只做记录，不做 YAML 解析（避免引入依赖）。
    """
    cands = [
        os.path.join(input_dir, "environment", "resources.yaml"),
        os.path.join(input_dir, os.pardir, "environment", "resources.yaml"),
        os.path.join(os.path.dirname(os.path.abspath(input_dir)), "environment", "resources.yaml"),
        os.environ.get("PLAYGROUND_RESOURCES_YAML") or "",
    ]
    for c in cands:
        if c and os.path.isfile(c):
            try:
                text, _ = P.read_text_any(c)
            except OSError:
                continue
            return {"path": os.path.abspath(c), "chars": len(text),
                    "head": text[:1500]}
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description="材料 → 句子单元")
    ap.add_argument("--input", default="/input", help="输入目录（含 case.json / task.md / 材料）")
    ap.add_argument("--out", default="/app/work", help="工作目录")
    ap.add_argument("--text", action="append", default=None,
                    help="显式材料路径（可重复）；给了就不扫目录")
    ap.add_argument("--max-units", type=int, default=0, help="最多保留多少单元（0=全部）")
    ap.add_argument("--max-pages", type=int, default=0, help="PDF 最多读多少页（0=全部）")
    args = ap.parse_args(argv)

    os.makedirs(args.out, exist_ok=True)
    case, task_md = load_case(args.input)

    if args.text:
        paths = [os.path.abspath(t) for t in args.text]
        missing = [p for p in paths if not os.path.isfile(p)]
        if missing:
            P.write_json(os.path.join(args.out, "extract_report.json"), {
                "status": "failed", "reason": "显式材料不存在", "missing": missing,
                "generated_at": P.now_iso(),
            })
            print(json.dumps({"ok": False, "reason": "material_missing",
                              "missing": missing}, ensure_ascii=False))
            return 4
    else:
        paths = P.discover_materials(args.input, case)

    if not paths:
        rep = {"status": "failed", "reason": "输入目录里没有可识别的材料",
               "input_dir": os.path.abspath(args.input),
               "expected_ext": sorted(P.DOC_EXT), "generated_at": P.now_iso()}
        P.write_json(os.path.join(args.out, "extract_report.json"), rep)
        print(json.dumps({"ok": False, "reason": "no_material",
                          "input_dir": os.path.abspath(args.input)}, ensure_ascii=False))
        return 4

    docs = []
    for p in paths:
        d = P.load_document(p)
        if args.max_pages and d.get("blocks"):
            d["blocks"] = d["blocks"][: args.max_pages]
        docs.append(d)

    units, materials, warnings = P.build_units(docs, case)
    if not units:
        rep = {"status": "failed", "reason": "材料里没有抽到任何句子",
               "materials": materials, "warnings": warnings,
               "generated_at": P.now_iso()}
        P.write_json(os.path.join(args.out, "extract_report.json"), rep)
        print(json.dumps({"ok": False, "reason": "no_text",
                          "warnings": [w.get("kind") for w in warnings]},
                         ensure_ascii=False))
        return 5

    if args.max_units and len(units) > args.max_units:
        units = units[: args.max_units]

    register, register_evidence, register_detected = detect_register(case, task_md, units)
    language = P.detect_language(units)

    required = [u for u in units if u["required"]]
    payload = {
        "schema": P.SCHEMA_UNITS,
        "version": P.VERSION,
        "generated_at": P.now_iso(),
        "case_id": case.get("case_id") or case.get("id") or None,
        "register": register,
        "register_detected": register_detected,
        "register_evidence": register_evidence,
        "language": language,
        "task": case.get("task") or case.get("instruction") or (task_md[:2000] or None),
        "output_contract": case.get("output_contract") or case.get("contract") or None,
        "case_keys": sorted(case.keys()),
        "resources_entry": find_resources_entry(args.input),
        "materials": materials,
        "warnings": warnings,
        "stats": {
            "units": len(units),
            "required": len(required),
            "by_kind": {},
            "chars": sum(u["chars"] for u in units),
            "words": sum(P.word_count(u["text"]) for u in units),
            "protected_tokens": sum(len(u["protected"]) for u in units),
            "units_with_hedge": sum(1 for u in units if u["hedge_level"] > 0),
            "units_with_negation": sum(1 for u in units if u["negators"]),
        },
        "units": units,
    }
    for u in units:
        payload["stats"]["by_kind"][u["kind"]] = payload["stats"]["by_kind"].get(u["kind"], 0) + 1

    P.write_json(os.path.join(args.out, "units.json"), payload)
    P.write_text(os.path.join(args.out, "units.md"), render_units_md(payload))
    P.write_json(os.path.join(args.out, "extract_report.json"), {
        "status": "ok" if required else "partial",
        "case_id": payload["case_id"], "register": register,
        "language": language, "stats": payload["stats"],
        "materials": materials, "warnings": warnings,
        "generated_at": P.now_iso(),
    })

    print(json.dumps({
        "ok": True, "case_id": payload["case_id"], "register": register,
        "register_detected": register_detected, "language": language,
        "units": len(units), "required": len(required),
        "by_kind": payload["stats"]["by_kind"],
        "protected_tokens": payload["stats"]["protected_tokens"],
        "out": os.path.abspath(args.out),
    }, ensure_ascii=False))
    return 0


def render_units_md(payload) -> str:
    st = payload["stats"]
    lines = [
        "# units.md — 逐句工作单",
        "",
        f"- case_id: `{payload.get('case_id')}`",
        f"- 文体 register: **{payload.get('register')}**"
        f"（判定依据：{payload.get('register_evidence')}；detected={payload.get('register_detected')}）",
        f"- 语言: **{payload.get('language')}**",
        (f"- 资源入口 resources.yaml: `{(payload.get('resources_entry') or {}).get('path')}`"
         if payload.get("resources_entry") else "- 资源入口 resources.yaml: 未提供"),
        f"- 单元 {st['units']}（其中必修 required {st['required']}），"
        f"字符 {st['chars']}，受保护 token {st['protected_tokens']}",
        f"- 含限定词的单元 {st['units_with_hedge']}；含否定的单元 {st['units_with_negation']}",
        "",
        "> 每一步都只改 `required` 且 `translate=true` 的单元；`protected` 里的 token 必须原样保留。",
        "> 改完写 `polished.json`（pid → 改文/类型/理由），然后跑 verify.py。",
        "",
    ]
    for u in payload["units"]:
        flag = "必修" if u["required"] else "不计覆盖"
        hed = ("H%d" % u["hedge_level"]) if u["hedge_level"] else "H0"
        neg = "NEG" if u["negators"] else "---"
        lines.append(f"## `{u['pid']}` · {u['kind']} · {flag} · {hed} · {neg}")
        lines.append("")
        lines.append(f"- 定位：`{u['locator']}`" + (f"（章节：{u['section']}）" if u["section"] else ""))
        if u["protected"]:
            lines.append(f"- 受保护 token：{', '.join('`%s`' % p for p in u['protected'][:12])}")
        if u["hedges"]:
            lines.append("- 限定词：" + ", ".join(f"{h['term']}(L{h['level']})" for h in u["hedges"]))
        if u["negators"]:
            lines.append(f"- 否定标记：{', '.join(u['negators'])}")
        links = {k: v for k, v in u["links"].items() if v}
        if links:
            lines.append("- 关系词：" + "; ".join(f"{k}={v}" for k, v in links.items()))
        lines.append("")
        lines.append("```text")
        lines.append(u["text"])
        lines.append("```")
        lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
