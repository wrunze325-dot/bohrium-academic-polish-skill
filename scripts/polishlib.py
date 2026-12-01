#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""polishlib.py — 学术语言润色的公共内核。

本文件只做四件事，别的一概不做：

1. 读输入（case.json / task.md / 材料），恢复成「句子单元」；
2. 保护 token（数字、单位、引用、交叉引用、公式）在切句时不被切开；
3. 从一句原文/改文里抽出可比对的证据特征（数量、引用、交叉引用、限定强度、
   否定、相关/因果、方向词、语域标记）；
4. 版本化写盘（UTF-8、\\n、ensure_ascii=False）。

它不判断「句子好不好」，也不调用模型。所有判断都在 verify.py，所有输出在
assemble.py。这样同一份特征可以被改写通道和审校通道共用，也可以被 compare.py
拿去给别人的输出打分。

设计上刻意偏保守：宁可多报一个 warning，也不要静默放过一个丢失的限定词。
"""
from __future__ import annotations

import datetime as dt
import difflib
import hashlib
import io
import json
import os
import re
import sys
import zipfile
from collections import Counter

# ------------------------------------------------------------------ #
# 常量
# ------------------------------------------------------------------ #
SCHEMA_INPUT = "academic-polish/input/v1"
SCHEMA_UNITS = "academic-polish/units/v1"
SCHEMA_GLOSSARY = "academic-polish/glossary/v1"
SCHEMA_POLISHED = "academic-polish/polished/v1"
SCHEMA_VERIFY = "academic-polish/verify/v1"
SCHEMA_RESULT = "academic-polish/result/v1"
VERSION = "1.0.0"

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES_DIR = os.path.join(SKILL_DIR, "resources")

CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
ASCII_WORD_RE = re.compile(r"[A-Za-z]")

# 材料里不当作正文的文件名
SKIP_NAMES = {"case.json", "task.md", "task.txt", "readme.md", "resources.yaml"}
TEXT_EXT = {".md", ".markdown", ".txt", ".tex", ".csv", ".json", ".yaml", ".yml"}
DOC_EXT = TEXT_EXT | {".docx", ".pdf"}

SECTION_KINDS = ("references", "bibliography", "参考文献", "引用文献")


# ------------------------------------------------------------------ #
# 时间 / 哈希 / JSON
# ------------------------------------------------------------------ #
def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).astimezone().isoformat(timespec="seconds")


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes((text or "").encode("utf-8"))


def read_json(path: str, default=None):
    # utf-8-sig：平台的 case.json 可能带 BOM，用 utf-8 读会把 BOM 当成正文首字符导致解析失败
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            with open(path, encoding=enc) as fh:
                return json.load(fh)
        except (OSError, UnicodeDecodeError):
            return default
        except json.JSONDecodeError:
            continue
    return default


def write_json(path: str, obj) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1, sort_keys=False)
        fh.write("\n")
    return path


def write_text(path: str, text: str) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    return path


def write_jsonl(path: str, rows) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return path


def read_text_any(path: str):
    """读文本，返回 (text, encoding)。编码按 BOM → utf-8 → gbk → latin-1 降级。"""
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "big5", "cp1252"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", "replace"), "latin-1"


# ------------------------------------------------------------------ #
# 资源词表
# ------------------------------------------------------------------ #
_CACHE: dict = {}


def load_resource(name: str):
    if name in _CACHE:
        return _CACHE[name]
    data = read_json(os.path.join(RES_DIR, name), default=None)
    if data is None:
        raise SystemExit(
            f"[polishlib] 找不到或无法解析资源 resources/{name}；"
            f"Skill 安装不完整。RES_DIR={RES_DIR}"
        )
    _CACHE[name] = data
    return data


def _entry_regex(s: str):
    """把词表条目编成正则：ASCII 按词边界 + 弹性空白，CJK 按子串。"""
    s = (s or "").strip()
    if not s:
        return None
    if CJK_RE.search(s):
        return re.compile(re.escape(s))
    body = r"\s+".join(re.escape(w) for w in s.split())
    if "-" in s:
        body = body.replace(r"\-", r"[-\s]?")
    if "'" in s:
        body = body.replace(r"\'", r"['\u2019]?")
    return re.compile(r"(?<![A-Za-z])" + body + r"(?![A-Za-z])", re.IGNORECASE)


def _compile_entries(entries):
    out = []
    for idx, e in enumerate(entries or []):
        rx = _entry_regex(e)
        if rx:
            out.append((e, rx, idx))
    return out


def _match_no_overlap(text: str, compiled):
    """返回 [{'term','start','end','idx'}]，长匹配优先，重叠只留一个。"""
    raw = []
    for term, rx, idx in compiled:
        for m in rx.finditer(text):
            raw.append({"term": term, "start": m.start(), "end": m.end(), "idx": idx})
    if not raw:
        return []
    raw.sort(key=lambda h: (h["start"], -(h["end"] - h["start"])))
    kept, cursor = [], -1
    for h in raw:
        if h["start"] >= cursor:
            kept.append(h)
            cursor = h["end"]
    return kept


# ------------------------------------------------------------------ #
# 特征词表（编译一次）
# ------------------------------------------------------------------ #
class Lexicons:
    """限定强度 / 否定 / 相关因果 / 方向词 / 语域标记。"""

    def __init__(self):
        ladder = load_resource("hedge_ladder.json")
        neg = load_resource("negation_lexicon.json")
        links = load_resource("claim_links.json")

        self.hedges = []  # (level:int, compiled)
        for lvl in ("1", "2", "3", "4", "5"):
            spec = ladder.get("levels", {}).get(lvl, {})
            entries = list(spec.get("en") or []) + list(spec.get("zh") or [])
            self.hedges.append((int(lvl), _compile_entries(entries)))

        absl = ladder.get("absolutizers") or {}
        self.absolutizers = _compile_entries(
            list(absl.get("en") or []) + list(absl.get("zh") or [])
        )

        ex = ladder.get("exclusions") or {}
        self.hedge_exclusions = _compile_entries(
            list(ex.get("en") or []) + list(ex.get("zh") or [])
        )

        ng = neg.get("negators") or {}
        self.negators = _compile_entries(list(ng.get("en") or []) + list(ng.get("zh") or []))
        ff = neg.get("false_friend_exclusions") or {}
        self.negation_exclusions = _compile_entries(
            list(ff.get("en") or []) + list(ff.get("zh") or [])
        )
        self.polarity_pairs = (neg.get("polarity_verbs") or {}).get("pairs") or []
        self.polarity_compiled = [
            (_compile_entries([a]), _compile_entries([b])) for a, b in self.polarity_pairs
        ]

        def side(key):
            d = (links.get(key) or {})
            return _compile_entries(list(d.get("en") or []) + list(d.get("zh") or []))

        self.causal = side("causal")
        self.correlational = side("correlational")
        self.conditional = side("conditional")
        direction = links.get("direction") or {}
        inc = direction.get("increase") or {}
        dec = direction.get("decrease") or {}
        self.inc_words = _compile_entries(list(inc.get("en") or []) + list(inc.get("zh") or []))
        self.dec_words = _compile_entries(list(dec.get("en") or []) + list(dec.get("zh") or []))

        # 语域标记（口语化 / 宣传化 / 第一人称）
        self.informal = _compile_entries([
            "a lot of", "lots of", "kind of", "sort of", "pretty much", "really",
            "very", "huge", "huge amount", "tons of", "gonna", "wanna", "can't",
            "don't", "doesn't", "won't", "isn't", "aren't", "it's", "we've",
            "of course", "basically", "actually", "just", "simply",
            "极其", "非常", "十分", "特别", "超级", "相当不错", "很多", "一大堆",
        ])
        self.promotional = _compile_entries([
            "novel", "groundbreaking", "ground-breaking", "revolutionary", "cutting-edge",
            "remarkable", "amazing", "exciting", "unprecedented", "state of the art breakthrough",
            "perfect", "flawless", "powerful", "significant breakthrough",
            "首创", "突破性", "革命性", "国际领先", "填补空白", "首次提出" ,
            "重大突破", "完美", "激动人心", "令人振奋",
        ])
        self.editorializing = _compile_entries([
            "obviously", "clearly", "of course", "undoubtedly", "evidently", "as we all know",
            "it is well known that", "no one can deny",
            "显然", "众所周知", "不言而喻", "毋庸置疑", "显而易见", "大家都知道",
        ])
        self.person = _compile_entries([
            "i think", "i believe", "i feel", "in my opinion", "we think", "we believe",
            "the author thinks", "this author", "笔者认为", "我们认为", "在我看来", "本文认为",
        ])

    # ---- 限定强度 ----
    def hedge_levels(self, text: str):
        """返回 (最强等级 或 0, 命中的 [(level, term)], 被排除的)。"""
        if not text:
            return 0, [], []
        excluded = _match_no_overlap(text, self.hedge_exclusions)
        blocked = [(h["start"], h["end"]) for h in excluded]

        def overlaps_blocked(s, e):
            return any(not (e <= bs or s >= be) for bs, be in blocked)

        hits = []
        cursor = -1
        raw = []
        for lvl, compiled in self.hedges:
            for h in _match_no_overlap(text, compiled):
                if overlaps_blocked(h["start"], h["end"]):
                    continue
                raw.append((h["start"], h["end"], lvl, h["term"]))
        raw.sort(key=lambda r: (r[0], -(r[1] - r[0])))
        for s, e, lvl, term in raw:
            if s >= cursor:
                hits.append((lvl, term))
                cursor = e
        if not hits:
            return 0, [], [h["term"] for h in excluded]
        return max(h[0] for h in hits), hits, [h["term"] for h in excluded]

    def absolutizers_hit(self, text: str):
        return [h["term"] for h in _match_no_overlap(text or "", self.absolutizers)]

    # ---- 否定 ----
    def negation_hits(self, text: str):
        if not text:
            return []
        excluded = _match_no_overlap(text, self.negation_exclusions)
        blocked = [(h["start"], h["end"]) for h in excluded]
        out = []
        for h in _match_no_overlap(text, self.negators):
            if any(not (h["end"] <= bs or h["start"] >= be) for bs, be in blocked):
                continue
            out.append(h["term"])
        return out

    # ---- 相关 / 因果 / 条件 ----
    def link_profile(self, text: str):
        causal = [h["term"] for h in _match_no_overlap(text or "", self.causal)]
        corr = [h["term"] for h in _match_no_overlap(text or "", self.correlational)]
        cond = [h["term"] for h in _match_no_overlap(text or "", self.conditional)]
        return {"causal": causal, "correlational": corr, "conditional": cond}

    def direction_counts(self, text: str):
        up = [h["term"] for h in _match_no_overlap(text or "", self.inc_words)]
        down = [h["term"] for h in _match_no_overlap(text or "", self.dec_words)]
        return {"increase": up, "decrease": down}

    def register_flags(self, text: str):
        return {
            "informal": [h["term"] for h in _match_no_overlap(text or "", self.informal)],
            "promotional": [h["term"] for h in _match_no_overlap(text or "", self.promotional)],
            "editorializing": [h["term"] for h in _match_no_overlap(text or "", self.editorializing)],
            "person": [h["term"] for h in _match_no_overlap(text or "", self.person)],
        }


_LEX: Lexicons | None = None


def lex() -> Lexicons:
    global _LEX
    if _LEX is None:
        _LEX = Lexicons()
    return _LEX


# ------------------------------------------------------------------ #
# 保护 token
# ------------------------------------------------------------------ #
_PATTERN_CACHE = None


def protected_patterns():
    """返回 [(id, label, kind, compiled)]，按匹配优先级排好序。

    顺序不是随便定的：公式/引用/交叉引用必须先于裸数字，否则 "[12,13]" 会先被
    number 吃成 "12" 和 "13"；带单位的量必须先于裸数字，否则 "12.5 mM" 会丢单位。
    """
    global _PATTERN_CACHE
    if _PATTERN_CACHE is not None:
        return _PATTERN_CACHE
    spec = load_resource("protected_patterns.json")
    out = []
    for p in spec.get("patterns") or []:
        flags = re.UNICODE
        if "i" in str(p.get("flag") or ""):
            flags |= re.IGNORECASE
        try:
            compiled = re.compile(p["regex"], flags)
        except re.error as exc:  # 资源写坏就明确报错，不静默丢模式
            raise SystemExit(f"[polishlib] 保护模式 {p.get('id')} 正则无效：{exc}")
        out.append([p.get("id"), p.get("label"), p.get("kind"), compiled])
    _PATTERN_CACHE = [tuple(row) for row in out]
    return _PATTERN_CACHE


MASK_OPEN, MASK_CLOSE = "\u0001", "\u0002"


def mask_protected(text: str):
    """把保护 token 换成占位符，返回 (masked, spans)。spans 顺序即占位符序号。"""
    if not text:
        return text, []
    taken = [False] * len(text)
    spans = []
    for pid, label, kind, rx in protected_patterns():
        for m in rx.finditer(text):
            s, e = m.start(), m.end()
            if s == e:
                continue
            if any(taken[s:e]):
                continue
            for i in range(s, e):
                taken[i] = True
            spans.append({"start": s, "end": e, "text": m.group(0),
                          "kind": kind, "label": label, "id": pid})
    spans.sort(key=lambda x: x["start"])
    if not spans:
        return text, []
    buf, prev = [], 0
    for i, sp in enumerate(spans):
        buf.append(text[prev:sp["start"]])
        buf.append(f"{MASK_OPEN}{i}{MASK_CLOSE}")
        prev = sp["end"]
    buf.append(text[prev:])
    return "".join(buf), spans


UNMASK_RE = re.compile(re.escape(MASK_OPEN) + r"(\d+)" + re.escape(MASK_CLOSE))


def unmask(text: str, spans) -> str:
    if not spans:
        return text

    def rep(m):
        i = int(m.group(1))
        return spans[i]["text"] if 0 <= i < len(spans) else m.group(0)

    return UNMASK_RE.sub(rep, text)


# ------------------------------------------------------------------ #
# 分句
# ------------------------------------------------------------------ #
ABBREV = {
    "al", "e.g", "i.e", "fig", "figs", "eq", "eqs", "no", "nos", "vs", "etc",
    "ref", "refs", "sec", "secs", "tab", "tabs", "dr", "prof", "mr", "mrs", "ms",
    "approx", "ca", "cf", "resp", "suppl", "vol", "pp", "p", "ch", "chap", "ed",
    "eds", "min", "max", "st", "mt", "inc", "ltd", "co", "univ", "dept", "figs",
}

SENT_END = set(".!?。！？；")
CLOSERS = set('"\'”’）)]】》」』')


def _next_real(masked: str, j: int, spans, need: int = 4) -> str:
    """取掩码文本从 j 起的「真实」字符，占位符展开成它原本的文本。

    切句时看下一个字符决定是否断句，但保护 token 已被换成占位符；
    直接看占位符会把 "Figure 3" 的首字符看成控制字符，导致该断的地方不断。
    """
    out, k, n = [], j, len(masked)
    while k < n and len("".join(out)) < need:
        ch = masked[k]
        if ch == MASK_OPEN:
            e = masked.find(MASK_CLOSE, k + 1)
            if e < 0:
                break
            try:
                idx = int(masked[k + 1:e])
            except ValueError:
                break
            out.append(spans[idx]["text"] if 0 <= idx < len(spans) else "")
            k = e + 1
        else:
            out.append(ch)
            k += 1
    return "".join(out)


def split_sentences(text: str):
    """切句。保护 token 已在此函数内部屏蔽，调用方不必预处理。

    中文按 。！？；切；英文按 . ! ? 切，并避开缩写、小数、编号引用。
    """
    if not text or not text.strip():
        return []
    masked, spans = mask_protected(text)
    sentences, buf = [], []
    n = len(masked)
    i = 0
    while i < n:
        ch = masked[i]
        buf.append(ch)
        if ch in SENT_END:
            # 吸收紧随的引号/括号
            j = i + 1
            while j < n and masked[j] in CLOSERS:
                buf.append(masked[j])
                j += 1
            boundary = False
            if ch in "。！？；":
                boundary = True
            else:
                prev_tok = "".join(buf).rstrip(".!?").split()
                word = re.sub(r"[^A-Za-z.]", "", prev_tok[-1].lower()) if prev_tok else ""
                w = word.strip(".")
                is_abbrev = bool(w) and (w in ABBREV or w.split(".")[-1] in ABBREV
                                         or word in ABBREV)
                is_initial = bool(re.search(r"(?<![A-Za-z])[A-Za-z]\.$",
                                            "".join(buf).rstrip()))
                # 小数 / 编号：句点两侧都是数字时不切（3.2 / 1.2.3）
                prev_ch = masked[i - 1] if i > 0 else ""
                next_ch = masked[i + 1] if i + 1 < n else ""
                is_decimal = prev_ch.isdigit() and next_ch.isdigit()
                look = _next_real(masked, j, spans, need=6)
                if is_abbrev or is_initial or is_decimal:
                    boundary = False
                elif look.strip():
                    nxt = re.sub(r"^[\s\)\]\"'”’]+", "", look)
                    boundary = bool(nxt) and (nxt[0].isupper() or nxt[0].isdigit()
                                              or CJK_RE.match(nxt[0]) is not None)
                else:
                    boundary = True
            if boundary:
                raw = "".join(buf).strip()
                if raw:
                    sentences.append(unmask(raw, spans))
                buf = []
            i = j
            continue
        i += 1
    tail = "".join(buf).strip()
    if tail:
        sentences.append(unmask(tail, spans))
    return [s for s in (x.strip() for x in sentences) if s]


# ------------------------------------------------------------------ #
# 材料读取
# ------------------------------------------------------------------ #
def _docx_text(path: str) -> str:
    with zipfile.ZipFile(path) as zf:
        names = [n for n in zf.namelist() if n.endswith("document.xml")]
        if not names:
            raise ValueError("docx 里没有 word/document.xml")
        xml = zf.read(names[0]).decode("utf-8", "replace")
    xml = re.sub(r"<w:tab[^>]*/>", "\t", xml)
    xml = re.sub(r"<w:br[^>]*/>", "\n", xml)
    xml = re.sub(r"</w:p>", "\n\n", xml)
    xml = re.sub(r"<[^>]+>", "", xml)
    for a, b in (("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"'), ("&apos;", "'")):
        xml = xml.replace(a, b)
    return re.sub(r"\n{3,}", "\n\n", xml).strip()


def _pdf_blocks(path: str):
    """返回 (blocks, backend)。blocks=[{'page':n,'text':...}]。"""
    try:
        import fitz  # pymupdf
        blocks = []
        with fitz.open(path) as doc:
            for i, page in enumerate(doc, 1):
                blocks.append({"page": i, "text": page.get_text("text") or ""})
        return blocks, "pymupdf"
    except Exception:
        pass
    try:
        import pdfplumber
        blocks = []
        with pdfplumber.open(path) as pdf:
            for i, page in enumerate(pdf.pages, 1):
                blocks.append({"page": i, "text": page.extract_text() or ""})
        return blocks, "pdfplumber"
    except Exception:
        pass
    try:
        from pypdf import PdfReader
        reader = PdfReader(path)
        blocks = []
        for i, page in enumerate(reader.pages, 1):
            blocks.append({"page": i, "text": page.extract_text() or ""})
        return blocks, "pypdf"
    except Exception:
        return [], "none"


GARBLE_RE = re.compile("[\ufffd\ue000-\uf8ff\u0000-\u0008\u000b\u000c\u000e-\u001f]")


def detect_garbled(text: str):
    """检测乱码字体/缺 ToUnicode 造成的垃圾字符。

    只统计三类明确是"坏字符"的码点：替换符 U+FFFD、私用区、以及除 \\n\\t 外的控制字符。
    返回 (is_garbled, ratio, sample)。阈值 0.5% 是经验值：正常学术文本几乎为 0，
    而缺 ToUnicode 的 PDF 常在 5% 以上。这里只报警，**不尝试"修复"**。
    """
    if not text:
        return False, 0.0, ""
    hits = GARBLE_RE.findall(text)
    ratio = len(hits) / max(len(text), 1)
    sample = ""
    m = GARBLE_RE.search(text)
    if m:
        sample = text[max(0, m.start() - 30):m.start() + 30]
    return (ratio >= 0.005 or len(hits) >= 3), round(ratio, 5), sample


def _annotate_garbled(info: dict) -> dict:
    """给材料打乱码标记：只报警，不改内容。"""
    blocks = info.get("blocks") or []
    whole = "\n".join(b.get("text") or "" for b in blocks)
    bad, ratio, sample = detect_garbled(whole)
    if bad:
        info["warnings"] = list(info.get("warnings") or []) + [{
            "kind": "garbled_text",
            "detail": f"检测到乱码字符占比 {ratio:.2%}（替换符/私用区/控制字符）；"
                      "疑似缺 ToUnicode 或字体嵌入损坏。内容原样保留，未做「修复」，"
                      "这部分必须人工核对后再改。" + (f" 样例：{sample!r}" if sample else ""),
            "ratio": ratio,
        }]
    return info


def load_document(path: str):
    """读一份材料 → {'path','kind','bytes','sha256','encoding','blocks','backend','warnings'}"""
    info = {"path": path, "name": os.path.basename(path), "bytes": 0, "sha256": None,
            "encoding": None, "blocks": [], "backend": None, "warnings": []}
    try:
        info["bytes"] = os.path.getsize(path)
        info["sha256"] = sha256_file(path)
    except OSError as exc:
        info["warnings"].append({"kind": "material_unreadable", "detail": str(exc)})
        return info

    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        blocks, backend = _pdf_blocks(path)
        info["backend"] = backend
        if not blocks:
            info["warnings"].append({
                "kind": "pdf_unparsed",
                "detail": "没有 PDF 后端能读出文本（可能加密、损坏或缺文字层）；未编造内容",
            })
            return info
        total = sum(len(b["text"].strip()) for b in blocks)
        if total < 40:
            info["warnings"].append({
                "kind": "no_text_layer",
                "detail": f"PDF 共 {len(blocks)} 页，可提取字符仅 {total}，疑似扫描件",
            })
        info["blocks"] = blocks
        return _annotate_garbled(info)

    if ext == ".docx":
        try:
            text = _docx_text(path)
        except Exception as exc:
            info["warnings"].append({"kind": "docx_unparsed", "detail": str(exc)})
            return info
        info["backend"] = "docx-zip"
        info["blocks"] = [{"page": None, "text": text}]
        return _annotate_garbled(info)

    text, enc = read_text_any(path)
    info["encoding"] = enc
    info["backend"] = "text"
    if enc in ("latin-1",) and CJK_RE.search(text[:2000]) is None and len(text) > 0:
        # 拉丁回退通常意味着前面全失败
        pass
    info["blocks"] = [{"page": None, "text": text}]
    return _annotate_garbled(info)


def reflow_lines(text: str) -> str:
    """把 PDF 那种「一句一行」的文本按段落重组。

    判据只有一条：上一行没有句末标点、下一行不是列表项/图表题注/标题，就合并。
    这不是版面分析，只是让段落不至于碎成行。无法判断时宁可多分段——
    错的段落边界比碎段落更难发现。
    """
    def ends_open(s: str) -> bool:
        if not s:
            return False
        return s[-1] not in ".!?:。！？：；…"

    def is_block_start(s: str) -> bool:
        return bool(re.match(r"^#{1,6}\s", s) or
                    re.match(r"^\\(?:section|subsection|chapter|paragraph)\*?\{", s) or
                    re.match(r"^(?:[-*+•]|\d+[.)])\s", s) or
                    re.match(r"^(?:Fig(?:ure)?s?\.?|Tab(?:le)?s?\.?|图|表)\s*\d", s, re.I))

    out, buf = [], []
    for ln in (text or "").splitlines():
        s = ln.strip()
        if not s:
            if buf:
                out.append(" ".join(buf))
                buf = []
            out.append("")
            continue
        if is_block_start(s) and buf:
            out.append(" ".join(buf))
            buf = [s]
            continue
        if buf and ends_open(buf[-1]):
            buf.append(s)
        else:
            if buf:
                out.append(" ".join(buf))
            buf = [s]
    if buf:
        out.append(" ".join(buf))
    return "\n".join(out)


def discover_materials(input_dir: str, case: dict):
    """找到要润色的材料。case.json 显式声明优先，否则扫目录。"""
    explicit = []
    for key in ("material", "materials", "files", "source_path", "source_file", "source",
                "document", "document_path", "input_file", "manuscript", "paper", "text_path"):
        val = (case or {}).get(key)
        if isinstance(val, str) and val.strip():
            explicit.append(val.strip())
        elif isinstance(val, list):
            explicit.extend(str(v).strip() for v in val if str(v).strip())

    found = []
    for rel in explicit:
        cand = rel if os.path.isabs(rel) else os.path.join(input_dir, rel)
        if os.path.isfile(cand):
            found.append(cand)

    if not found:
        for root, dirs, files in os.walk(input_dir):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d != "__pycache__"]
            for fn in sorted(files):
                if fn.lower() in SKIP_NAMES or fn.startswith("."):
                    continue
                ext = os.path.splitext(fn)[1].lower()
                if ext in DOC_EXT:
                    found.append(os.path.join(root, fn))
    # 去重保序
    seen, ordered = set(), []
    for p in found:
        rp = os.path.abspath(p)
        if rp in seen:
            continue
        seen.add(rp)
        ordered.append(rp)
    # 纯 json 除非是唯一材料，否则视为元数据
    if len(ordered) > 1:
        ordered = [p for p in ordered if os.path.splitext(p)[1].lower() != ".json"] or ordered
    return ordered


# ------------------------------------------------------------------ #
# 段落 / 单元
# ------------------------------------------------------------------ #
HEADING_MD = re.compile(r"^(#{1,6})\s+(.*)$")
HEADING_TEX = re.compile(r"^\\(chapter|section|subsection|subsubsection|paragraph)\*?\{([^}]*)\}")
HEADING_NUM = re.compile(r"^(\d+(?:\.\d+)*)[.)]?\s+([A-Z][^.!?]{0,120})$")
CAPTION_RE = re.compile(
    r"^(?:Fig(?:ure)?s?\.?|Tab(?:le)?s?\.?|Scheme|Chart|图|表|Scheme)\s*\d", re.IGNORECASE
)


LATEX_ENV = re.compile(
    r"\\begin\{(equation\*?|align\*?|eqnarray\*?|gather\*?|multline\*?|displaymath|"
    r"figure\*?|table\*?|tabular\*?|longtable|verbatim|lstlisting)\}.*?\\end\{\1\}",
    re.S)
LATEX_SECTION = re.compile(
    r"^\s*\\(chapter|section|subsection|subsubsection|paragraph)\*?\{([^}]*)\}")


def looks_like_latex(text: str) -> bool:
    t = text or ""
    return ("\\begin{document}" in t or "\\documentclass" in t
            or len(re.findall(r"\\(?:section|subsection|chapter)\*?\{", t)) >= 2)


def latex_blocks(text: str):
    """LaTeX 源码 → 段落块列表。

    LaTeX 通常没有空行分段，靠 \\section / \\begin{env} 划界。如果按空行切，
    整篇会塌成一个块。这里先砍掉 preamble 与 \\end{document} 之后的内容，
    再把每个环境整块摘出，剩下的按行累积成段（遇到段落命令就断开）。
    """
    t = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    m = re.search(r"\\begin\{document\}", t)
    if m:
        t = t[m.end():]
    m = re.search(r"\\end\{document\}", t)
    if m:
        t = t[:m.start()]

    blocks, buf = [], []

    def flush():
        if buf:
            s = "\n".join(x for x in buf).strip()
            if s:
                blocks.append(s)
            buf.clear()

    pos = 0
    for env in LATEX_ENV.finditer(t):
        chunk = t[pos:env.start()]
        _accumulate(chunk, buf, blocks, flush)
        blocks.append(env.group(0).strip())
        pos = env.end()
    _accumulate(t[pos:], buf, blocks, flush)
    return [b for b in blocks if b.strip()]


def _accumulate(chunk: str, buf, blocks, flush):
    for raw in (chunk or "").split("\n"):
        line = raw.rstrip()
        if not line.strip():
            flush()
            continue
        if LATEX_SECTION.match(line):
            flush()
            blocks.append(line.strip())
            continue
        buf.append(line)
    flush()


def split_paragraphs(text: str):
    """按空行切段；单换行的块再按行粘连（PDF 场景）；LaTeX 走结构化切分。"""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    if looks_like_latex(text):
        return latex_blocks(text)
    chunks = re.split(r"\n\s*\n+", text)
    out = []
    for c in chunks:
        if not c.strip():
            continue
        if "\n" in c.strip() and not re.search(r"^#{1,6}\s", c.strip(), re.M):
            c = reflow_lines(c)
        for sub in re.split(r"\n\s*\n+", c):
            if sub.strip():
                out.append(sub.strip())
    return out


def classify_paragraph(p: str):
    """heading / caption / formula / body"""
    if HEADING_MD.match(p) or HEADING_TEX.match(p):
        return "heading"
    if HEADING_NUM.match(p) and len(p) < 140:
        return "heading"
    if CAPTION_RE.match(p):
        return "caption"
    stripped = re.sub(r"\$[^$]*\$|\\\([^)]*\\\)", "", p).strip()
    if not stripped:
        return "formula"
    return "body"


def is_reference_section(name: str) -> bool:
    n = (name or "").strip().lower()
    return any(k in n for k in SECTION_KINDS)


def build_units(docs, case: dict | None = None):
    """把材料变成句子单元。返回 (units, materials, doc_state)。"""
    L = lex()
    units = []
    materials = []
    warnings = []
    current_section = ""
    in_refs = False
    page = None

    for doc in docs:
        materials.append({
            "path": doc.get("path"), "name": doc.get("name"),
            "bytes": doc.get("bytes"), "sha256": doc.get("sha256"),
            "encoding": doc.get("encoding"), "backend": doc.get("backend"),
            "warnings": doc.get("warnings") or [],
        })
        warnings.extend(doc.get("warnings") or [])
        if not doc.get("blocks"):
            continue
        for block in doc["blocks"]:
            page = block.get("page")
            text = block.get("text") or ""
            if not text.strip():
                continue
            for p_idx, para in enumerate(split_paragraphs(text), 1):
                kind = classify_paragraph(para)
                head_text = para
                if kind == "heading":
                    m = HEADING_MD.match(para) or HEADING_TEX.match(para)
                    if m:
                        head_text = m.group(m.lastindex)
                    else:
                        m2 = HEADING_NUM.match(para)
                        head_text = (m2.group(2) if m2 else para)
                    current_section = head_text.strip()
                    in_refs = is_reference_section(current_section)
                elif is_reference_section(para) and len(para) < 40:
                    current_section = para.strip()
                    in_refs = True

                sents = split_sentences(para) if kind != "formula" else [para.strip()]
                for s_idx, sent in enumerate(sents, 1):
                    if not sent.strip():
                        continue
                    masked, spans = mask_protected(sent)
                    lvl, hedge_hits, hedge_excl = L.hedge_levels(sent)
                    neg_hits = L.negation_hits(sent)
                    links = L.link_profile(sent)
                    dirs = L.direction_counts(sent)
                    regflags = L.register_flags(sent)
                    uid = f"U{len(units) + 1:04d}"
                    loc = (f"p.{page} " if page else "") + \
                          (f"§{current_section} " if current_section else "") + \
                          f"¶{p_idx} s.{s_idx}"
                    units.append({
                        "pid": uid,
                        "text": sent,
                        "kind": kind,
                        "section": current_section,
                        "page": page,
                        "para_index": p_idx,
                        "sent_index": s_idx,
                        "locator": loc.strip(),
                        "source_name": doc.get("name"),
                        "required": kind in ("body", "caption", "heading") and not in_refs,
                        "translate": not in_refs,
                        "chars": len(sent),
                        "protected": [sp["text"] for sp in spans],
                        "protected_detail": [
                            {"text": sp["text"], "kind": sp["kind"], "label": sp["label"]}
                            for sp in spans
                        ],
                        "hedge_level": lvl,
                        "hedges": [{"level": l, "term": t} for l, t in hedge_hits],
                        "hedge_excluded": hedge_excl,
                        "absolutizers": L.absolutizers_hit(sent),
                        "negators": neg_hits,
                        "links": links,
                        "direction": dirs,
                        "register_flags": regflags,
                        "language": "zh" if CJK_RE.search(sent) else "en",
                        "sha256": sha256_text(sent),
                    })
    return units, materials, warnings


def detect_language(units):
    zh = sum(1 for u in units if u["language"] == "zh")
    en = sum(1 for u in units if u["language"] == "en")
    if zh and en:
        return "bilingual" if min(zh, en) / max(zh, en) > 0.2 else ("zh" if zh > en else "en")
    return "zh" if zh else ("en" if en else "unknown")


# ------------------------------------------------------------------ #
# 数量 / 引用抽取与归一
# ------------------------------------------------------------------ #
UNIT_SYNONYMS = {
    "percent": "%", "percent": "%", "％": "%",
    "µm": "μm", "um": "μm",
    "hrs": "h", "hr": "h", "hour": "h", "hours": "h",
    "mins": "min", "minute": "min", "minutes": "min",
    "sec": "s", "secs": "s", "second": "s", "seconds": "s",
    "da": "Da",
}

# 抽取顺序必须固定：带单位的量 > 统计量 > ± 值 > 范围 > 百分比 > 裸数字 > 符号。
# 顺序按「模式 id」排，而不是按 kind —— number 与 quantity 的 kind 都是 quantity，
# 按 kind 排序会让裸数字先吃掉 "12.5 mM" 里的小数，单位就丢了。
_QTY_ORDER = ["quantity", "p_value", "stat_test", "pm_value", "range",
              "percent", "number", "symbol"]
_QTY_RANK = {pid: i for i, pid in enumerate(_QTY_ORDER)}


def norm_number(tok: str) -> str:
    """数值归一。刻意保守：只做格式层面的统一，不做任何换算。

    单位大小写不折叠 —— mM（毫摩尔）与 mm（毫米）是不同的量，
    折叠会制造一个看不见的量纲错误。已知同义写法按 UNIT_SYNONYMS 映射。
    """
    t = (tok or "").strip()
    t = (t.replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-")
          .replace("\u00a0", " ").replace("\uff0c", ","))
    t = re.sub(r"\s+", "", t)
    m = re.match(r"^([-+]?)(\d[\d.,]*)(.*)$", t)
    if m:
        sign, num, rest = m.group(1), m.group(2), m.group(3)
        if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", num):
            num = num.replace(",", "")
        elif re.fullmatch(r"\d+,\d{1,2}", num):
            num = num.replace(",", ".")
        t = sign + num + rest
    t = re.sub(r"[xX]\s*10\s*\^?", "x10^", t)
    low = t.lower()
    for key, val in UNIT_SYNONYMS.items():
        if low.endswith(key) and len(t) > len(key):
            t = t[: len(t) - len(key)] + val
            break
    return t


def _blocked_spans(text: str):
    """引用与交叉引用的字符区间：它们内部数字由专门检查负责，不重复计入裸数字。"""
    spans = []
    for pid, label, kind, rx in protected_patterns():
        if kind in ("citation", "xref"):
            for m in rx.finditer(text or ""):
                spans.append((m.start(), m.end()))
    return spans


def extract_quantities(text: str):
    """返回 [{'raw','norm','kind','pattern'}]。"""
    if not text:
        return []
    out = []
    taken = [False] * len(text)
    blocked = _blocked_spans(text)

    def in_blocked(s, e):
        return any(not (e <= bs or s >= be) for bs, be in blocked)

    groups = [p for p in protected_patterns() if p[0] in _QTY_RANK]
    groups.sort(key=lambda p: _QTY_RANK[p[0]])
    for pid, label, kind, rx in groups:
        for m in rx.finditer(text):
            s, e = m.start(), m.end()
            if s == e or any(taken[s:e]):
                continue
            if pid in ("number", "p_value", "stat_test") and in_blocked(s, e):
                continue
            raw = m.group(0)
            if kind == "symbol":
                out.append({"raw": raw, "norm": raw, "kind": "symbol", "pattern": pid})
                continue
            for i in range(s, e):
                taken[i] = True
            out.append({"raw": raw, "norm": norm_number(raw), "kind": kind, "pattern": pid})
    out.sort(key=lambda x: (x["kind"], x["norm"]))
    return out


def norm_citation(tok: str) -> str:
    t = (tok or "").strip()
    t = t.replace("\u2013", "-").replace("\u2014", "-").replace("\u2019", "'")
    t = re.sub(r"\s+", "", t)
    t = t.lower()
    t = re.sub(r"[.]$", ".", t)
    return t


def extract_citations(text: str):
    if not text:
        return []
    out = []
    for pid, label, kind, rx in protected_patterns():
        if kind != "citation":
            continue
        for m in rx.finditer(text):
            out.append({"raw": m.group(0), "norm": norm_citation(m.group(0)), "pattern": pid})
    return out


def extract_xrefs(text: str):
    """返回 [{'label','num','raw'}]。label 可翻译，num 不可变。"""
    if not text:
        return []
    out = []
    for pid, label, kind, rx in protected_patterns():
        if kind != "xref":
            continue
        for m in rx.finditer(text):
            raw = m.group(0)
            nums = re.findall(r"\d{1,3}(?:\.\d{1,3})*(?:\s*[–\-]\s*\d{1,3}(?:\.\d{1,3})*)?", raw)
            fam = "zh" if CJK_RE.search(raw) else "en"
            out.append({"raw": raw, "num": norm_number(nums[-1]) if nums else "",
                        "family": fam})
    return out


def extract_formulas(text: str):
    if not text:
        return []
    out = []
    for pid, label, kind, rx in protected_patterns():
        if kind != "formula":
            continue
        for m in rx.finditer(text):
            out.append({"raw": m.group(0), "pattern": pid,
                        "norm": re.sub(r"\s+", "", m.group(0))})
    return out


# ------------------------------------------------------------------ #
# 相似度 / 差异
# ------------------------------------------------------------------ #
def similarity(a: str, b: str) -> float:
    a, b = (a or "").strip(), (b or "").strip()
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    return round(difflib.SequenceMatcher(None, a, b).ratio(), 4)


def diff_pairs(a: str, b: str, limit: int = 200):
    """词级差异，给修改说明的人读版用。"""
    aw = re.findall(r"\S+", a or "")
    bw = re.findall(r"\S+", b or "")
    sm = difflib.SequenceMatcher(None, aw, bw)
    out = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        out.append({"op": tag, "from": " ".join(aw[i1:i2]), "to": " ".join(bw[j1:j2])})
        if len(out) >= limit:
            break
    return out


def count_cjk(text: str) -> int:
    return len(CJK_RE.findall(text or ""))


def word_count(text: str) -> int:
    if not text:
        return 0
    if CJK_RE.search(text):
        return count_cjk(text) + len(re.findall(r"[A-Za-z0-9]+", text))
    return len(re.findall(r"[A-Za-z0-9][A-Za-z0-9'\-]*", text))


def count_form(form: str, text: str) -> int:
    """数某个写法在文本里出现几次。

    关键：词间分隔符是**必需的**。'data set' 与 'dataset' 是不同的写法，
    如果这里用可选的 [\\s\\-]?，'data set' 就会匹配到 'dataset'，
    变体检查会永远报假阳性。连字符变体由 resources/terminology_seed.json 的
    spelling_variants 单独负责，不在这里混算。
    """
    form = (form or "").strip()
    if not form or not text:
        return 0
    if CJK_RE.search(form):
        return text.count(form)
    parts = form.split()
    pat = r"\s+".join(re.escape(p) for p in parts)
    rx = re.compile(r"(?<![A-Za-z])" + pat + r"(?![A-Za-z])", re.IGNORECASE | re.UNICODE)
    return len(rx.findall(text))


def locators_of(form: str, units, limit: int = 8):
    form = (form or "").strip()
    if not form:
        return []
    out = []
    for u in units or []:
        if count_form(form, u["text"]):
            out.append(u["locator"])
        if len(out) >= limit:
            break
    return out


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


# ------------------------------------------------------------------ #
# 缩写
# ------------------------------------------------------------------ #
ABBR_IN_PARENS = re.compile(r"([A-Za-z][A-Za-z\-]*(?:\s+[A-Za-z][A-Za-z\-]*){0,5})\s*\(([A-Z][A-Za-z0-9\-]{1,9})\)")
ABBR_BARE = re.compile(r"(?<![A-Za-z])([A-Z]{2,8})(?![A-Za-z])")


def find_abbrev_defs(text: str):
    """返回 {ABBR: full_form}，以及裸缩写的出现位置。"""
    defs = {}
    for m in ABBR_IN_PARENS.finditer(text or ""):
        full, abbr = m.group(1).strip(), m.group(2)
        defs.setdefault(abbr, full)
    return defs


def find_bare_abbrs(text: str):
    out = []
    for m in ABBR_BARE.finditer(text or ""):
        tok = m.group(1)
        if tok in {"A", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"}:
            continue
        out.append(tok)
    return out


# ------------------------------------------------------------------ #
# 输出小工具
# ------------------------------------------------------------------ #
def eprint(*args):
    print(*args, file=sys.stderr)


def rel(path: str) -> str:
    try:
        return os.path.relpath(path)
    except Exception:
        return path
