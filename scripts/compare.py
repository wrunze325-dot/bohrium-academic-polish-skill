#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""compare.py — 用同一个核验器给两份改稿打分，度量「增益」。

为什么需要它：说「本 Skill 比基础 Agent 更好」是自述，不是证据。可核验的说法是：
**同一份原文、同一套检查、同一份术语表**，两份输出的失败项和指标各是多少。
这个脚本只做这件事，不替任何一方辩护。

注意它测的是「有没有改坏」，不测「改得漂不漂亮」——后者没有机械判据，
脚本不假装能测。

用法：
  python3 compare.py --work /app/work \
      --baseline baseline_polished.json --skill /app/work/polished.json
  python3 compare.py --work /app/work --baseline a.json --skill b.json --label-a 基础 --label-b Skill
"""
from __future__ import annotations

import argparse
import contextlib
import importlib
import io
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import polishlib as P  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

METRIC_KEYS = [
    "coverage_rate", "number_preservation_rate", "citation_preservation_rate",
    "xref_preservation_rate", "hedge_preservation_rate", "negation_preservation_rate",
    "term_consistency_rate", "edit_record_completeness",
    "minimal_edit_mean_similarity", "overall",
]


def score_one(base_work, polished_path, tag):
    """在临时目录里跑一次 verify，返回 (metrics, counts, codes, status)。"""
    V = importlib.import_module("verify")
    tmp = tempfile.mkdtemp(prefix=f"cmp-{tag}-")
    try:
        for fn in ("units.json", "glossary.json"):
            src = os.path.join(base_work, fn)
            if os.path.isfile(src):
                shutil.copy(src, os.path.join(tmp, fn))
        shutil.copy(polished_path, os.path.join(tmp, "polished.json"))
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            V.main(["--work", tmp])
        vp = P.read_json(os.path.join(tmp, "verify.json"), default=None) or {}
        codes = {}
        for f in vp.get("findings") or []:
            codes[f["code"]] = codes.get(f["code"], 0) + 1
        return vp.get("metrics") or {}, vp.get("counts") or {}, codes, vp.get("status")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description="同一核验器下的两份改稿对照")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--baseline", required=True, help="对照侧的 polished.json")
    ap.add_argument("--skill", default=None, help="本 Skill 的 polished.json（默认 <work>/polished.json）")
    ap.add_argument("--label-a", default="baseline")
    ap.add_argument("--label-b", default="skill")
    ap.add_argument("--out", default=None, help="comparison.json 路径")
    args = ap.parse_args(argv)

    work = os.path.abspath(args.work)
    skill_path = args.skill or os.path.join(work, "polished.json")
    for p in (args.baseline, skill_path):
        if not os.path.isfile(p):
            print(json.dumps({"ok": False, "reason": f"文件不存在：{p}"}, ensure_ascii=False))
            return 4

    mA, cA, kA, sA = score_one(work, args.baseline, "a")
    mB, cB, kB, sB = score_one(work, skill_path, "b")

    rows, deltas = [], {}
    for k in METRIC_KEYS:
        a, b = mA.get(k), mB.get(k)
        d = None
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            d = round(b - a, 4)
            deltas[k] = d
        rows.append({"metric": k, args.label_a: a, args.label_b: b, "delta": d})

    codes = sorted(set(kA) | set(kB))
    code_rows = []
    for c in codes:
        code_rows.append({"code": c, args.label_a: kA.get(c, 0), args.label_b: kB.get(c, 0),
                          "delta": kB.get(c, 0) - kA.get(c, 0)})

    hard_a = (cA.get("blocking", 0) + cA.get("error", 0))
    hard_b = (cB.get("blocking", 0) + cB.get("error", 0))

    out = {
        "schema": "academic-polish/comparison/v1",
        "generated_at": P.now_iso(),
        "work": work,
        "inputs": {args.label_a: os.path.abspath(args.baseline),
                   args.label_b: os.path.abspath(skill_path)},
        "status": {args.label_a: sA, args.label_b: sB},
        "hard_defects": {args.label_a: hard_a, args.label_b: hard_b},
        "counts": {args.label_a: cA, args.label_b: cB},
        "metrics": rows,
        "metric_deltas": deltas,
        "finding_codes": code_rows,
        "statement": (
            f"同一原文、同一核验器、同一术语表下：{args.label_a} 有 {hard_a} 个必须修的缺陷"
            f"（blocking+error），{args.label_b} 有 {hard_b} 个；overall "
            f"{mA.get('overall')} → {mB.get('overall')}。"
            "这是「没改坏」的对照，不覆盖「改得是否更好」——后者需要人工或平台评审。"
        ),
        "limits": [
            "两侧必须是同一份 units.json 生成的改稿，否则对照无效。",
            "本脚本不评估文采、不评估学术正确性；没有相应机械判据的一律不评分。",
            "若对照侧来自别的 Agent，请如实标注来源与提示词；不得把合成的弱基线说成平台基线。",
        ],
    }
    outpath = args.out or os.path.join(work, "comparison.json")
    P.write_json(outpath, out)
    P.write_text(os.path.join(work, "comparison.md"), render_md(out, args.label_a, args.label_b))

    print(json.dumps({
        "ok": True,
        "hard_defects": out["hard_defects"],
        "overall": {args.label_a: mA.get("overall"), args.label_b: mB.get("overall")},
        "improved": [r["metric"] for r in rows if (r["delta"] or 0) > 0],
        "regressed": [r["metric"] for r in rows if (r["delta"] or 0) < 0],
        "out": outpath,
    }, ensure_ascii=False))
    return 0


def render_md(out, la, lb):
    lines = ["# compare.md — 同一核验器下的对照", "",
             f"- 对照侧 A（{la}）：`{out['inputs'][la]}` → status **{out['status'][la]}**",
             f"- 对照侧 B（{lb}）：`{out['inputs'][lb]}` → status **{out['status'][lb]}**",
             f"- 必须修的缺陷：{la} {out['hard_defects'][la]} 个 / {lb} {out['hard_defects'][lb]} 个",
             "", f"> {out['statement']}", "",
             "## 指标", "", f"| 指标 | {la} | {lb} | Δ |", "|---|---|---|---|"]
    for r in out["metrics"]:
        lines.append(f"| {r['metric']} | {r[la]} | {r[lb]} | {r['delta']} |")
    lines += ["", "## 问题分布", "", f"| 检查项 | {la} | {lb} | Δ |", "|---|---|---|---|"]
    for r in out["finding_codes"]:
        lines.append(f"| {r['code']} | {r[la]} | {r[lb]} | {r['delta']} |")
    lines += ["", "## 边界", ""]
    for lim in out["limits"]:
        lines.append(f"- {lim}")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    sys.exit(main())
