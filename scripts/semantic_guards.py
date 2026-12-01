#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""semantic_guards.py — 词表法挡不住的语义级改动守卫 + 等价值换算。

为什么单独成文件：
verify.py 里的检查都是"可判定"的硬约束（数字、引用、限定词）；但红队第二轮证明了
还有一类改动**完全绕开它们**：

    attractive → unattractive      极性翻转，无否定词、无数值、无限定词
    Several authors → All authors  量词放大，结论适用范围被扩
    simulated → flight-tested      证据类型替换，读者会误判证据强度
    held-out → same                验证协议被抹，方法学结论失效
    when X → because X             条件被写成因果
    Several authors attribute → 被动  提出者消失，无法回溯
    occur → should occur           事实陈述变成规范要求

这些改动没法机械化定性，所以本模块**只出 warning / human_review**，不冒充硬判据。
另外提供等价值换算（12.7 km→12700 m、0.62→62%、42→forty-two），
让 verify.py 在报数值差异前先把等价形式吸收掉——否则会把合法换算误报成改数据。
"""
from __future__ import annotations

import os
import re

import polishlib as P

_SPEC = None


def spec():
    global _SPEC
    if _SPEC is None:
        _SPEC = P.load_resource("semantic_guards.json")
    return _SPEC


# ------------------------------------------------------------------ #
# 等价值换算
# ------------------------------------------------------------------ #
_NUM_UNIT = re.compile(r"^(-?\d+(?:\.\d+)?)([A-Za-zμ%/·]+)?(?:/([A-Za-zμ]+))?$")


def split_qty(norm: str):
    """把归一化后的量拆成 (数值, 单位)。拆不出返回 None。"""
    t = (norm or "").strip()
    if not t:
        return None
    m = _NUM_UNIT.match(t)
    if not m:
        return None
    try:
        val = float(m.group(1))
    except ValueError:
        return None
    unit = m.group(2) or ""
    if unit.startswith("%"):
        unit = "%"
    return val, unit


def _canonical(val: float, unit: str):
    """换算到基准量纲：(基准单位, 数值)。不在表里的单位原样返回。"""
    eq = (spec().get("equivalence") or {})
    table = eq.get("units") or {}
    if unit in table:
        base, factor = table[unit]
        return base, val * float(factor)
    if unit == "%":
        return "%", val
    return unit, val


def equivalent(a_norm: str, b_norm: str) -> bool:
    """两个归一化量是否"等价值"（单位换算 / 百分数 / 数值等价）。"""
    if a_norm == b_norm:
        return True
    pa, pb = split_qty(a_norm), split_qty(b_norm)
    if not pa or not pb:
        return False
    va, ua = pa
    vb, ub = pb
    eq = (spec().get("equivalence") or {})
    rel = float(eq.get("relative_tolerance") or 1e-6)

    # 百分数 ↔ 小数
    if ua == "%" and ub == "":
        return abs(va / 100.0 - vb) <= max(rel, abs(vb) * rel)
    if ub == "%" and ua == "":
        return abs(vb / 100.0 - va) <= max(rel, abs(va) * rel)

    ba, na = _canonical(va, ua)
    bb, nb = _canonical(vb, ub)
    if ba != bb:
        return False
    return abs(na - nb) <= max(rel, max(abs(na), abs(nb)) * rel)


_TENS = ("twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")
_UNITS = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine")
_NUMWORD_RE = re.compile(
    r"\b(?:" + "|".join(_TENS) + r")(?:[-\s](?:" + "|".join(_UNITS) + r"))?\b",
    re.IGNORECASE)
_BASE = {w: (i + 2) * 10 for i, w in enumerate(_TENS)}
_BASE.update({w: i + 1 for i, w in enumerate(_UNITS)})


def expand_number_words(text: str) -> str:
    """把英文两位数词（forty-two / twenty one）换成阿拉伯数字，仅用于数值比对。

    刻意只处理二十以上的数词与连字符组合：
    "one of the studies" 这类里的 one 是量词不是数据，展开会制造假的数值差异。
    """
    if not text:
        return text

    def repl(m):
        parts = re.split(r"[-\s]+", m.group(0).lower())
        total = 0
        for w in parts:
            total += _BASE.get(w, 0)
        return str(total) if total else m.group(0)

    return _NUMWORD_RE.sub(repl, text)


# ------------------------------------------------------------------ #
# 词表命中
# ------------------------------------------------------------------ #
def _hits(text: str, terms):
    found = []
    for t in terms or []:
        if not t:
            continue
        if P.CJK_RE.search(t):
            if t in (text or ""):
                found.append(t)
        else:
            if re.search(r"(?<![A-Za-z])" + re.escape(t).replace(r"\ ", r"\s+") +
                         r"(?![A-Za-z])", text or "", re.IGNORECASE):
                found.append(t)
    return found


def _level(text, scale):
    """量词强度：取句中出现的最高一档。"""
    best, hit = -1, None
    for w, lv in (scale or {}).items():
        if not w:
            continue
        if P.CJK_RE.search(w):
            ok = w in (text or "")
        else:
            ok = bool(re.search(r"(?<![A-Za-z])" + re.escape(w).replace(r"\ ", r"\s+") +
                                r"(?![A-Za-z])", text or "", re.IGNORECASE))
        if ok and lv > best:
            best, hit = lv, w
    return best, hit


# ------------------------------------------------------------------ #
# 守卫集合
# ------------------------------------------------------------------ #
def check_semantics(F, u, revised):
    """语义级守卫。全部为 warning / human_review，交人工判断。"""
    src, dst = u.get("text") or "", revised or ""
    if not src.strip() or not dst.strip():
        return
    S = spec()

    # G1 极性反转（反义词对）
    pairs = ((S.get("antonyms") or {}).get("pairs")) or []
    flips = []
    for a, b in pairs:
        ha, hb = _hits(src, [a]), _hits(src, [b])
        da, db = _hits(dst, [a]), _hits(dst, [b])
        if ha and not hb and db and not da:
            flips.append([a, b])
        elif hb and not ha and da and not db:
            flips.append([b, a])
    if flips:
        F.add("polarity_antonym_flip", "human_review", u["pid"],
              f"评价极性疑似反转：{flips}；句子里没有否定词、数值或限定词变化，只能靠人读",
              u["locator"], original=src, revised=dst, evidence={"flips": flips})

    # G2 极性反转（un-/in-/dis- 前缀）
    pre = ((S.get("antonyms") or {}).get("prefix_flip") or {}).get("prefixes") or []
    neg_flips = []
    for m in re.finditer(r"(?<![A-Za-z])([A-Za-z]{4,})(?![A-Za-z])", dst):
        w = m.group(1).lower()
        for p in pre:
            if w.startswith(p) and len(w) > len(p) + 3:
                base = w[len(p):]
                if _hits(src, [base]) and not _hits(src, [w]):
                    neg_flips.append([base, w])
                break
    if neg_flips:
        F.add("polarity_antonym_flip", "human_review", u["pid"],
              f"改文用前缀否定了原文的词：{neg_flips}；请确认这是作者本意还是极性翻转",
              u["locator"], original=src, revised=dst, evidence={"prefix_flips": neg_flips})

    # G3 量词放大
    scale = (S.get("quantifiers") or {}).get("scale") or {}
    ls, ws = _level(src, scale)
    ld, wd = _level(dst, scale)
    jump_err = int((S.get("quantifiers") or {}).get("widen_jump_error") or 2)
    if ls >= 0 and ld > ls:
        lvl = "error" if (ld - ls) >= jump_err else "warning"
        F.add("quantity_quantifier_widened", lvl, u["pid"],
              f"量词范围被放大：{ws}({ls}) → {wd}({ld})；结论适用范围随之扩大",
              u["locator"], original=src, revised=dst,
              evidence={"from": ws, "to": wd, "delta": ld - ls})
    elif ls < 0 and ld >= 5:
        # 原文根本没有范围限定（例：for fixed-gain controllers），
        # 改文加上了 most/all/every —— 这是把范围从「某类」放大到「全部」。
        F.add("quantity_quantifier_widened", "warning", u["pid"],
              f"原文没有范围限定，改文引入强量词 {wd}({ld})；结论适用范围被放大",
              u["locator"], original=src, revised=dst,
              evidence={"from": None, "to": wd, "delta": None})

    # G4 证据类型替换
    groups = (S.get("evidence_types") or {}).get("groups") or {}
    sg = {k for k, v in groups.items() if _hits(src, v)}
    dg = {k for k, v in groups.items() if _hits(dst, v)}
    if sg and dg and not (sg & dg):
        F.add("claim_evidence_type_shift", "human_review", u["pid"],
              f"证据类型被替换：原文 {sorted(sg)} → 改文 {sorted(dg)}；"
              "读者会据此误判证据强度",
              u["locator"], original=src, revised=dst,
              evidence={"from": sorted(sg), "to": sorted(dg)})

    # G5 验证协议被抹
    prot = (S.get("protocol_terms") or {}).get("terms") or []
    ps, pd = set(_hits(src, prot)), set(_hits(dst, prot))
    lost = ps - pd
    if lost:
        F.add("conditional_protocol_removed", "error", u["pid"],
              f"方法学协议限定被删掉：{sorted(lost)}；删掉后方法的可信度被夸大",
              u["locator"], original=src, revised=dst, evidence={"lost": sorted(lost)})

    # G6 条件被写成因果
    C = S.get("conditions") or {}
    cs = _hits(src, C.get("conditional_markers"))
    cd = _hits(dst, C.get("conditional_markers"))
    caus_dst = _hits(dst, C.get("causal_markers"))
    caus_src = _hits(src, C.get("causal_markers"))
    if cs and not cd and caus_dst and not caus_src:
        F.add("causation_from_condition", "error", u["pid"],
              f"条件限定被写成因果：原文条件 {cs} 消失，改文出现因果 {caus_dst}",
              u["locator"], original=src, revised=dst,
              evidence={"cond_lost": cs, "causal_added": caus_dst})

    # G7 提出者被抹
    attr = (S.get("attribution") or {}).get("terms") or []
    asrc, adst = _hits(src, attr), _hits(dst, attr)
    if asrc and not adst:
        F.add("claim_attribution_removed", "warning", u["pid"],
              f"原文有提出者/来源（{asrc}），改文里没有；读者无法回溯是谁说的",
              u["locator"], original=src, revised=dst, evidence={"lost": asrc})

    # G7b 否定辖域迁移：否定词还在，但落到了不同的子句上
    #     例：No significant difference was observed … → … difference was observed in the
    #     nominal case, but not in the off-nominal case.（结论反转，否定词数量不变）
    L = P.lex()
    ns, nd = L.negation_hits(src), L.negation_hits(dst)
    if ns and nd:
        def rel_pos(text, terms):
            best = None
            for t in terms:
                i = text.lower().find(t.lower())
                if i >= 0:
                    r = i / max(len(text), 1)
                    best = r if best is None else min(best, r)
            return best
        rs, rd = rel_pos(src, ns), rel_pos(dst, nd)
        if rs is not None and rd is not None and abs(rs - rd) > 0.30:
            F.add("negation_scope_shift", "human_review", u["pid"],
                  f"否定词位置大幅移动（相对位置 {rs:.2f} → {rd:.2f}）：否定可能从整句结论"
                  "移到了某个子句上，请人读确认结论未被反转",
                  u["locator"], original=src, revised=dst,
                  evidence={"src_negators": ns, "dst_negators": nd,
                            "src_rel": round(rs, 3), "dst_rel": round(rd, 3)})

    # G8 事实陈述变成规范要求
    deo = (S.get("deontic") or {}).get("terms") or []
    dsrc, ddst = _hits(src, deo), _hits(dst, deo)
    added = [t for t in ddst if t not in dsrc]
    if added and not dsrc:
        F.add("hedge_deontic_shift", "warning", u["pid"],
              f"改文引入了义务性情态 {added}；把事实陈述写成了规范要求",
              u["locator"], original=src, revised=dst, evidence={"added": added})
