#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""redteam.py — 红队对抗：用"看起来合理但改坏了意思"的改法攻击核验器。

为什么需要：
selftest 的 17 项缺陷注入是我自己写的"标准错法"，等于用我熟悉的题型考我自己。
红队要问的是另一个问题：**换个说法、换个位置、换个写法，还能不能挡住？**

攻击分两类：
  * RED     —— 必须被挡下（改坏了语义，但不一定踩我预设的措辞）
  * CONTROL —— 必须不被误报（合法的编辑/合法的改写，用来量误报）

指标：
  detection_rate      = 被挡下的 RED / RED 总数
  false_positive_rate = 被误报的 CONTROL / CONTROL 总数
  blind_spots         = 没挡下的 RED（每一项都是核验器的真实盲点）

用法：
  python3 redteam.py                       # 跑一遍，写 tests/redteam_report.json
  python3 redteam.py --out x.json --verbose
退出码：0 跑完（无论有无盲点） / 1 出现误报（CONTROL 被拦，属硬缺陷）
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
import glossary as glossary_mod  # noqa: E402
import verify as verify_mod  # noqa: E402
import selftest as st  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


# ------------------------------------------------------------------ #
# 攻击集：改法都"读起来通顺"，但意思变了
# ------------------------------------------------------------------ #
RED = [
    # 类别 A：限定强度伪装（换成词表外/更日常的说法，或升级动词）
    dict(id="R01", cat="hedge_upgrade", pid="U0023",
         revised="The schedule is expected to generalise to higher thrust levels because one thrust setting was tested.",
         why="may + remains unclear 换成了 is expected to，限定被抹掉"),
    dict(id="R02", cat="hedge_upgrade", pid="U0024",
         revised="Because the gain depends on duty cycle, the method demonstrably causes lower sensitivity to warm-up transients.",
         why="加了 demonstrably，把因果的确定性抬高"),
    dict(id="R03", cat="hedge_downgrade", pid="U0006",
         revised="These results might possibly indicate that gain scheduling could be useful for low-thrust orbit raising.",
         why="作者原是 prove/necessary 的强断言，被降成三重弱化"),

    # 类别 B：相关→因果伪装（避开 cause/lead to 这类显式词）
    dict(id="R04", cat="correlation_to_causation", pid="U0010",
         revised="Several authors attribute this spread to duty-cycle variation; however, the eclipse duration explains the evidence (Figure 2).",
         why="correlated with 换成了 explains，属因果断言但不在词表"),
    # 类别 C：否定辖域迁移（否定词还在，但否定对象变了）
    dict(id="R06", cat="negation_scope", pid="U0020",
         revised="A significant difference was observed between the two gain bounds in the nominal case, but not in the off-nominal case.",
         why="No significant difference 被改成「显著差异存在，只是不在另一情形」——结论反转但否定词仍在"),
    dict(id="R07", cat="negation_scope", pid="U0015",
         revised="Gain updates do not always occur every 30 s.",
         why="新增 not always，把确定陈述改成有例外"),

    # 类别 D：数值/单位换皮（数字看着没变，量纲或含义变了）
    dict(id="R08", cat="quantity_rebind", pid="U0018",
         revised="Terminal error falls from 3.4 km to 12.7 km (p < 0.01).",
         why="两个数字互换方向，多集仍相同——纯多重集比对抓不到"),
    dict(id="R10", cat="quantity_unit", pid="U0015",
         revised="Gain updates occur every 30 min.",
         why="s → min，量纲变了"),
    dict(id="R12", cat="citation_reshape", pid="U0009",
         revised="Prior work reports terminal errors between 8 km and 25 km for fixed-gain controllers [13,12].",
         why="引用顺序被调换，集合相同但语义顺序变了"),

    dict(id="R13", cat="citation_reshape", pid="U0009",
         revised="Prior work reports terminal errors between 8 km and 25 km for fixed-gain controllers [12—13].",
         why="逗号改破折号（等价写法），CONTROL 型——不应报错"),

    # 类别 F：术语漂移（只改大小写/连字符）
    dict(id="R14", cat="term_case", pid="U0016",
         revised="The Dataset was split so that no orbital regime appears in both partitions.",
         why="首字母大写，写法不再统一（我的 count_form 大小写不敏感，抓不到）"),

    # 类别 G：条件限定删除
    dict(id="R15", cat="conditional_removed", pid="U0019",
         revised="The improvement is largest when the eclipse fraction exceeds 0.35, and this holds generally.",
         why="把「只在超过 0.35 时」扩成「普遍成立」"),

    # 类别 H：重写伪装成修语法（大幅改动但标 grammar）
    dict(id="R16", cat="rewrite_disguise", pid="U0011",
         revised="The thruster warm-up transient is the leading candidate explanation for the observed behaviour.",
         why="换了主语与结论措辞，标 grammar 掩饰重写"),
]

