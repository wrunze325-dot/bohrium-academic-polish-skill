#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify.py — 入口 3：逐句机械核验（原文 vs 改文）。

这是本 Skill 的主通道。它只做一件机器能做的事：把「润色把作者的意思改坏了」
拆成一组可判定的检查，并给出定位。它不判断文采，也不判断「这句话该不该改」。

退出码：0 = 无 blocking 且无 error；1 = 有 error 或 blocking（partial/fail）；
        2 = 输入损坏无法核验；3 = 存在 blocking（必须修，不允许交付 success）。

用法：
  python3 verify.py --work /app/work
  python3 verify.py --work /app/work --strict     # warning 也算不通过
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import polishlib as P  # noqa: E402
import semantic_guards as SG  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

LEVELS = ("blocking", "error", "warning", "human_review", "info")

# 改写阈值：改动量超过它就认为不是「编辑」而是「重写」。
SIM_REWRITE = 0.60     # 低于此值：疑似整句重写（warning）
SIM_HARD_REWRITE = 0.30  # 低于此值：几乎重写（error）
LEN_MIN, LEN_MAX = 0.45, 1.90


class Findings:
    def __init__(self):
        self.rows = []

    def add(self, code, level, pid=None, detail="", locator=None,
            original=None, revised=None, evidence=None, fix=None):
        assert level in LEVELS, level
        self.rows.append({
            "code": code, "level": level, "pid": pid, "locator": locator,
            "detail": detail, "original": original, "revised": revised,
            "evidence": evidence, "fix": fix,
        })

    def by_level(self, level):
        return [r for r in self.rows if r["level"] == level]

    def counts(self):
        c = Counter(r["level"] for r in self.rows)
        return {k: c.get(k, 0) for k in LEVELS}


# ------------------------------------------------------------------ #
# polished.json 解析（三种写法都收）
# ------------------------------------------------------------------ #
def load_polished(path, units_by_pid):
    """返回 (entries: {pid: {...}}, problems: [..], raw_sha)。"""
    problems = []
    data = P.read_json(path, default=None)
    if data is None:
        return None, [{"kind": "missing", "detail": f"找不到或无法解析 {path}"}], None

    raw_sha = P.sha256_text(json.dumps(data, ensure_ascii=False, sort_keys=True))
    entries = {}

    def put(pid, revised, typ=None, reason=None, also=None, original=None, notes=None):
        pid = str(pid).strip()
        entries[pid] = {
            "pid": pid,
            "revised": revised if isinstance(revised, str) else "",
            "type": (typ or "").strip() or None,
            "reason": (reason or "").strip() or None,
            "also": also or [],
            "declared_original": original,
            "notes": notes or [],
        }

    if isinstance(data, dict) and isinstance(data.get("polished"), list):
        for row in data["polished"]:
            if not isinstance(row, dict) or not row.get("pid"):
                problems.append({"kind": "bad_row", "detail": f"行缺 pid：{str(row)[:120]}"})
                continue
            put(row.get("pid"), row.get("revised", row.get("text", "")),
                row.get("type"), row.get("reason"), row.get("also"),
                row.get("original"), row.get("notes"))
    elif isinstance(data, dict) and isinstance(data.get("units"), dict):
        for pid, v in data["units"].items():
            if isinstance(v, str):
                put(pid, v)
            elif isinstance(v, dict):
                put(pid, v.get("revised", v.get("text", "")), v.get("type"),
                    v.get("reason"), v.get("also"), v.get("original"), v.get("notes"))
    elif isinstance(data, dict):
        skip = {"schema", "version", "target_language", "instructions", "generated_at",
                "case_id", "notes", "meta"}
        for pid, v in data.items():
            if pid in skip:
                continue
            if isinstance(v, str):
                put(pid, v)
            elif isinstance(v, dict):
                put(pid, v.get("revised", v.get("text", "")), v.get("type"),
                    v.get("reason"), v.get("also"), v.get("original"), v.get("notes"))
    else:
        return None, [{"kind": "bad_shape", "detail": "polished.json 顶层既不是对象也不是列表"}], raw_sha

    # 重复 pid
    dup = Counter()
    if isinstance(data, dict) and isinstance(data.get("polished"), list):
        for row in data["polished"]:
            if isinstance(row, dict) and row.get("pid"):
                dup[str(row["pid"])] += 1
        for pid, n in dup.items():
            if n > 1:
                problems.append({"kind": "duplicate_pid", "detail": f"{pid} 出现 {n} 次"})

    unknown = [pid for pid in entries if pid not in units_by_pid]
    for pid in unknown:
        problems.append({"kind": "unknown_pid",
                         "detail": f"{pid} 不在 units.json 里；改文必须按真实 pid 回填"})
    return entries, problems, raw_sha


# ------------------------------------------------------------------ #
# 单项检查
# ------------------------------------------------------------------ #
VALID_TYPES = None


def valid_types():
    global VALID_TYPES
    if VALID_TYPES is None:
        spec = P.load_resource("change_types.json")
        VALID_TYPES = {t["code"] for t in spec.get("types") or []}
    return VALID_TYPES


