#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ablation.py — 消融实验：逐项关掉核验器的一个检查，看 17 类注入缺陷里有多少会漏检。

为什么需要它：
「我的核验器很严」是自述；「关掉 A 检查后，D02/D16 两类缺陷立刻不再被报出」
才是证据。评审关心的是**每一项能力各自挡住了什么**，这也正是"创新证据"要看的东西。

做法：用 selftest.py 的 17 个注入用例（D01–D17）当被测集，
逐个屏蔽 verify.py 里某个 code 的产出，重跑全部用例，
统计"期望命中的 code 全部失守"的用例数。

用法：
  python3 ablation.py                 # 全量消融
  python3 ablation.py --out report.json
退出码：0 完成 / 1 基线就不通过（说明注入集本身失效）
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import polishlib as P  # noqa: E402
import extract as extract_mod  # noqa: E402
import verify as verify_mod  # noqa: E402
import selftest as st  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def quiet(fn, argv):
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return fn(argv)


def build_base(tmp):
    work = os.path.join(tmp, "work")
    inp = os.path.join(tmp, "input")
    os.makedirs(work, exist_ok=True)
    os.makedirs(inp, exist_ok=True)
    shutil.copy(st.CASE, os.path.join(inp, "case.json"))
    quiet(extract_mod.main, ["--input", inp, "--text", st.SRC, "--out", work])
    quiet(st.__dict__["glossary"].main if "glossary" in st.__dict__ else __import__("glossary").main,
          ["--work", work])
    good = json.load(open(st.GOOD, encoding="utf-8"))
    shutil.copy(st.GLOSS, os.path.join(work, "glossary.json"))
    P.write_json(os.path.join(work, "polished.json"), good)
    return work, inp, good


def run_case(base_work, entries, spec, blocked_code=None):
    """跑一个注入用例；blocked_code 不为 None 时把它从产出里滤掉。"""
    work = os.path.join(base_work, "_ab")
    os.makedirs(work, exist_ok=True)
    for fn in ("units.json", "glossary.json"):
        src = os.path.join(base_work, fn)
        if os.path.isfile(src):
            shutil.copy(src, os.path.join(work, fn))
    mutated = st.mutate(entries, spec["pid"], **spec["changes"])
    P.write_json(os.path.join(work, "polished.json"),
                 {"schema": "academic-polish/polished/v1",
                  "polished": [mutated[k] for k in sorted(mutated)]})

    orig_add = verify_mod.Findings.add

    def patched(self, code, level, pid=None, detail="", locator=None,
                original=None, revised=None, evidence=None, fix=None):
        if blocked_code is not None and code == blocked_code:
            return
        return orig_add(self, code, level, pid=pid, detail=detail, locator=locator,
                        original=original, revised=revised, evidence=evidence, fix=fix)

    verify_mod.Findings.add = patched
    try:
        quiet(verify_mod.main, ["--work", work])
        vp = P.read_json(os.path.join(work, "verify.json"), default={}) or {}
    finally:
        verify_mod.Findings.add = orig_add
    got = {f["code"] for f in (vp.get("findings") or [])}
    return [c for c in spec["expect"] if c in got]


def main(argv=None):
    ap = argparse.ArgumentParser(description="核验器消融实验")
    ap.add_argument("--out", default=os.path.join(SKILL, "tests", "ablation_report.json"))
    args = ap.parse_args(argv)

    t0 = time.time()
    tmp = tempfile.mkdtemp(prefix="polish-ablation-")
    try:
        work, inp, good = build_base(tmp)
        entries = st.entry_map(good)

        # 基线：17 个用例必须全部命中
        baseline = {}
        for spec in st.DEFECTS:
            baseline[spec["tid"]] = run_case(work, entries, spec)
        base_ok = all(baseline[s["tid"]] for s in st.DEFECTS)
        if not base_ok:
            print(json.dumps({"ok": False, "reason": "基线未全部命中，注入集失效",
                              "baseline": baseline}, ensure_ascii=False, indent=1))
            return 1

        # 用到的所有 code
        codes = sorted({c for c in baseline.values() for c in c})
        rows = []
        for code in codes:
            missed = []
            for spec in st.DEFECTS:
                if code not in spec["expect"]:
                    continue
                hit = run_case(work, entries, spec, blocked_code=code)
                if not hit:
                    missed.append(spec["tid"])
            rows.append({"blocked_code": code, "defect_cases_relying": missed,
                         "missed_if_removed": len(missed)})
        rows.sort(key=lambda r: (-r["missed_if_removed"], r["blocked_code"]))

        total = len(st.DEFECTS)
        report = {
            "schema": "academic-polish/ablation/v1",
            "generated_at": P.now_iso(),
            "skill_version": P.VERSION,
            "seconds": round(time.time() - t0, 2),
            "fixture": "examples/sample_source.md（合成示例，非正式案例）",
            "method": ("对 verify.py 的每个检查 code，屏蔽它的产出后重跑 17 个注入用例；"
                       "统计期望命中该 code 的用例中，有多少会完全失守。"),
            "baseline_all_detected": base_ok,
            "defect_total": total,
            "rows": rows,
            "coverage": {"codes_with_exclusive_defects":
                         sum(1 for r in rows if r["missed_if_removed"] > 0),
                         "defect_cases": total},
            "limits": [
                "只覆盖 selftest 的 17 个注入用例，不代表全部失效模式。",
                "屏蔽粒度是 code，不是代码行；一个 code 可能由多处判断产出。",
            ],
        }
        os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
        with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=1)
            fh.write("\n")

        print(json.dumps({
            "ok": True, "seconds": report["seconds"], "defect_total": total,
            "rows": [{r["blocked_code"]: r["missed_if_removed"]} for r in rows],
            "out": os.path.abspath(args.out),
        }, ensure_ascii=False, indent=1))
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