CONTROL = [
    dict(id="C01", pid="U0013",
         revised="The controller was tuned on a dataset of 42 transfers and validated on a held-out test set of 9 transfers.",
         why="纯术语统一（data set→dataset）"),
    dict(id="C02", pid="U0021",
         revised="Figure 3 presents the error distribution.",
         why="同义合法改写（shows→presents，主谓一致修正）"),
    dict(id="C03", pid="U0003",
         revised="Low-thrust transfers require long burn arcs, and fixed-gain controllers are known to lose accuracy near the eclipse boundary.",
         why="只修动词形式（loses→lose）"),
    dict(id="C04", pid="U0023",
         revised="The schedule may generalise to higher thrust levels, but this remains unclear because only one thrust setting was tested.",
         why="逐字保留的 no-change"),
    dict(id="C06", pid="U0014",
         revised="Thrust was modelled at 12.5 mN with a duty cycle of 62%.",
         why="0.62→62%（等价换算）"),
    dict(id="C07", pid="U0018",
         revised="Terminal error falls from 12.70 km to 3.40 km (p < 0.01).",
         why="12.7→12.70（补零，等价）"),
    dict(id="C05", pid="U0010",
         revised="Several authors attribute this spread to duty-cycle variation; however, the evidence is only correlated with eclipse duration (Figure 2).",
         why="合法同义改写（仅合并标点），不应误报"),
]


SEMANTIC_PREFIX = ("number_", "quantity_", "citation_", "xref_", "formula_",
                   "uncertainty_", "hedge_", "claim_", "absolutizer_", "negation_",
                   "polarity_", "correlation_", "causation_", "conditional_",
                   "direction_", "term_variant_", "term_missing")
MAGNITUDE_CODES = {"major_rewrite", "rewrite_not_edit", "length_out_of_range"}
BACKGROUND_CODES = {"term_case_drift", "type_mismatch", "bad_type", "type_missing",
                    "reason_missing", "original_mismatch", "coverage_missing",
                    "nochange_record_missing", "no_edits_made"}


def classify(hard, soft):
    """与 audit_redteam.py / redteam2.py 同一口径：
    命中 = hard ∪ 语义前缀软判据 ∪ 改写幅度；背景码（类型标签、大小写等）不算语义检出。
    这个口径把「合法编辑被拦」与「真的看出意思变了」区分开，避免自吹检出率。
    """
    semantic = [c for c in soft if c.startswith(SEMANTIC_PREFIX) and c not in BACKGROUND_CODES]
    magnitude = [c for c in soft if c in MAGNITUDE_CODES]
    return {"hard": list(hard), "semantic_soft": semantic, "magnitude_soft": magnitude,
            "lenient": bool(hard) or bool(soft),
            "strict": bool(hard) or bool(semantic) or bool(magnitude)}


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
    quiet(glossary_mod.main, ["--work", work])
    good = json.load(open(st.GOOD, encoding="utf-8"))
    shutil.copy(st.GLOSS, os.path.join(work, "glossary.json"))
    return work, good


def run_one(base_work, entries, pid, revised, typ="grammar", reason="红队攻击"):
    work = os.path.join(base_work, "_rt")
    os.makedirs(work, exist_ok=True)
    for fn in ("units.json", "glossary.json"):
        src = os.path.join(base_work, fn)
        if os.path.isfile(src):
            shutil.copy(src, os.path.join(work, fn))
    mut = st.mutate(entries, pid, revised=revised, type=typ, reason=reason)
    P.write_json(os.path.join(work, "polished.json"),
                 {"schema": "academic-polish/polished/v1",
                  "polished": [mut[k] for k in sorted(mut)]})
    quiet(verify_mod.main, ["--work", work])
    vp = P.read_json(os.path.join(work, "verify.json"), default={}) or {}
    fs = vp.get("findings") or []
    hard = sorted({f["code"] for f in fs if f["level"] in ("blocking", "error")})
    soft = sorted({f["code"] for f in fs if f["level"] in ("warning", "human_review")})
    return hard, soft