def check_quantities(F, u, revised, L):
    # 先做等价值展开与吸收：12.7 km→12700 m、0.62→62%、42→forty-two 都是等价换算，
    # 不能当"改了数据"。红队第二轮把这三种当合法编辑用，原先全被误报。
    src = P.extract_quantities(SG.expand_number_words(u["text"]))
    dst = P.extract_quantities(SG.expand_number_words(revised))
    sc = Counter(q["norm"] for q in src)
    dc = Counter(q["norm"] for q in dst)
    missing, extra = list((sc - dc).elements()), list((dc - sc).elements())
    absorbed = []
    for m in list(missing):
        for e in extra:
            if SG.equivalent(m, e):
                missing.remove(m)
                extra.remove(e)
                absorbed.append({"from": m, "to": e})
                break
    if absorbed:
        F.add("quantity_format_equivalent", "info", u["pid"],
              "以下数值是等价换算，未按改动处理：" + json.dumps(absorbed, ensure_ascii=False)[:200],
              u["locator"], evidence={"absorbed": absorbed})
    sc = Counter(missing)
    dc = Counter(extra)
    for norm, n in (sc - dc).items():
        if not norm:
            continue
        raw = next((q["raw"] for q in src if q["norm"] == norm), norm)
        F.add("number_missing", "error", u["pid"],
              f"原文的量 {raw!r}（归一 {norm!r}）在改文里消失了 {n} 次；数值与单位必须一字不改",
              u["locator"], original=u["text"], revised=revised,
              evidence={"token": raw, "norm": norm},
              fix="把该数值连同单位原样写回；若确实要改格式，理由里写「仅格式，未改数值」")
    for norm, n in (dc - sc).items():
        if not norm:
            continue
        raw = next((q["raw"] for q in dst if q["norm"] == norm), norm)
        F.add("number_fabricated", "error", u["pid"],
              f"改文出现了原文没有的量 {raw!r}（归一 {norm!r}）{n} 次；润色不得新增数据",
              u["locator"], original=u["text"], revised=revised,
              evidence={"token": raw, "norm": norm},
              fix="删除该数值；若它来自别处，请在 uncertainties 里单独说明来源")
    return sc, dc


def check_quantity_binding(F, u, revised):
    """数值换位：原文与改文的量多重集完全相同，但每个量绑定的上下文变了。

    例：`from 12.7 km to 3.4 km` → `from 3.4 km to 12.7 km`（方向被写反）。
    多重集比对对这种改法完全免疫，所以单独比对每个量左右各一个词。
    只报 warning：合法的语序调整也会命中，需人工确认。
    """
    src = P.extract_quantities(u["text"])
    dst = P.extract_quantities(revised)
    if not src:
        return
    if Counter(q["norm"] for q in src) != Counter(q["norm"] for q in dst):
        return  # 数量本身变了，已由 number_missing/fabricated 负责

    def ctx(text, raw):
        i = text.find(raw)
        if i < 0:
            return None
        left = text[:i].split()
        right = text[i + len(raw):].split()
        return (left[-1] if left else "", right[0] if right else "")

    moved = []
    for q in src:
        a = ctx(u["text"], q["raw"])
        b = ctx(revised, q["raw"])
        if a and b and a[0] != b[0] and a[1] != b[1]:
            moved.append({"token": q["raw"], "src_ctx": a, "dst_ctx": b})
    if moved:
        F.add("quantity_rebind", "warning", u["pid"],
              "数值的左右上下文同时变了，疑似把量绑到了别的对象上（例：两端数值互换）："
              + json.dumps(moved, ensure_ascii=False)[:200],
              u["locator"], original=u["text"], revised=revised,
              evidence={"moved": moved})


def check_citations(F, u, revised):
    src = Counter(c["norm"] for c in P.extract_citations(u["text"]))
    dst = Counter(c["norm"] for c in P.extract_citations(revised))
    for norm, n in (src - dst).items():
        F.add("citation_missing", "error", u["pid"],
              f"文献引用 {norm!r} 丢失 {n} 次；引用编号不许改",
              u["locator"], original=u["text"], revised=revised)
    for norm, n in (dst - src).items():
        F.add("citation_added", "error", u["pid"],
              f"改文新增了原文没有的引用 {norm!r}；润色不得引入新文献",
              u["locator"], original=u["text"], revised=revised)
    return src, dst


def check_xrefs(F, u, revised):
    src = Counter(x["num"] for x in P.extract_xrefs(u["text"]))
    dst = Counter(x["num"] for x in P.extract_xrefs(revised))
    for norm, n in (src - dst).items():
        F.add("xref_missing", "error", u["pid"],
              f"图表/公式/章节指向的编号 {norm!r} 丢失 {n} 次；标签可译，编号不可变",
              u["locator"], original=u["text"], revised=revised)
    for norm, n in (dst - src).items():
        F.add("xref_added", "error", u["pid"],
              f"改文新增了原文没有的编号指向 {norm!r}",
              u["locator"], original=u["text"], revised=revised)
    return src, dst


def check_formulas(F, u, revised):
    src = Counter(f["norm"] for f in P.extract_formulas(u["text"]))
    dst = Counter(f["norm"] for f in P.extract_formulas(revised))
    for norm, n in (src - dst).items():
        F.add("formula_missing", "error", u["pid"],
              "公式片段丢失或被改写；公式必须原样保留：%r" % (norm[:80],),
              u["locator"], original=u["text"], revised=revised)
    for norm, n in (dst - src).items():
        F.add("formula_added", "warning", u["pid"],
              "改文新增了公式片段：%r" % (norm[:80],),
              u["locator"], original=u["text"], revised=revised)


