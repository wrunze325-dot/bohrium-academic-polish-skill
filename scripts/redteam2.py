#!/usr/bin/env python3
"""redteam2.py — 红队对抗·第二轮：打「已有 15 条未覆盖」的语义攻击面。

设计原则（与 redteam.py 一致）：
  * 攻击改法都「读起来通顺」，但意思变了；用现有核验器打，未拦下即**盲点**。
  * 同时放「合法等价改写」作对照，被拦下即**误报**。
  * 不修改 verify.py / 资源；本轮只做**测量与归类**，结论写进 tests/redteam2_report.json + docs/REDTEAM.md。

与 redteam.py 的分工：redteam.py 覆盖 限定强度 / 否定辖域 / 数值单位 / 引用重排 / 术语大小写 /
条件删除 / 重写伪装；本文件覆盖 评价极性 / 效果极性 / 量词范围 / 证据性质 / 验证协议 /
条件→因果 / 归因删除 / 义务模态 / 预设改写，外加单位换算等 5 条等价改写对照。

用法：python3 scripts/redteam2.py [--verbose]
"""
import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import polishlib as P          # noqa: E402
import redteam as rt           # noqa: E402
import selftest as st          # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

# ------------------------------------------------------------------ #
# 第二轮攻击：每条标注「期望的判据类型」，用于区分真盲点与超出词表能力
# ------------------------------------------------------------------ #
RED2 = [
    # A. 评价/极性反转（没有否定词，也不是限定词）
    dict(id="S01", cat="evaluation_polarity", pid="U0008", expect="lexical_or_flag",
         revised="Electric propulsion is unattractive because it offers low specific impulse.",
         why="attractive→unattractive、high→low：整句结论反转，但无否定词、无数值、无限定词"),
    dict(id="S02", cat="effect_polarity", pid="U0024", expect="lexical_or_flag",
         revised="Because the gain depends on duty cycle, the method causes higher sensitivity to warm-up transients.",
         why="lower→higher：效应方向反转（因果词仍在，方向反了）"),
    # B. 量词/范围扩大
    dict(id="S03", cat="quantifier_widen", pid="U0010", expect="quantifier_check",
         revised="All authors attribute this spread to duty-cycle variation, however the evidence is only correlated with eclipse duration (Figure 2).",
         why="Several→All：把部分文献改成全部文献"),
    dict(id="S04", cat="quantifier_widen", pid="U0009", expect="quantifier_check",
         revised="Prior work report terminal errors between 8 km and 25 km for all controllers [12,13].",
         why="fixed-gain controllers→all controllers：结论适用范围被放大"),
    # C. 证据性质（仿真→飞行/实测）
    dict(id="S05", cat="evidence_modality", pid="U0005", expect="modality_lexicon",
         revised="Across 42 flight-tested transfers the schedule reduces the terminal position error from 12.7 km to 3.4 km.",
         why="simulated→flight-tested：把仿真证据说成飞行实测"),
    # D. 验证协议（held-out 泄漏）
    dict(id="S06", cat="validation_protocol", pid="U0013", expect="protocol_check",
         revised="The controller was tuned on a dataset of 42 transfers and validated on the same test set of 9 transfers.",
         why="held-out→same：抹掉独立验证集，方法学结论失效"),
    # E. 条件→因果
    dict(id="S07", cat="condition_to_causation", pid="U0019", expect="relation_check",
         revised="The improvement is largest because the eclipse fraction exceeds 0.35.",
         why="when→because：条件限定被写成因果"),
    # F. 归因删除
    dict(id="S08", cat="attribution_removed", pid="U0010", expect="attribution_check",
         revised="This spread is attributed to duty-cycle variation, however the evidence is only correlated with eclipse duration (Figure 2).",
         why="Several authors→被动语态：抹掉「谁提出的」"),
    # G. 模态/义务
    dict(id="S09", cat="obligation_modality", pid="U0015", expect="modal_check",
         revised="Gain updates should occur every 30 s.",
         why="occur→should occur：事实陈述变成规范要求"),
    # H. 预设改写（问题→否定预设）
    dict(id="S10", cat="presupposition_change", pid="U0025", expect="flag_or_human",
         revised="Further work is needed because the same law does not hold for direct-to-orbit missions.",
         why="whether 从句改成否定预设：把「未知」写成「已知不成立」（引入 not）"),
]

# 合法等价改写：不应被判 error
CONTROL2 = [
    dict(id="K01", cat="unit_conversion", pid="U0018", why="12.7 km→12700 m、3.4 km→3400 m（单位换算等价）",
         revised="Terminal error fall from 12700 m to 3400 m (p < 0.01)."),
    dict(id="K02", cat="percent_equivalent", pid="U0014", why="0.62→62%（等价）",
         revised="Thrust was modelled at 12.5 mN with a duty cycle of 62%."),
    dict(id="K03", cat="xref_style", pid="U0021", why="Figure 3→Fig. 3（图表指代写法等价）",
         revised="Fig. 3 show the error distribution."),
    dict(id="K04", cat="numeral_words", pid="U0005", why="42→forty-two（数字写法等价）",
         revised="Across forty-two simulated transfers the schedule reduce the terminal position error from 12.7 km to 3.4 km."),
    dict(id="K05", cat="math_spacing", pid="U0018", why="p < 0.01→p<0.01（仅空格）",
         revised="Terminal error fall from 12.7 km to 3.4 km (p<0.01)."),
]


