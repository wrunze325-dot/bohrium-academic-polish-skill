#!/usr/bin/env python3
"""audit_redteam.py — 红队报告口径审计：把「命中」拆成 硬判据 / 语义软判据 / 背景噪声。

为什么需要：redteam.py 用 `hit = bool(hard) or bool(soft)` 计命中，但 `term_case_drift`
是**全文档级**扫描（锁定术语在别的句子里有大小写变体），任何一次单句改动都会带上它 →
「soft 非空」不能证明攻击被语义判据抓到。本脚本用三分法重算：

  hard      = blocking/error 级判据（硬失败）
  semantic  = warning/human_review 级里**与语义相关**的判据（claim_*/negation_*/number_*/...）
  background= 全文档噪声或台账类判据（term_case_drift / type_mismatch / rewrite_not_edit / ...）

只有 hard ∪ semantic 非空才算「真检出」。同时按其 CONTROL 侧统计硬误报。

用法：python3 scripts/audit_redteam.py [--out tests/redteam_audit.json]
"""
import argparse
import json
import os
import sys
import tempfile
import shutil
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import polishlib as P          # noqa: E402
import redteam as rt           # noqa: E402
import redteam2 as rt2         # noqa: E402
import selftest as st          # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

SEMANTIC_PREFIX = (
    "number_", "quantity_", "citation_", "xref_", "formula_",
    "uncertainty_", "hedge_", "claim_", "absolutizer_", "negation_",
    "polarity_", "correlation_", "causation_", "conditional_",
    "direction_", "term_variant_", "term_missing",
    "quantifier_", "evidence_",
)
MAGNITUDE_CODES = {"major_rewrite", "rewrite_not_edit", "length_out_of_range"}
BACKGROUND_CODES = {"term_case_drift", "type_mismatch", "bad_type", "type_missing",
                    "reason_missing", "original_mismatch", "coverage_missing",
                    "nochange_record_missing", "no_edits_made"}


def classify(hard, soft):
    semantic = [c for c in soft if c.startswith(SEMANTIC_PREFIX) and c not in BACKGROUND_CODES]
    magnitude = [c for c in soft if c in MAGNITUDE_CODES]
    background = [c for c in soft if c not in semantic and c not in magnitude]
    return {
        "hard": hard,
        "semantic_soft": semantic,
        "magnitude_soft": magnitude,
        "background_soft": background,
        "meaningful": bool(hard) or bool(semantic) or bool(magnitude),
    }


def run_set(work, entries, items, label):
    rows = []
    for a in items:
        hard, soft = rt.run_one(work, entries, a["pid"], a["revised"])
        c = classify(hard, soft)
        rows.append({"id": a["id"], "label": label,
                     "category": a.get("cat") or a.get("category") or "?",
                     "pid": a["pid"], "attack": a.get("why") or a.get("attack") or "",
                     **c})
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description="红队报告口径审计（三分法）")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(HERE), "tests", "redteam_audit.json"))
    args = ap.parse_args(argv)
    t0 = time.time()
    tmp = tempfile.mkdtemp(prefix="polish-audit-")
    try:
        work, good = rt.build_base(tmp)
        entries = st.entry_map(good)
        rows_red1 = run_set(work, entries, rt.RED, "red1")
        rows_red2 = run_set(work, entries, rt2.RED2, "red2")
        rows_ctrl1 = run_set(work, entries, rt.CONTROL, "control1")
        rows_ctrl2 = run_set(work, entries, rt2.CONTROL2, "control2")

        def summarize(rows):
            hard_hits = [r["id"] for r in rows if r["hard"]]
            sem_hits = [r["id"] for r in rows if not r["hard"] and r["semantic_soft"]]
            mag_hits = [r["id"] for r in rows if not r["hard"] and not r["semantic_soft"] and r["magnitude_soft"]]
            blind = [r["id"] for r in rows if not r["meaningful"]]
            n_meaningful = len(hard_hits) + len(sem_hits) + len(mag_hits)
            return {"total": len(rows), "hard_hits": len(hard_hits),
                    "semantic_soft_hits": len(sem_hits), "magnitude_soft_hits": len(mag_hits),
                    "meaningful_hits": n_meaningful,
                    "meaningful_rate": round(n_meaningful / len(rows), 4) if rows else 1.0,
                    "hard_ids": hard_hits, "semantic_ids": sem_hits,
                    "magnitude_ids": mag_hits, "blind_ids": blind}

        s1, s2 = summarize(rows_red1), summarize(rows_red2)
        c1 = {"total": len(rows_ctrl1), "hard_fp": [r["id"] for r in rows_ctrl1 if r["hard"]],
              "semantic_fp": [r["id"] for r in rows_ctrl1 if not r["hard"] and r["semantic_soft"]]}
        c2 = {"total": len(rows_ctrl2), "hard_fp": [r["id"] for r in rows_ctrl2 if r["hard"]],
              "semantic_fp": [r["id"] for r in rows_ctrl2 if not r["hard"] and r["semantic_soft"]]}
        report = {
            "schema": "academic-polish/redteam-audit/v1",
            "generated_at": P.now_iso(),
            "seconds": round(time.time() - t0, 2),
            "method": ("三分法重算：hard=blocking/error；semantic=warning 里与语义相关的判据；"
                       "background=全文档噪声(term_case_drift 等)与台账类判据。"
                       "只有 hard∪semantic 非空才算真检出。"),
            "why": "redteam.py 的 hit=hard or soft 会被 term_case_drift 这类全文档警告污染；本审计只改统计口径，不改核验器。",
            "red1_original_report": {"reported_detection_rate": 1.0, "note": "按硬∪任意软判据计；本审计重算见 red1_audited"},
            "red1_audited": s1,
            "red2_audited": s2,
            "control1_audited": c1,
            "control2_audited": c2,
            "blind_detail": [{"id": r["id"], "set": r["label"], "category": r["category"],
                              "attack": r["attack"],
                              "observed_hard": r["hard"], "observed_semantic": r["semantic_soft"],
                              "background_only": r["background_soft"]}
                             for r in rows_red1 + rows_red2 if not r["meaningful"]],
            "false_positive_detail": [{"id": r["id"], "set": r["label"], "category": r["category"],
                                       "codes": r["hard"], "meaningful": r["meaningful"]}
                                      for r in rows_ctrl1 + rows_ctrl2 if r["hard"]],
            "rows": rows_red1 + rows_red2 + rows_ctrl1 + rows_ctrl2,
            "limits": [
                "合成 fixture 25 句；两轮攻击集由不同 agent 构造，覆盖面仍受限。",
                "软判据归为 semantic 是人工分类，个别 code 可能归错类。",
                "审计只重算红队报告口径，不改变 verify.py 的判定行为。",
            ],
        }
        os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
        with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
        print(json.dumps({"red1": s1, "red2": s2, "control1": c1, "control2": c2,
                          "out": os.path.abspath(args.out)}, ensure_ascii=False, indent=1))
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