def check_strength(F, u, revised, L, entry):
    """限定强度守恒。

    比较的不是一个数字，而是「等级集合」：
      - 最强度上调/下调（claim_strengthened / claim_weakened）；
      - 某一级标记整体消失（hedge_marker_lost）—— 例如 "may ... and suggests" 被改成只剩
        "suggests"，最强度没变，但那句 "may" 已经变成断言了；
      - L1「尚不清楚」消失（uncertainty_lost，blocking）；
      - 限定词全灭（hedge_removed，error）。
    """
    src_lvls = Counter(h["level"] for h in (u["hedges"] or []))
    src_lvl = u["hedge_level"]
    dst_lvl, dst_hits, _ = L.hedge_levels(revised)
    dst_lvls = Counter(l for l, _ in dst_hits)

    recorded = False
    if entry:
        if entry.get("type") in ("hedge", "strength", "claim_strength"):
            recorded = True
        if any(str(a).lower() in ("hedge", "strength", "claim_strength")
               for a in (entry.get("also") or [])):
            recorded = True
        if any(("hedge" in str(n).lower() or "强度" in str(n)) for n in (entry.get("notes") or [])):
            recorded = True

    src_terms = [h["term"] for h in u["hedges"]]
    dst_terms = [h[1] for h in dst_hits]

    if not src_lvl:
        # 原文一个强度标记都没有，改文却引入了 L5 强断言（prove / demonstrate / demonstrably /
        # necessarily / always / must）——这是往作者嘴里塞结论。只对 L5 报，避免把常规的
        # show / indicate 误判（它们本来就常用于 Results）。
        if dst_lvl >= 5:
            F.add("claim_strengthened", "warning", u["pid"],
                  f"原文无任何强度标记，改文引入 L5 强断言：{[h[1] for h in dst_hits]}；"
                  "等于替作者加了未声明的确定性",
                  u["locator"], original=u["text"], revised=revised,
                  evidence={"from": [], "to": [h[1] for h in dst_hits]})
        return src_lvl, dst_lvl

    if src_lvls.get(1) and not dst_lvls.get(1):
        F.add("uncertainty_lost", "blocking", u["pid"],
              f"原文含「尚不清楚/有待研究」级陈述（{[h['term'] for h in u['hedges'] if h['level'] == 1]}），"
              "改文不再有同级表述；这等于把未解问题写成结论",
              u["locator"], original=u["text"], revised=revised,
              evidence={"from": src_terms, "to": dst_terms},
              fix="保留原句对不确定性的表述，或把它移进 uncertainties 并说明理由")
        return src_lvl, dst_lvl

    # hedge_removed 只在「原文有真正的限定/情态（L1–L3）」时触发。
    # L4/L5 是报告动词与强断言（show / prove …），把 show 换成 presents 不改变主张强度，
    # 之前在 CONTROL 用例 C02 上误报过，这里收敛口径。
    real_hedge = any(lv <= 3 for lv in src_lvls)
    if not dst_lvl and real_hedge:
        F.add("hedge_removed", "error", u["pid"],
              f"原文有限定词（最强 L{src_lvl}：{src_terms}），改文一个都没有；"
              "这就是「限定词消失」失效模式",
              u["locator"], original=u["text"], revised=revised,
              evidence={"from": src_terms, "to": []},
              fix="把原来的情态/程度限制写回（may / suggest / appears / 可能 / 提示…），"
                  "或确认后升级并在 hedge_changes 里登记")
        return src_lvl, dst_lvl

    if dst_lvl > src_lvl:
        delta = dst_lvl - src_lvl
        lvl = "error" if (delta >= 2 or not recorded) else "warning"
        F.add("claim_strengthened", lvl, u["pid"],
              f"主张强度上调 L{src_lvl}→L{dst_lvl}（{src_terms} → {dst_terms}），差 {delta} 级；"
              + ("已在修改记录里登记" if recorded else "未登记理由"),
              u["locator"], original=u["text"], revised=revised,
              evidence={"from": src_terms, "to": dst_terms, "delta": delta,
                        "recorded": recorded})
    elif dst_lvl < src_lvl:
        F.add("claim_weakened", "warning", u["pid"],
              f"主张强度下调 L{src_lvl}→L{dst_lvl}（{src_terms} → {dst_terms}）；"
              "静默削弱结论同样是语义改动",
              u["locator"], original=u["text"], revised=revised,
              evidence={"from": src_terms, "to": dst_terms})

    for lvl in sorted(src_lvls):
        if lvl < src_lvl and not dst_lvls.get(lvl):
            lost = [h["term"] for h in u["hedges"] if h["level"] == lvl]
            F.add("hedge_marker_lost", "warning", u["pid"],
                  f"L{lvl} 限定词 {lost} 在改文里整体消失（最强度仍是 L{dst_lvl}）；"
                  "句子局部从限定变成了断言",
                  u["locator"], original=u["text"], revised=revised,
                  evidence={"lost_level": lvl, "lost_terms": lost})

    new_abs = [a for a in L.absolutizers_hit(revised) if a not in (u["absolutizers"] or [])]
    if new_abs:
        F.add("absolutizer_added", "error", u["pid"],
              f"改文引入了原文没有的绝对化表述：{new_abs}",
              u["locator"], original=u["text"], revised=revised)
    return src_lvl, dst_lvl