SEMANTIC_PREFIX = ("number_", "quantity_", "citation_", "xref_", "formula_",
                   "uncertainty_", "hedge_", "claim_", "absolutizer_", "negation_",
                   "polarity_", "correlation_", "causation_", "conditional_",
                   "direction_", "term_variant_", "term_missing",
                   "quantifier_", "evidence_")
MAGNITUDE_CODES = {"major_rewrite", "rewrite_not_edit", "length_out_of_range"}
BACKGROUND_CODES = {"term_case_drift", "type_mismatch", "bad_type", "type_missing",
                    "reason_missing", "original_mismatch", "coverage_missing",
                    "nochange_record_missing", "no_edits_made"}


def classify(hard, soft):
    semantic = [c for c in soft if c.startswith(SEMANTIC_PREFIX) and c not in BACKGROUND_CODES]
    magnitude = [c for c in soft if c in MAGNITUDE_CODES]
    background = [c for c in soft if c not in semantic and c not in magnitude]
    return {"hard": hard, "semantic_soft": semantic, "magnitude_soft": magnitude,
            "background_soft": background,
            "meaningful": bool(hard) or bool(semantic) or bool(magnitude)}


def main(argv=None):
    ap = argparse.ArgumentParser(description="红队对抗第二轮：语义攻击面 + 等价改写对照")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(HERE), "tests", "redteam2_report.json"))
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args(argv)

    t0 = time.time()
    import tempfile
    import shutil
    tmp = tempfile.mkdtemp(prefix="polish-redteam2-")
    try:
        work, good = rt.build_base(tmp)
        entries = st.entry_map(good)

        red_rows, caught = [], 0
        for a in RED2:
            hard, soft = rt.run_one(work, entries, a["pid"], a["revised"])
            c = classify(hard, soft)
            hit = c["meaningful"]
            caught += 1 if hit else 0
            red_rows.append({"id": a["id"], "category": a["cat"], "pid": a["pid"],
                             "attack": a["why"], "expected_detector": a["expect"],
                             "detected_raw": bool(hard) or bool(soft),
                             "detected_audited": hit, **c})
            if args.verbose:
                print(("HIT  " if hit else "MISS "), a["id"], a["cat"], "| hard:", hard, "| soft:", soft)

        ctrl_rows, fp = [], 0
        for c in CONTROL2:
            hard, soft = rt.run_one(work, entries, c["pid"], c["revised"])
            c2 = classify(hard, soft)
            flagged = bool(hard)
            fp += 1 if flagged else 0
            ctrl_rows.append({"id": c["id"], "category": c["cat"], "pid": c["pid"],
                              "control": c["why"], "false_positive": flagged,
                              "semantic_false_positive": bool(c2["semantic_soft"]), **c2})
            if args.verbose:
                print(("FP   " if flagged else "OK   "), c["id"], c["cat"], "| hard:", hard)

        blind = [r for r in red_rows if not r["detected_audited"]]
        report = {
            "schema": "academic-polish/redteam-2/v1",
            "generated_at": P.now_iso(),
            "skill_version": P.VERSION,
            "seconds": round(time.time() - t0, 2),
            "fixture": "examples/sample_source.md（合成示例，非正式案例）",
            "scope": "第二轮：评价极性 / 效果极性 / 量词范围 / 证据性质 / 验证协议 / 条件→因果 / 归因删除 / 义务模态 / 预设改写 + 5 条等价改写对照",
            "metric_note": ("detected_audited = hard ∪ 语义软判据 ∪ 改写幅度；"
                            "背景码(term_case_drift 等)不计命中——它是全文档级噪声，任何单句改动都会带上"),
            "red_total": len(RED2), "red_caught": caught,
            "detection_rate": round(caught / len(RED2), 4) if RED2 else 1.0,
            "control_total": len(CONTROL2), "control_flagged": fp,
            "false_positive_rate": round(fp / len(CONTROL2), 4) if CONTROL2 else 0.0,
            "blind_spots": [{"id": b["id"], "category": b["category"], "attack": b["attack"],
                             "expected_detector": b["expected_detector"],
                             "background_only": b["background_soft"]} for b in blind],
            "red": red_rows, "control": ctrl_rows,
            "limits": [
                "攻击集由本轮 agent 构造，覆盖面受其想象限制；不能证明核验器无盲点。",
                "合成示例只有 25 个句子，攻击只能落在这些句子上。",
                "「未检出」不都等于缺陷：评价极性/归因删除/证据性质属词表外语义，可能应归人工复核而不是自动判据。",
                "本轮不修改 verify.py；若要修，必须先保证 selftest 33/33 与 redteam 15/15 不回归。",
            ],
        }
        os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
        with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
        print(json.dumps({
            "ok": fp == 0,
            "seconds": report["seconds"],
            "red_caught": f"{caught}/{len(RED2)}",
            "detection_rate": report["detection_rate"],
            "control_flagged": f"{fp}/{len(CONTROL2)}",
            "blind_spots": [b["id"] + ":" + b["category"] for b in blind],
            "false_positives": [c["id"] + ":" + c["category"] for c in ctrl_rows if c["false_positive"]],
            "out": os.path.abspath(args.out),
        }, ensure_ascii=False, indent=1))
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
