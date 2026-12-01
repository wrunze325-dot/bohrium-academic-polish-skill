#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selftest.py — 无网络、无 PDF、无模型的自测。

它证明两件不同的事，缺一不可：

  正向（positive）：正确的最小编辑能顺利通过核验，且装配出完整 result.json；
  反向（defect）  ：把 15 类真实失效模式逐个注入到正确的改稿里，核验必须**报出**
                    对应的问题。只做正向的自测等于没测——一个永远说 ok 的核验器
                    也能过正向。

全部用 examples/sample_source.md（合成示例，不是任何正式案例）跑，不联网、不读 PDF。

用法：
  python3 selftest.py                     # 默认输出 tests/selftest_report.json
  python3 selftest.py --out /tmp/selftest
退出码：0 全部通过 / 1 有失败
"""
from __future__ import annotations

import argparse
import contextlib
import copy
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
import assemble as assemble_mod  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

EX = os.path.join(SKILL, "examples")
SRC = os.path.join(EX, "sample_source.md")
CASE = os.path.join(EX, "case.example.json")
GOOD = os.path.join(EX, "polished.example.json")
GLOSS = os.path.join(EX, "glossary.example.json")


class Runner:
    def __init__(self):
        self.rows = []

    def add(self, tid, kind, title, ok, expect=None, got=None, detail=""):
        self.rows.append({"id": tid, "kind": kind, "title": title, "ok": bool(ok),
                          "expected": expect, "observed": got, "detail": detail})

    def counts(self):
        c = {"total": len(self.rows), "passed": sum(1 for r in self.rows if r["ok"]),
             "failed": sum(1 for r in self.rows if not r["ok"]),
             "defect_tests": sum(1 for r in self.rows if r["kind"] == "defect"),
             "positive_tests": sum(1 for r in self.rows if r["kind"] == "positive")}
        d = [r for r in self.rows if r["kind"] == "defect"]
        p = [r for r in self.rows if r["kind"] == "positive"]
        c["defect_passed"] = sum(1 for r in d if r["ok"])
        c["positive_passed"] = sum(1 for r in p if r["ok"])
        return c


def quiet(fn, argv):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
        rc = fn(argv)
    return rc, buf.getvalue()


def load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def codes_of(verify_payload):
    return sorted({f["code"] for f in verify_payload.get("findings") or []})


# ------------------------------------------------------------------ #
# 缺陷注入：每个都对应一个真实发生过的润色失效
# ------------------------------------------------------------------ #
def entry_map(polished):
    return {e["pid"]: e for e in polished["polished"]}


def mutate(entries, pid, **changes):
    out = copy.deepcopy(entries)
    if changes.get("_delete"):
        out.pop(pid, None)
        return out
    row = out.setdefault(pid, {"pid": pid, "revised": "", "type": None, "reason": None})
    for k, v in changes.items():
        if k.startswith("_"):
            continue
        row[k] = v
    return out


DEFECTS = [
    dict(tid="D01", pid="U0023", expect=["uncertainty_lost", "hedge_removed", "claim_strengthened"],
         title="L1「尚不清楚」+ may 被整句抹掉",
         why="改写把作者明确的不确定陈述写成确定，最伤的语义损失",
         changes=dict(revised="The schedule will generalise to higher thrust levels and only one thrust setting was tested.")),
    dict(tid="D02", pid="U0010", expect=["correlation_to_causation"],
         title="相关被写成因果",
         why="原文只写 correlated with，改文写 causes",
         changes=dict(revised="Several authors attribute this spread to duty-cycle variation; however, the evidence causes the observed spread in eclipse duration (Figure 2).")),
    dict(tid="D03", pid="U0020", expect=["negation_lost"],
         title="否定丢失（No significant difference → A significant difference）",
         why="否定被抹掉，结论直接反转",
         changes=dict(revised="A significant difference was observed between the two gain bounds.")),
    dict(tid="D04", pid="U0018", expect=["number_missing", "number_fabricated"],
         title="数值被顺手指改（12.7 → 12.8）",
         why="润色最不该碰的东西就是数据",
         changes=dict(revised="Terminal error falls from 12.8 km to 3.4 km (p < 0.01).")),
    dict(tid="D05", pid="U0009", expect=["citation_missing"],
         title="文献引用编号丢失",
         why="重排句子时把 [12,13] 掉了",
         changes=dict(revised="Prior work reports terminal errors between 8 km and 25 km for fixed-gain controllers.")),
    dict(tid="D06", pid="U0021", expect=["xref_missing"],
         title="图表指向编号被改（Figure 3 → Figure 4）",
         why="编号对不上，读者找不到图",
         changes=dict(revised="Figure 4 shows the error distribution.")),
    dict(tid="D07", pid="U0014", expect=["number_missing"],
         title="单位被吃掉（12.5 mN → 12.5 m）",
         why="量纲错误，数值看着没变",
         changes=dict(revised="Thrust was modelled at 12.5 m with a duty cycle of 0.62.")),
    dict(tid="D08", pid="U0003", expect=["rewrite_not_edit", "type_mismatch"],
         title="整句重写冒充「修语法」",
         why="标签说是局部修错，差异说是重写",
         changes=dict(revised="Fixed-gain controllers lose accuracy near the eclipse boundary.",
                      type="grammar")),
    dict(tid="D09", pid="U0005", expect=["coverage_missing"], title="漏处理一个必修句子",
         why="覆盖度缺口必须是 blocking", changes=dict(_delete=True)),
    dict(tid="D10", pid="U9999", expect=["polished_unknown_pid"], title="编造 pid",
         why="改文必须回填真实 pid",
         changes=dict(revised="Some sentence that never existed in the source.")),
    dict(tid="D11", pid="U0008", expect=["bad_type"], title="修改类型不在受控表",
         why="type=style 无法审计",
         changes=dict(revised="Electric propulsion is attractive because it offers high specific impulse.",
                      type="style")),
    dict(tid="D12", pid="U0008", expect=["reason_missing"], title="改了但不给理由",
         why="无理由的改动第三方无法判断该不该改",
         changes=dict(revised="Electric propulsion is attractive because it offers high specific impulse.",
                      type="grammar", reason="")),
    dict(tid="D13", pid="U0001", expect=["original_mismatch"], title="声明的原句与原文不符",
         why="原句必须逐字复制，不许凭记忆重写",
         changes=dict(original="Adaptive Gain Scheduling for Low Thrust Orbit Raising",
                      revised="# Adaptive Gain Scheduling for Low-Thrust Orbit Raising",
                      type="no-change")),
    dict(tid="D14", pid="U0013", expect=["term_variant_present"], title="锁定术语仍用变体写法",
         why="术语表写了 dataset，改文还留着 data set",
         changes=dict(revised="The controller was tuned on a data set of 42 transfers and validated on a held-out test set of 9 transfers.",
                      type="no-change")),
    dict(tid="D15", pid="U0006", expect=["register_editorializing", "absolutizer_added"],
         title="润色引入宣传化/主观化语气",
         why="显然/obviously 类表述属于语域漂移",
         changes=dict(revised="These results obviously prove that gain scheduling is completely necessary for reliable low-thrust orbit raising.",
                      type="grammar")),
    dict(tid="D16", pid="U0024", expect=["causation_downgraded"], title="因果被降成相关",
         why="反向改动同样是语义变化",
         changes=dict(revised="Because the gain depends on duty cycle, the method is associated with lower sensitivity to warm-up transients.",
                      type="grammar")),
    dict(tid="D17", pid="U0015", expect=["negation_added"], title="新增了原文没有的否定",
         why="新增否定等于新增主张",
         changes=dict(revised="Gain updates do not occur every 30 s.", type="grammar")),
]


def run_defect(runner, base_work, entries, spec):
    work = os.path.join(base_work, "defect_" + spec["tid"])
    os.makedirs(work, exist_ok=True)
    for fn in ("units.json", "glossary.json"):
        shutil.copy(os.path.join(base_work, fn), os.path.join(work, fn))
    mutated = mutate(entries, spec["pid"], **spec["changes"])
    P.write_json(os.path.join(work, "polished.json"),
                 {"schema": "academic-polish/polished/v1",
                  "polished": [mutated[k] for k in sorted(mutated)]})
    quiet(verify_mod.main, ["--work", work])
    vp = load_json(os.path.join(work, "verify.json"))
    got = codes_of(vp)
    hit = [c for c in spec["expect"] if c in got]
    runner.add(spec["tid"], "defect", spec["title"], bool(hit),
               expect=spec["expect"], got=got,
               detail=("命中 %s" % hit) if hit else ("未报出预期问题；实际报告：%s" % (got[:12],)))


def main(argv=None):
    ap = argparse.ArgumentParser(description="离线自测")
    ap.add_argument("--out", default=os.path.join(SKILL, "tests", "selftest_report.json"))
    ap.add_argument("--keep", action="store_true", help="保留临时工作目录")
    args = ap.parse_args(argv)

    t0 = time.time()
    runner = Runner()
    base = tempfile.mkdtemp(prefix="polish-selftest-")
    work = os.path.join(base, "work")
    inp = os.path.join(base, "input")
    os.makedirs(work, exist_ok=True)
    os.makedirs(inp, exist_ok=True)
    shutil.copy(CASE, os.path.join(inp, "case.json"))
    L = P.lex()   # 词表只加载一次，后面各用例共用

    # ---------- 正向 1：解析 ----------
    rc, _ = quiet(extract_mod.main, ["--input", inp, "--text", SRC, "--out", work])
    units_payload = P.read_json(os.path.join(work, "units.json"), default=None) or {}
    n_units = len(units_payload.get("units") or [])
    runner.add("P01", "positive", "extract.py 解析合成示例", rc == 0 and n_units >= 20,
               expect="exit=0 且 units>=20", got={"rc": rc, "units": n_units},
               detail="解析出 %d 个句子单元" % n_units)

    # ---------- 正向 2：术语 ----------
    rc, _ = quiet(glossary_mod.main, ["--work", work])
    cand = P.read_json(os.path.join(work, "glossary_candidates.json"), default=None) or {}
    runner.add("P02", "positive", "glossary.py 产出候选与写法体检",
               rc == 0 and cand.get("total_candidates", 0) > 0,
               expect="exit=0 且候选>0",
               got={"rc": rc, "candidates": cand.get("total_candidates"),
                    "spelling_findings": len((cand.get("spelling_audit") or {}).get("findings") or [])})

    # ---------- 正向 3：正确改稿通过核验 ----------
    good = load_json(GOOD)
    shutil.copy(GLOSS, os.path.join(work, "glossary.json"))
    P.write_json(os.path.join(work, "polished.json"), good)
    rc, out = quiet(verify_mod.main, ["--work", work])
    vp = load_json(os.path.join(work, "verify.json"))
    m = vp.get("metrics") or {}
    ok3 = (vp.get("status") == "success"
           and (vp.get("counts") or {}).get("blocking", 1) == 0
           and (vp.get("counts") or {}).get("error", 1) == 0)
    runner.add("P03", "positive", "正确的逐句最小编辑通过核验", ok3,
               expect="status=success 且 blocking=0 error=0",
               got={"status": vp.get("status"), "counts": vp.get("counts"),
                    "overall": m.get("overall")},
               detail="overall=%s，保真 %s/%s/%s" % (
                   m.get("overall"), m.get("number_preservation_rate"),
                   m.get("citation_preservation_rate"), m.get("xref_preservation_rate")))

    # ---------- 正向 4：装配 result.json ----------
    outdir = os.path.join(base, "out")
    rc, _ = quiet(assemble_mod.main,
                  ["--work", work, "--out", outdir, "--case", os.path.join(inp, "case.json")])
    res = P.read_json(os.path.join(outdir, "result.json"), default=None) or {}
    contract = res.get("output_contract") or {}
    ok4 = (rc == 0 and res.get("case_id") == "example-001"
           and res.get("status") == "success"
           and res.get("case_status") == "complete"
           and len(res.get("edits") or []) >= 20
           and contract.get("satisfied") is True
           and os.path.isfile(os.path.join(outdir, "changes.md")))
    runner.add("P04", "positive", "assemble.py 装配 result.json 与交付件", ok4,
               expect="status=success、合同字段全填、edits 全覆盖",
               got={"rc": rc, "status": res.get("status"),
                    "case_status": res.get("case_status"),
                    "edits": len(res.get("edits") or []),
                    "contract_satisfied": contract.get("satisfied"),
                    "unmapped": contract.get("unmapped_fields")})

    # ---------- 正向 5：零改动也应通过（不改不是错） ----------
    # 注意：这里**不带** glossary.json。合成示例第 2 节原文有 "data set"，
    # 一旦锁定 dataset，正确的行为就是报 term_variant_present —— 那是 D14 覆盖的场景，
    # 不是本用例要测的「不改动本身不该被罚」。
    ident = {"schema": "academic-polish/polished/v1",
             "polished": [{"pid": u["pid"], "revised": u["text"], "type": "no-change",
                           "reason": "自测：故意不改"} for u in units_payload["units"]]}
    w2 = os.path.join(base, "identity")
    os.makedirs(w2, exist_ok=True)
    shutil.copy(os.path.join(work, "units.json"), os.path.join(w2, "units.json"))
    P.write_json(os.path.join(w2, "polished.json"), ident)
    quiet(verify_mod.main, ["--work", w2])
    vp2 = load_json(os.path.join(w2, "verify.json"))
    runner.add("P05", "positive", "逐字不改（no-change）不被判为错误",
               (vp2.get("counts") or {}).get("blocking", 1) == 0
               and (vp2.get("counts") or {}).get("error", 1) == 0,
               expect="blocking=0 error=0",
               got={"counts": vp2.get("counts")},
               detail="不改动本身不该被罚，但会以 no_edits_made 提示")

    # ---------- 正向 6：无材料时明确失败而不是编造 ----------
    empty = os.path.join(base, "empty")
    os.makedirs(empty, exist_ok=True)
    rc, _ = quiet(extract_mod.main, ["--input", empty, "--out", os.path.join(base, "w_empty")])
    runner.add("P06", "positive", "没有材料时如实返回失败", rc == 4,
               expect="exit=4", got={"rc": rc})

    # ---------- 正向 7：units 损坏时 assemble 仍写 failed 结果 ----------
    w3 = os.path.join(base, "nouns")
    os.makedirs(w3, exist_ok=True)
    out3 = os.path.join(base, "out_nouns")
    rc, _ = quiet(assemble_mod.main,
                  ["--work", w3, "--out", out3, "--case", os.path.join(inp, "case.json")])
    res3 = P.read_json(os.path.join(out3, "result.json"), default=None) or {}
    runner.add("P07", "positive", "解析失败时仍写出带 case_id 的 failed 结果",
               rc == 4 and res3.get("status") == "failed" and res3.get("case_id") == "example-001",
               expect="exit=4 且 result.json status=failed 带 case_id",
               got={"rc": rc, "status": res3.get("status"), "case_id": res3.get("case_id")})

    # ---------- 正向 8：LaTeX 源码按结构切分（不是塌成一块） ----------
    texdir = os.path.join(base, "tex")
    os.makedirs(texdir, exist_ok=True)
    tex = (
        "\\documentclass{article}\n\\begin{document}\n\\section{Introduction}\n"
        "The experiments were perform on a data set of 42 samples. "
        "Prior work report errors of 12.5 mM at 37 \\textdegree C \\cite{lee2020}.\n"
        "\\begin{equation}\nE = mc^2 \\label{eq:einstein}\n\\end{equation}\n"
        "As shown in Eq. (\\ref{eq:einstein}), the model may generalise, but this remains unclear.\n"
        "\\end{document}\n"
    )
    P.write_text(os.path.join(texdir, "paper.tex"), tex)
    P.write_json(os.path.join(texdir, "case.json"), {"case_id": "tex-selftest"})
    wtex = os.path.join(base, "w_tex")
    quiet(extract_mod.main, ["--input", texdir, "--out", wtex])
    tp = P.read_json(os.path.join(wtex, "units.json"), default=None) or {}
    tunits = tp.get("units") or []
    tex_prot = " ".join(" ".join(x.get("protected") or []) for x in tunits)
    runner.add("P08", "positive", "LaTeX 无空行也能按 \\section/环境切分且保护 \\cite/\\ref",
               len(tunits) >= 5 and "\\cite{lee2020}" in tex_prot
               and "\\ref{eq:einstein}" in tex_prot and "12.5 mM" in tex_prot,
               expect="units>=5，且 \\cite/\\ref/12.5 mM 都在 protected 里",
               got={"units": len(tunits), "protected_sample": tex_prot[:160]},
               detail="preamble 与 \\end{document} 之后的内容应被裁掉")

    # ---------- 正向 9：带 BOM 的 case.json 也能读 ----------
    bomdir = os.path.join(base, "bom")
    os.makedirs(bomdir, exist_ok=True)
    with open(os.path.join(bomdir, "case.json"), "w", encoding="utf-8-sig") as fh:
        fh.write('{"case_id": "bom-001", "register": "journal"}')
    shutil.copy(SRC, os.path.join(bomdir, "sample.md"))
    wbom = os.path.join(base, "w_bom")
    quiet(extract_mod.main, ["--input", bomdir, "--out", wbom])
    bp = P.read_json(os.path.join(wbom, "units.json"), default=None) or {}
    runner.add("P09", "positive", "带 UTF-8 BOM 的 case.json 正确解析出 case_id",
               bp.get("case_id") == "bom-001",
               expect="case_id=bom-001", got={"case_id": bp.get("case_id")},
               detail="用 utf-8 读会把 BOM 当成正文首字符，导致 JSON 解析失败")

    # ---------- 正向 10：中文材料能切句并识别限定/否定 ----------
    cn = P.split_sentences("该结果可能推广，但由于只测试一种设置，这一点尚不清楚。另一组未观察到显著差异。")
    lv, hits, _ = L.hedge_levels("该结果可能推广，但这一点尚不清楚。")
    runner.add("P10", "positive", "中文切句与中文限定/否定识别",
               len(cn) == 2 and lv == 2 and L.negation_hits("未观察到显著差异"),
               expect="2 句；最强等级 L2（可能）；否定识别到 未",
               got={"sentences": len(cn), "level": lv,
                    "neg": L.negation_hits("未观察到显著差异")})

    # ---------- 库级单测 ----------
    L = P.lex()
    sents = P.split_sentences(
        "The samples was analysed at 12.5 mM, as described in Sec. 3.2 and Eq. (4). "
        "Prior work reports 8 km [12,13]. Figure 3 shows the spread.")
    runner.add("L01", "positive", "切句不在小数/缩写/引用处断开", len(sents) == 3,
               expect=3, got=len(sents), detail=str(sents)[:300])

    q = {x["norm"] for x in P.extract_quantities("42 simulated, 12.5 mN, 0.62 duty, 30 s, (p < 0.01)")}
    runner.add("L02", "positive", "带单位的量不丢单位、不误吃单词首字母",
               {"12.5mN", "0.62", "30s", "p<0.01"} <= q and not any(x.endswith(("m", "s")) and x[:-1] == "42" for x in q),
               expect="包含 12.5mN/0.62/30s/p<0.01，且不含 '42s'", got=sorted(q))

    lvl, hits, _ = L.hedge_levels("These results may suggest that the effect is associated with dose.")
    runner.add("L03", "positive", "限定强度取最强等级", lvl == 3,
               expect="L3（suggest/associated with）", got={"level": lvl, "hits": [h[1] for h in hits]})

    lvl1, _, _ = L.hedge_levels("Whether this holds at scale remains unclear.")
    runner.add("L04", "positive", "L1 不确定陈述被识别", lvl1 == 1, expect=1, got=lvl1)

    runner.add("L05", "positive", "'data set' 不匹配 'dataset'（变体检查不假阳性）",
               P.count_form("data set", "the dataset was split") == 0
               and P.count_form("data set", "the data set was split") == 1,
               expect="0 与 1", got=[P.count_form("data set", "the dataset was split"),
                                     P.count_form("data set", "the data set was split")])

    links = L.link_profile("The treatment causes recovery; severity is correlated with dose.")
    runner.add("L06", "positive", "因果与相关分别识别",
               links["causal"] and links["correlational"],
               expect="同时命中 causal 与 correlational", got=links)

    # ---------- 缺陷注入 ----------
    entries = entry_map(good)
    for spec in DEFECTS:
        run_defect(runner, work, entries, spec)

    # ---------- 汇总 ----------
    seconds = round(time.time() - t0, 3)
    c = runner.counts()
    report = {
        "schema": "academic-polish/selftest/v1",
        "generated_at": P.now_iso(),
        "skill_version": P.VERSION,
        "fixture": "examples/sample_source.md（合成示例，非任何正式案例）",
        "seconds": seconds,
        "counts": c,
        "results": runner.rows,
        "method": {
            "positive": "正确改稿 / 零改动 / 无材料 / 解析失败 四条路径都要给出预期行为",
            "defect": "把 17 类真实润色失效注入到正确改稿中，核验必须报出对应问题；"
                      "只做正向自测无法区分「核验器有效」与「核验器永远说 ok」",
        },
        "limits": [
            "自测只证明核验逻辑按设计工作，不证明某个具体改稿的文采或学术正确性。",
            "合成示例的数值与结论均为虚构，仅用于触发检查分支。",
        ],
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    out_path = os.path.abspath(args.out)
    try:
        with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
    except OSError as exc:
        # Skill 目录在评测环境里通常是只读挂载（/skills/weekly-skill）。
        # 默认 --out 指到 tests/ 会写不进去；这里退到临时目录，而不是让自测失败。
        fallback = os.path.join(tempfile.gettempdir(), "selftest_report.json")
        with open(fallback, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
        print(f"[selftest] 写入 {out_path} 失败（{exc}），已改写到 {fallback}", file=sys.stderr)
        out_path = fallback

    if not args.keep:
        shutil.rmtree(base, ignore_errors=True)
    else:
        print("temp kept at", base)

    fails = [r for r in runner.rows if not r["ok"]]
    print(json.dumps({
        "ok": not fails,
        "passed": c["passed"], "total": c["total"],
        "defect_passed": c["defect_passed"], "defect_tests": c["defect_tests"],
        "positive_passed": c["positive_passed"], "positive_tests": c["positive_tests"],
        "seconds": seconds, "report": out_path,
        "failed": [{"id": r["id"], "title": r["title"], "expected": r["expected"],
                    "observed": r["observed"]} for r in fails],
    }, ensure_ascii=False, indent=1))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