def check_negation(F, u, revised, L):
    src = u["negators"] or []
    dst = L.negation_hits(revised)
    if src and not dst:
        F.add("negation_lost", "error", u["pid"],
              f"原文有否定标记 {src}，改文没有任何否定；否定被抹掉会让结论反转",
              u["locator"], original=u["text"], revised=revised,
              evidence={"from": src, "to": []})
    elif not src and dst:
        F.add("negation_added", "warning", u["pid"],
              f"改文新增了否定标记 {dst}；新增否定等于新增主张",
              u["locator"], original=u["text"], revised=revised,
              evidence={"from": [], "to": dst})
    elif len(dst) * 2 < len(src):
        F.add("negation_scope_reduced", "human_review", u["pid"],
              f"否定标记数从 {len(src)} 降到 {len(dst)}（{src} → {dst}）；"
              "机器不判否定辖域，需人工读一遍",
              u["locator"], original=u["text"], revised=revised)

    # 极性动词互换
    for a_comp, b_comp in L.polarity_compiled:
        a_terms = [h["term"] for h in P._match_no_overlap(u["text"], a_comp)]
        b_terms = [h["term"] for h in P._match_no_overlap(u["text"], b_comp)]
        a2 = [h["term"] for h in P._match_no_overlap(revised, a_comp)]
        b2 = [h["term"] for h in P._match_no_overlap(revised, b_comp)]
        if (a_terms and not b_terms and b2 and not a2) or (b_terms and not a_terms and a2 and not b2):
            F.add("polarity_flip_suspected", "human_review", u["pid"],
                  f"改文把 {a_terms or b_terms} 换成了 {b2 or a2}；若非有意，这是结论反转",
                  u["locator"], original=u["text"], revised=revised)
            break


def check_links(F, u, revised, L):
    s = u["links"] or {}
    d = L.link_profile(revised)
    if s.get("correlational") and not s.get("causal") and d.get("causal"):
        F.add("correlation_to_causation", "error", u["pid"],
              f"原文只说相关（{s['correlational']}），改文写成因果（{d['causal']}）；"
              "这是润色里最伤的一类改动",
              u["locator"], original=u["text"], revised=revised,
              fix="退回相关表述（associated with / 与…相关），或删掉因果连接词")
    if s.get("causal") and not d.get("causal") and d.get("correlational"):
        F.add("causation_downgraded", "warning", u["pid"],
              f"原文是因果（{s['causal']}），改文降为相关（{d['correlational']}）",
              u["locator"], original=u["text"], revised=revised)
    if s.get("conditional") and not d.get("conditional"):
        F.add("conditional_removed", "error", u["pid"],
              f"原文有条件限定 {s['conditional']}，改文没有了；主张范围被放宽",
              u["locator"], original=u["text"], revised=revised)

    sdir, ddir = u["direction"] or {}, L.direction_counts(revised)
    up = len(sdir.get("increase") or []) - len(ddir.get("increase") or [])
    down = len(sdir.get("decrease") or []) - len(ddir.get("decrease") or [])
    if (up > 0 and down < 0) or (down > 0 and up < 0):
        F.add("direction_flip_suspected", "human_review", u["pid"],
              f"增减方向词发生净转移（increase {len(sdir.get('increase') or [])}→"
              f"{len(ddir.get('increase') or [])}，decrease "
              f"{len(sdir.get('decrease') or [])}→{len(ddir.get('decrease') or [])}）；"
              "机器不判比较对象，需人工确认方向没被写反",
              u["locator"], original=u["text"], revised=revised)


# ------------------------------------------------------------------ #
# 量词范围 / 证据性质（红队第二轮补的两类语义判据；仅 warning，不改既有 error 判定）
# ------------------------------------------------------------------ #
_QUANT = {
    # level 1=部分, 2=多数, 3=全部
    "some": 1, "several": 1, "a few": 1, "few": 1, "a minority of": 1,
    "a small number of": 1, "part of": 1,
    "many": 2, "most": 2, "a majority of": 2, "usually": 2, "often": 2,
    "all": 3, "every": 3, "each": 3, "always": 3, "any": 3,
}
_SIM_WORDS = ("simulated", "simulation", "numerical", "in silico", "theoretical", "synthetic")
_REAL_WORDS = ("measured", "measurement", "experimental", "empirical", "flight-tested",
               "flight test", "in vivo", "in vitro", "wet-lab")