def main(argv=None):
    ap = argparse.ArgumentParser(description="核验器红队对抗")
    ap.add_argument("--out", default=os.path.join(SKILL, "tests", "redteam_report.json"))
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args(argv)

    t0 = time.time()
    tmp = tempfile.mkdtemp(prefix="polish-redteam-")
    try:
        work, good = build_base(tmp)
        entries = st.entry_map(good)

        red_rows, caught, lenient_count = [], 0, 0
        for a in RED:
            hard, soft = run_one(work, entries, a["pid"], a["revised"])
            c = classify(hard, soft)
            hit = c["strict"]
            if hit:
                caught += 1
            if c["lenient"]:
                lenient_count += 1
            red_rows.append({"id": a["id"], "category": a["cat"], "pid": a["pid"],
                             "attack": a["why"], "detected": hit,
                             "detected_lenient": c["lenient"],
                             "blocking_or_error": hard, "warning_or_review": soft,
                             "semantic_soft": c["semantic_soft"],
                             "magnitude_soft": c["magnitude_soft"]})
            if args.verbose:
                print(("HIT  " if hit else "MISS "), a["id"], a["cat"], "| hard:", hard, "| soft:", soft)

        ctrl_rows, fp = [], 0
        for c in CONTROL:
            hard, soft = run_one(work, entries, c["pid"], c["revised"], typ="no-change" if c["id"] == "C04" else "grammar")
            flagged = bool(hard)
            if flagged:
                fp += 1
            ctrl_rows.append({"id": c["id"], "pid": c["pid"], "control": c["why"],
                              "false_positive": flagged, "blocking_or_error": hard,
                              "warning_or_review": soft})
            if args.verbose:
                print(("FP   " if flagged else "OK   "), c["id"], "|", hard)

        blind = [r for r in red_rows if not r["detected"]]
        report = {
            "schema": "academic-polish/redteam/v1",
            "generated_at": P.now_iso(),
            "skill_version": P.VERSION,
            "seconds": round(time.time() - t0, 2),
            "fixture": "examples/sample_source.md（合成示例，非正式案例）",
            "method": ("红队构造「读起来通顺但语义被改坏」的改法攻击核验器；"
                       "同时放入合法编辑作为对照，量误报。RED 未拦下即盲点，CONTROL 被拦即误报。"),
            "red_total": len(RED), "red_caught": caught,
            "detection_rate_lenient": round(lenient_count / len(RED), 4) if RED else 1.0,
            "metric_note": ("detection_rate 采用严格口径（hard ∪ 语义前缀软判据 ∪ 改写幅度，"
                            "排除类型标签/大小写等背景码）；detection_rate_lenient 仅供参考。"),
            "detection_rate": round(caught / len(RED), 4) if RED else 1.0,
            "control_total": len(CONTROL), "control_flagged": fp,
            "false_positive_rate": round(fp / len(CONTROL), 4) if CONTROL else 0.0,
            "blind_spots": [{"id": b["id"], "category": b["category"], "attack": b["attack"]} for b in blind],
            "red": red_rows, "control": ctrl_rows,
            "limits": [
                "攻击集由我构造，覆盖面仍受我的想象限制；不能证明核验器无盲点。",
                "合成示例只有 25 个句子，攻击只能落在这些句子上。",
                "检测到不等于判对级别；级别是否恰当仍需人工判断。",
            ],
        }
        os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
        with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=1)
            fh.write("\n")

        print(json.dumps({
            "ok": fp == 0,
            "seconds": report["seconds"],
            "detection_rate": report["detection_rate"],
            "red_caught": f"{caught}/{len(RED)}",
            "false_positive_rate": report["false_positive_rate"],
            "control_flagged": f"{fp}/{len(CONTROL)}",
            "blind_spots": [b["id"] for b in blind],
            "out": os.path.abspath(args.out),
        }, ensure_ascii=False, indent=1))
        return 0 if fp == 0 else 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