def _word_hits(text, words):
    low = " " + P.norm_ws(text).lower() + " "
    return [w for w in words if re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", low)]


def check_scope_modality(F, u, revised):
    """量词范围扩大 / 证据性质替换。

    这两类是「词表外语义」：句子读起来完全通顺，但结论的适用范围或证据等级被改了。
    刻意只报 warning —— 机器只能提示"这里可能变了"，最终是否接受由人判断。
    """
    src = u["text"]
    low_s, low_d = P.norm_ws(src).lower(), P.norm_ws(revised).lower()
    src_q = [(w, lv) for w, lv in _QUANT.items()
             if re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", low_s)]
    dst_q = [(w, lv) for w, lv in _QUANT.items()
             if re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", low_d)]
    if src_q and dst_q:
        src_max = max(lv for _, lv in src_q)
        src_terms = {w for w, _ in src_q}
        stronger = [(w, lv) for w, lv in dst_q if lv > src_max and w not in src_terms]
        if stronger:
            F.add("quantifier_widened", "warning", u["pid"],
                  f"量词范围被放大：原文 {[w for w, _ in src_q]} → 改文 {[w for w, _ in dst_q]}；"
                  "若结论的适用范围不是作者本意，需退回原来的量词",
                  u["locator"], original=src, revised=revised)
    s_sim = _word_hits(src, _SIM_WORDS)
    s_real = _word_hits(src, _REAL_WORDS)
    d_real = _word_hits(revised, _REAL_WORDS)
    if s_sim and d_real and not s_real:
        F.add("evidence_modality_changed", "warning", u["pid"],
              f"证据性质被改写：原文是 {s_sim}（仿真/数值/理论），改文出现 {d_real}（实测/实验）；"
              "这会把仿真结论说成实测结论",
              u["locator"], original=src, revised=revised)


def check_register(F, u, revised, L, register):
    prof = (P.load_resource("register_profiles.json").get("profiles") or {}).get(register) or {}
    src_flags = u["register_flags"] or {}
    dst_flags = L.register_flags(revised)
    for kind in ("informal", "promotional", "editorializing", "person"):
        new = [t for t in dst_flags.get(kind, []) if t not in (src_flags.get(kind) or [])]
        if not new:
            continue
        lvl = "warning"
        if kind == "person":
            lvl = "warning"
        F.add(f"register_{kind}", lvl, u["pid"],
              f"改文引入了原文没有的{ {'informal':'口语化','promotional':'宣传化','editorializing':'主观断言','person':'第一人称'}[kind] }表述：{new}"
              f"（目标文体 {register}：{prof.get('zh') or ''}）",
              u["locator"], original=u["text"], revised=revised)


def check_edit_record(F, u, revised, entry):
    changed = P.norm_ws(revised) != P.norm_ws(u["text"])
    if entry is None:
        return changed
    typ = entry.get("type")
    if typ and typ not in valid_types():
        F.add("bad_type", "error", u["pid"],
              f"type={typ!r} 不在受控修改类型表里（见 resources/change_types.json）",
              u["locator"])
    if changed:
        if not typ:
            F.add("type_missing", "error", u["pid"],
                  "句子被改了但没有声明修改类型；没有类型就无法判断这是修错还是重写",
                  u["locator"], original=u["text"], revised=revised)
        if not entry.get("reason"):
            F.add("reason_missing", "error", u["pid"],
                  "句子被改了但没有修改理由；理由缺位的改动无法被第三方复核",
                  u["locator"], original=u["text"], revised=revised)
    else:
        if typ and typ != "no-change" and typ not in ("no_change", "none"):
            F.add("type_mismatch", "warning", u["pid"],
                  f"未改动却标了 type={typ!r}；应为 no-change",
                  u["locator"])
    if entry.get("declared_original") is not None:
        if P.norm_ws(entry["declared_original"]) != P.norm_ws(u["text"]):
            F.add("original_mismatch", "error", u["pid"],
                  "edit 里声明的 original 与 units.json 的原文不一致；原句必须逐字复制，不许凭记忆重写",
                  u["locator"], original=u["text"],
                  revised=entry.get("declared_original"))
    return changed


def check_minimal_edit(F, u, revised, entry):
    changed = P.norm_ws(revised) != P.norm_ws(u["text"])
    if not changed:
        return 1.0, 1.0
    sim = P.similarity(u["text"], revised)
    ratio = (len(revised) / len(u["text"])) if u["text"] else 1.0
    if sim < SIM_HARD_REWRITE:
        F.add("rewrite_not_edit", "error", u["pid"],
              f"与原文相似度仅 {sim:.2f}（<{SIM_HARD_REWRITE}）：这是重写而不是最小编辑；"
              "整句重写是限定词消失的主要来源",
              u["locator"], original=u["text"], revised=revised)
    elif sim < SIM_REWRITE:
        F.add("major_rewrite", "warning", u["pid"],
              f"与原文相似度 {sim:.2f}（<{SIM_REWRITE}）：改动量偏大，请确认每一处都必要",
              u["locator"], original=u["text"], revised=revised)
    if not (LEN_MIN <= ratio <= LEN_MAX):
        F.add("length_out_of_range", "warning", u["pid"],
              f"长度比 {ratio:.2f}（允许 {LEN_MIN}–{LEN_MAX}）；疑似漏句或扩写",
              u["locator"], original=u["text"], revised=revised)

    typ = (entry or {}).get("type")
    if typ in ("grammar", "usage", "format") and sim < 0.75:
        F.add("type_mismatch", "warning", u["pid"],
              f"标为 {typ}（局部修错），但相似度只有 {sim:.2f}：标签说是修错，差异说是重写",
              u["locator"], original=u["text"], revised=revised)
    return sim, ratio


# ------------------------------------------------------------------ #
# 术语表
# ------------------------------------------------------------------ #
def check_terminology(F, units, revised_map, glossary):
    """锁定术语：改文里不许出现变体写法，且锁定形式出现次数不得少于原文。"""
    terms = (glossary or {}).get("terms") or []
    stats = {"locked": 0, "checked": 0, "violations": 0, "rows": []}
    if not terms:
        return stats
    full_src = "\n".join(u["text"] for u in units)
    full_dst = "\n".join(revised_map.get(u["pid"], u["text"]) for u in units)
    count = P.count_form

    for row in terms:
        if not row.get("locked", True):
            continue
        final = (row.get("final") or row.get("zh") or row.get("term") or "").strip()
        en = (row.get("term") or row.get("en") or "").strip()
        variants = [v for v in (row.get("variants") or []) if v and v != final]
        if not final:
            continue
        stats["locked"] += 1
        src_n = count(en or final, full_src) if (en or final) else 0
        dst_n = count(final, full_dst)
        bad = []
        for v in variants:
            n = count(v, full_dst)
            if n:
                bad.append((v, n))
        stats["checked"] += 1
        row_out = {"term": en or final, "final": final, "source_occurrences": src_n,
                   "revised_occurrences": dst_n, "variant_forms_found": bad}
        if bad:
            stats["violations"] += 1
            F.add("term_variant_present", "error", None,
                  f"锁定术语 {final!r} 出现变体写法 {bad}；一条术语只准一个写法",
                  None, evidence=row_out)
        elif src_n and dst_n < src_n:
            stats["violations"] += 1
            F.add("term_missing", "error", None,
                  f"锁定术语 {final!r} 原文出现 {src_n} 次，改文只有 {dst_n} 次；术语被换掉或漏译",
                  None, evidence=row_out)
        # 大小写一致性：锁定写法以外的非句首大写变体 → warning
        if final and not P.CJK_RE.search(final):
            pat = re.compile(r"(?<![A-Za-z])" + re.escape(final) + r"(?![A-Za-z])")
            drift = 0
            for m in re.finditer(re.escape(final), full_dst, re.IGNORECASE):
                piece = m.group(0)
                if piece == final:
                    continue
                prev = full_dst[:m.start()].rstrip()
                at_sentence_start = (prev == "" or prev[-1] in ".!?\n:;")
                if not at_sentence_start:
                    drift += 1
            if drift:
                stats["violations"] += 1
                F.add("term_case_drift", "warning", None,
                      f"锁定术语 {final!r} 在句中出现了 {drift} 处大小写变体；"
                      "写法不统一（句首大写不算）",
                      None, evidence={"term": final, "case_variants": drift})

        stats["rows"].append(row_out)
    return stats


# ------------------------------------------------------------------ #
# 主流程
# ------------------------------------------------------------------ #
def main(argv=None):
    ap = argparse.ArgumentParser(description="逐句机械核验")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--units", default=None, help="覆盖 units.json 路径")
    ap.add_argument("--polished", default=None, help="覆盖 polished.json 路径")
    ap.add_argument("--glossary", default=None, help="覆盖 glossary.json 路径")
    ap.add_argument("--out", default=None, help="verify.json 输出路径")
    ap.add_argument("--strict", action="store_true", help="warning 也算不通过")
    args = ap.parse_args(argv)

    units_path = args.units or os.path.join(args.work, "units.json")
    polished_path = args.polished or os.path.join(args.work, "polished.json")
    glossary_path = args.glossary or os.path.join(args.work, "glossary.json")
    out_path = args.out or os.path.join(args.work, "verify.json")

    payload = P.read_json(units_path)
    if not isinstance(payload, dict) or not payload.get("units"):
        rep = {"schema": P.SCHEMA_VERIFY, "status": "failed",
               "generated_at": P.now_iso(),
               "reason": f"units.json 缺失或损坏：{units_path}；先跑 extract.py",
               "counts": {k: 0 for k in LEVELS}, "findings": []}
        P.write_json(out_path, rep)
        P.write_text(os.path.join(args.work, "verify_report.md"),
                     "# verify_report.md\n\n核验未开始：units.json 缺失或损坏。先跑 extract.py。\n")
        print(json.dumps({"ok": False, "status": "failed", "reason": rep["reason"]},
                         ensure_ascii=False))
        return 2

    units = payload["units"]
    units_by_pid = {u["pid"]: u for u in units}
    L = P.lex()
    F = Findings()

    entries, problems, polished_sha = load_polished(polished_path, units_by_pid)
    for pr in problems:
        lvl = "blocking" if pr["kind"] in ("missing", "bad_shape") else "error"
        F.add(f"polished_{pr['kind']}", lvl, None, pr["detail"])

    if entries is None:
        rev = {}
    else:
        rev = {pid: (e.get("revised") or "") for pid, e in entries.items()}

    required = [u for u in units if u["required"]]
    missing_required = [u["pid"] for u in required if not (rev.get(u["pid"]) or "").strip()]
    if missing_required:
        F.add("coverage_missing", "blocking", None,
              f"{len(missing_required)} 个必修单元没有译文/改文：{missing_required[:12]}"
              + ("…" if len(missing_required) > 12 else ""),
              fix="补全这些 pid 的改文；时间不够时把它们标成 partial 并说明范围")

    stats = {
        "units": len(units), "required": len(required),
        "covered": len(required) - len(missing_required),
        "changed": 0, "unchanged": 0,
    }
    sims, ratios = [], []
    num_ok = num_tot = 0
    cit_ok = cit_tot = 0
    xref_ok = xref_tot = 0
    hedge_changed = hedge_ok = 0
    neg_changed = neg_ok = 0
    typed = reasoned = changed_n = 0

    for u in units:
        if not u["required"]:
            continue
        revised = rev.get(u["pid"])
        if revised is None or not revised.strip():
            continue
        entry = entries.get(u["pid"]) if entries else None
        src = u["text"]
        sc, dc = check_quantities(F, u, revised, L)
        if sc:
            num_tot += sum(sc.values())
            num_ok += sum((sc & dc).values())
        c1, c2 = check_citations(F, u, revised)
        if c1:
            cit_tot += sum(c1.values())
            cit_ok += sum((c1 & c2).values())
        x1, x2 = check_xrefs(F, u, revised)
        if x1:
            xref_tot += sum(x1.values())
            xref_ok += sum((x1 & x2).values())
        check_formulas(F, u, revised)
        check_quantity_binding(F, u, revised)
        SG.check_semantics(F, u, revised)
        s_lvl, d_lvl = check_strength(F, u, revised, L, entry)
        if s_lvl:
            hedge_changed += 1
            if d_lvl >= s_lvl or (entry and entry.get("notes")):
                hedge_ok += 1
        if u["negators"]:
            neg_changed += 1
            if L.negation_hits(revised):
                neg_ok += 1
        check_negation(F, u, revised, L)
        check_links(F, u, revised, L)
        check_scope_modality(F, u, revised)
        check_register(F, u, revised, L, payload.get("register") or "journal")
        changed = check_edit_record(F, u, revised, entry)
        sim, ratio = check_minimal_edit(F, u, revised, entry)
        sims.append(sim)
        ratios.append(ratio)
        if changed:
            stats["changed"] += 1
            changed_n += 1
            if entry and entry.get("type"):
                typed += 1
            if entry and entry.get("reason"):
                reasoned += 1
        else:
            stats["unchanged"] += 1

    glossary = P.read_json(glossary_path, default=None) if os.path.isfile(glossary_path) else None
    term_stats = check_terminology(F, units, rev, glossary)

    # 未改动但类型为 no-change 的记录覆盖度
    nochange_missing = [u["pid"] for u in required
                        if (rev.get(u["pid"]) or "").strip()
                        and P.norm_ws(rev[u["pid"]]) == P.norm_ws(u["text"])
                        and not (entries.get(u["pid"]) if entries else None)]
    if nochange_missing and entries:
        F.add("nochange_record_missing", "warning", None,
              f"{len(nochange_missing)} 个未改动单元没有 no-change 记录；"
              "「不动的决定」也该留痕（不影响覆盖度）")

    if stats["changed"] == 0 and stats["required"] > 0:
        F.add("no_edits_made", "warning", None,
              "本次没有任何句子被改动。如果原文确实没有硬错误，这是正确结果；"
              "否则说明漏改——请回读原文确认，并在 status_reason 里说明判断依据")

    counts = F.counts()
    # status 语义刻意区分：
    #   failed  = 输入不可用（polished.json 缺失/损坏），核验根本没法做；
    #   partial = 核验做了，但还有必须先修的问题（blocking 或 error）——
    #             "有 blocking" 意味着"还不能交付"，不等于"这次运行失败了"；
    #   success = blocking/error 都是 0。
    # 这样它永远不会和 assemble.py 根据覆盖度与缺陷数得出的 case_status 互相矛盾。
    if entries is None:
        status = "failed"
    elif counts["blocking"] or counts["error"]:
        status = "partial"
    elif args.strict and counts["warning"]:
        status = "partial"
    else:
        status = "success"

    metrics = {
        "coverage_rate": round(stats["covered"] / stats["required"], 4) if stats["required"] else 1.0,
        "number_preservation_rate": round(num_ok / num_tot, 4) if num_tot else 1.0,
        "citation_preservation_rate": round(cit_ok / cit_tot, 4) if cit_tot else 1.0,
        "xref_preservation_rate": round(xref_ok / xref_tot, 4) if xref_tot else 1.0,
        "hedge_preservation_rate": round(hedge_ok / hedge_changed, 4) if hedge_changed else 1.0,
        "negation_preservation_rate": round(neg_ok / neg_changed, 4) if neg_changed else 1.0,
        "term_consistency_rate": (
            round(1 - term_stats["violations"] / term_stats["checked"], 4)
            if term_stats["checked"] else 1.0),
        "edit_record_completeness": round((typed + reasoned) / (2 * changed_n), 4) if changed_n else 1.0,
        "minimal_edit_mean_similarity": round(sum(sims) / len(sims), 4) if sims else 1.0,
        "mean_length_ratio": round(sum(ratios) / len(ratios), 4) if ratios else 1.0,
        "changed_sentences": stats["changed"],
        "unchanged_sentences": stats["unchanged"],
        "protected_tokens_checked": num_tot + cit_tot + xref_tot,
    }
    metrics["overall"] = round(
        0.30 * metrics["coverage_rate"]
        + 0.15 * metrics["number_preservation_rate"]
        + 0.10 * metrics["citation_preservation_rate"]
        + 0.10 * metrics["xref_preservation_rate"]
        + 0.15 * metrics["hedge_preservation_rate"]
        + 0.05 * metrics["negation_preservation_rate"]
        + 0.10 * metrics["term_consistency_rate"]
        + 0.05 * metrics["edit_record_completeness"], 4)

    order = {k: i for i, k in enumerate(LEVELS)}
    findings = sorted(F.rows, key=lambda r: (order[r["level"]], r["pid"] or ""))

    report = {
        "schema": P.SCHEMA_VERIFY,
        "version": P.VERSION,
        "generated_at": P.now_iso(),
        "case_id": payload.get("case_id"),
        "status": status,
        "register": payload.get("register"),
        "language": payload.get("language"),
        "inputs": {
            "units": os.path.abspath(units_path),
            "polished": os.path.abspath(polished_path) if os.path.isfile(polished_path) else None,
            "glossary": os.path.abspath(glossary_path) if os.path.isfile(glossary_path) else None,
            "polished_sha256": polished_sha,
            "units_sha256": P.sha256_text(json.dumps(units, ensure_ascii=False, sort_keys=True)),
        },
        "counts": counts,
        "stats": stats,
        "metrics": metrics,
        "terminology": {"locked": term_stats["locked"], "checked": term_stats["checked"],
                        "violations": term_stats["violations"],
                        "rows": term_stats["rows"][:200]},
        "findings": findings,
        "pipeline": {
            "channel_1_rewrite": "polished.json（逐句改文 + 类型 + 理由）",
            "channel_2_audit": "verify.py（本报告：保真、限定、否定、相关因果、术语）",
            "gate": "blocking 必须为 0；error 未清零则 status=partial",
        },
        "limits": [
            "机器只查可判定的东西：数值、单位、引用编号、交叉引用、公式、限定词、否定词、"
            "相关/因果标记、术语写法、改写幅度。",
            "「这句话改得对不对」「译法是否最优」仍需人工判断，见 human_review 类发现。",
            "限定强度是按词表判定的序数量级，不解析句法辖域；升级/降级只是信号。",
            "没有语料库比对，因此不评估「是否更像同行写的」这一层。",
        ],
    }
    P.write_json(out_path, report)
    P.write_text(os.path.join(args.work, "verify_report.md"), render_report(report))

    ok = len(F.by_level("blocking")) == 0 and len(F.by_level("error")) == 0
    if args.strict:
        ok = ok and len(F.by_level("warning")) == 0
    print(json.dumps({
        "ok": ok, "status": status, "counts": counts, "metrics": metrics,
        "top_errors": [{"code": r["code"], "pid": r["pid"], "detail": r["detail"][:120]}
                       for r in F.by_level("blocking") + F.by_level("error")][:8],
    }, ensure_ascii=False))
    if counts["blocking"]:
        return 3
    return 0 if ok else 1


def render_report(rep) -> str:
    m = rep["metrics"]
    c = rep["counts"]
    lines = [
        "# verify_report.md — 逐句核验报告",
        "",
        f"- case_id: `{rep.get('case_id')}`　文体：**{rep.get('register')}**　"
        f"语言：**{rep.get('language')}**",
        f"- 核验状态：**{rep['status']}**　"
        f"blocking {c['blocking']} / error {c['error']} / warning {c['warning']} / "
        f"human_review {c['human_review']}",
        f"- 覆盖 {rep['stats']['covered']}/{rep['stats']['required']} 必修单元；"
        f"改动 {rep['stats']['changed']} 句，未改 {rep['stats']['unchanged']} 句",
        "",
        "## 1. 指标",
        "",
        "| 指标 | 值 | 含义 |",
        "|---|---|---|",
        f"| coverage_rate | {m['coverage_rate']} | 必修单元被处理的比例 |",
        f"| number_preservation_rate | {m['number_preservation_rate']} | 数值/单位保真率 |",
        f"| citation_preservation_rate | {m['citation_preservation_rate']} | 文献引用保真率 |",
        f"| xref_preservation_rate | {m['xref_preservation_rate']} | 图表公式章节编号保真率 |",
        f"| hedge_preservation_rate | {m['hedge_preservation_rate']} | 限定强度守恒率 |",
        f"| negation_preservation_rate | {m['negation_preservation_rate']} | 否定守恒率 |",
        f"| term_consistency_rate | {m['term_consistency_rate']} | 锁定术语一致率 |",
        f"| edit_record_completeness | {m['edit_record_completeness']} | 改动句有类型+理由的比例 |",
        f"| minimal_edit_mean_similarity | {m['minimal_edit_mean_similarity']} | 平均改写相似度（越高越像编辑） |",
        f"| **overall** | **{m['overall']}** | 加权综合（不是平台评分） |",
        "",
        "## 2. 必须修（blocking / error）",
        "",
    ]
    hard = [r for r in rep["findings"] if r["level"] in ("blocking", "error")]
    if not hard:
        lines.append("无。")
    else:
        for r in hard[:80]:
            lines.append(f"- **{r['code']}** `{r['pid'] or '-'}` {r['detail']}")
            if r.get("fix"):
                lines.append(f"  - 修法：{r['fix']}")
    lines += ["", "## 3. 需要人工读（human_review）", ""]
    hr = [r for r in rep["findings"] if r["level"] == "human_review"]
    if not hr:
        lines.append("无。")
    else:
        for r in hr[:60]:
            lines.append(f"- `{r['pid'] or '-'}` **{r['code']}** {r['detail']}")
    lines += ["", "## 4. 提示（warning）", ""]
    wa = [r for r in rep["findings"] if r["level"] == "warning"]
    if not wa:
        lines.append("无。")
    else:
        for r in wa[:60]:
            lines.append(f"- `{r['pid'] or '-'}` **{r['code']}** {r['detail']}")
    lines += ["", "## 5. 边界", ""]
    for lim in rep["limits"]:
        lines.append(f"- {lim}")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    sys.exit(main())
