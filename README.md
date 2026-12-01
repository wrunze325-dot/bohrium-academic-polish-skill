# academic-language-polish（学术语言润色）

> 逐句最小编辑 + 保护 token + 限定强度守恒的**可复核**润色 Skill。版本 `1.0.0`，Python ≥3.9，纯标准库，离线运行。

---

## 1. 这是什么

这是一套 **文件协议 + 机械核验器**，用来把已有的科研稿件逐句改成可以交付的改稿：`extract.py` 把材料还原成带稳定 `pid` 的句子单元，`glossary.py` 给出术语候选与写法冲突，**你（Agent）手写 `glossary.json` 与 `polished.json` 两个文件**，`verify.py` 逐句比对原文与改文（数值、单位、引用编号、图表指向、公式、限定强度、否定、相关/因果、术语写法、改写幅度），`assemble.py` 按 `case.json` 的 `output_contract` 组装出 `result.json` 与一整套交付件。所有判断都由脚本机械完成，所以每一处改动都能被第三方复核。

### 它不做什么

**它不发现语法错误**——语法、搭配、语域该不该改，由调用它的 Agent 读 `units.md` 自己判断；Skill 只保证「改了的没改坏、没改的留了痕」。它也不生成内容、不翻译整篇、不重算实验数据、不联网核验 DOI/作者/年份、不判断结论是否为真、不评价文采（那需要人或评审）。它不复核「译法是否最优」，也不保证「更像同行写的」——机械核验能证明保真与覆盖，不能证明风格。

---

## 2. 目录结构

```text
submission/
├── SKILL.md                       ← 唯一需要先读的入口文档
├── README.md                      ← 本文件（怎么在 5 分钟内跑起来）
├── scripts/                       ← 7 个 Python 脚本（纯标准库）
├── resources/                     ← 7 个 JSON 词表 / 规则表
├── docs/                          ← 5 篇说明文档
├── examples/                      ← 7 个示意示例 + 1 个说明
└── tests/
    └── selftest_report.json       ← 最近一次自测的可复核快照
```

### `SKILL.md`

Skill 的正文：触发词与适用/不适用范围、五条命令的强制顺序、`glossary.json` / `polished.json` 的确切格式、8 类修改类型表、逐句编辑检查清单、限定强度 L1–L5 与四条硬规则、`verify.py` 的判据族、修复顺序、分批协议（900 秒预算怎么花）、异常处理表、产物清单、依赖与维护、限制。**拿到目录先读它。**

### `scripts/`（7 个）

| 文件 | 一句话用途 |
|---|---|
| `polishlib.py` | 公共内核：读材料（md/txt/tex/csv/json/docx/pdf）、屏蔽保护 token 后切句、抽证据特征、版本化写盘。不做任何「句子好不好」的判断。 |
| `extract.py` | 入口 1：材料 → `units.json` + `units.md`（逐句工作单：pid、定位、受保护 token、限定等级、否定、关系词）。 |
| `glossary.py` | 入口 2：术语候选打分 + 种子表预填 + UK/US·连字符·缩写首现的写法一致性体检 → `glossary_todo.md`。 |
| `verify.py` | 入口 3（主通道）：逐句机械核验原文 vs 改文 → `verify.json` + `verify_report.md`，给出 blocking/error/warning/human_review 分级定位。 |
| `assemble.py` | 入口 4：按 `output_contract` 组装 `result.json`、`polished.md/txt`、`edits.jsonl`、`changes.md`、`terminology.csv`、`evidence.json` 等 12 个交付件。 |
| `compare.py` | 用**同一个核验器**给两份改稿打分并并排打印失败项与指标（对照用，不替任何一方辩护）。 |
| `redteam.py` | 红队对抗：15 个「读起来通顺但改坏了」的攻击 + 5 个合法编辑对照，量检出率与误报率 |
| `ablation.py` | 消融实验：逐项关掉一个检查，看 17 类注入缺陷里哪些会漏检 |
| `selftest.py` | 离线自测：33 项（17 项缺陷注入 + 16 项正向），写 `tests/selftest_report.json`。 |

### `resources/`（8 个 JSON）

| 文件 | 一句话用途 |
|---|---|
| `protected_patterns.json` | 必须原样照抄的 token 正则（公式/引用 → 带单位的量 → ± 与范围 → 百分比 → 裸数字 → 符号）。**数组顺序即匹配优先级。** |
| `hedge_ladder.json` | 限定强度的 L1–L5 序数表（strong assertion / reporting verb / association / modal / explicit uncertainty），是全部限定判断的唯一真源。 |
| `negation_lexicon.json` | 否定词、否定量词、失败动词、排除结构、中文否定语素 + 假朋友排除表。 |
| `claim_links.json` | 相关 / 因果 / 条件 / 比较方向词，用来抓「correlated with 被写成 causes」和方向反转。 |
| `change_types.json` | 8 类修改类型（grammar / usage / register / terminology / clarity / cohesion / format / no-change）的封闭词表。 |
| `register_profiles.json` | 5 种文体（journal / conference / thesis / grant / abstract …）的语域契约，用来区分「语域漂移」与「语域匹配」。 |
| `terminology_seed.json` | 跨学科种子术语表 + 拼写变体表，用于预填工作词表。**每行都是 `source=seed`，必须人工确认或覆盖。** |

### `docs/`（5 篇）

| 文件 | 一句话用途 |
|---|---|
| `USAGE.md` | 使用手册：命令、输入输出格式、迭代循环、分批与时间不够时怎么取舍。 |
| `QA.md` | 完整判据表：每个 finding code 的判据、级别与已知误报，改到不确定时查这里。 |
| `METHOD.md` | 方法与设计取舍：为什么这么判、哪些是机械判据、哪些刻意交给人工。 |
| `LIMITS.md` | 已知边界逐条展开：什么会坏、怎么发现、怎么办。 |
| `SELFTEST.md` | 自测怎么读：33 项分别测什么、失败时从哪一行定位。 |

### `examples/`

7 个示意示例（`case.example.json`、`sample_source.md`、`glossary.example.json`、`polished.example.json`、`baseline_naive.example.json`、`result.example.json`、`changes.example.md`）+ `README.md`。**全部是 illustrative 示例，不是任何正式案例的结果**，详见 [`examples/README.md`](examples/README.md)。

### `tests/selftest_report.json`

`selftest.py` 每次运行覆盖写的快照：`skill_version`、`generated_at`、`seconds`、`counts`（33/33，17 项 defect + 16 项 positive）、逐项 `results`、`method`、`limits`。它是「这台机器上这份代码最后一次通过自测」的凭证。

---

## 3. 依赖与环境

- **Python ≥3.9**，**只用标准库**（`json`/`re`/`zipfile`/`difflib`/`hashlib`/`argparse`/`csv`…）。没有 `requirements.txt` 要装。
- **不联网、不调用任何模型 API**；全部处理在本机完成，材料不出本地。
- **PDF 是可选能力**，后端按优先级自动降级：`pymupdf`（`import fitz`）→ `pdfplumber` → `pypdf`。**三个都没装也能跑 `.md` / `.txt` / `.tex` / `.docx`**，只是 `.pdf` 材料会报 `pdf_unparsed`。
- 需要读 PDF 时按需装任意一个即可（装一个就够，不要重复装）：

```bash
python3 -m pip install pymupdf        # 首选，最快
# 或
python3 -m pip install pdfplumber
# 或
python3 -m pip install pypdf
```

Windows 上把 `python3` 换成 `python`（或 `py -3`）：

```powershell
py -3 -m pip install pymupdf
```

验证后端是否生效：

```bash
python3 -c "import fitz; print('pymupdf ok')"
python3 -c "import pdfplumber; print('pdfplumber ok')"
python3 -c "from pypdf import PdfReader; print('pypdf ok')"
```

环境无关性：脚本显式把 stdout/stderr 设为 UTF-8，输出 JSON 用 `ensure_ascii=False`、换行统一 `\n`，因此含中文的路径与正文在 Windows / macOS / Linux 下都能读写。全部相对路径以 `scripts/` 所在目录为基准，**从哪个目录调用都可以**，但下面的示例都假设你在 skill 根目录执行。

---

## 4. 五分钟跑通

在 **skill 根目录**（能看到 `SKILL.md`）依次执行。示例材料是 `examples/sample_source.md`（虚构示例，25 句）：

```bash
cd /path/to/submission
mkdir -p /tmp/demo

# ① 材料 → 句子单元（产出 units.json / units.md）
python3 scripts/extract.py --input examples --text examples/sample_source.md --out /tmp/demo

# ② 术语候选 + 写法一致性体检（产出 glossary_todo.md 等三份）
python3 scripts/glossary.py --work /tmp/demo

# ③ 【你手写两个文件】glossary.json 与 polished.json
#    演示时直接复用示例产物，真实案例必须自己写：
cp examples/glossary.example.json /tmp/demo/glossary.json
cp examples/polished.example.json /tmp/demo/polished.json

# ④ 逐句机械核验（不过就改 polished.json，改完重跑 ④）
python3 scripts/verify.py --work /tmp/demo

# ⑤ 按 output_contract 组装交付件
python3 scripts/assemble.py --work /tmp/demo --out /tmp/demo/out --case examples/case.example.json
```

**真实会打印什么**（本机实测；脚本输出是单行 JSON，这里为可读性折行）：

```text
① {"ok": true, ..., "units": 25, "required": 25, "protected_tokens": 21, ...}
② {"ok": true, "candidates": 17, "spelling_conflicts": 1, ...}
④ {"ok": true, "status": "success", "counts": {"blocking": 0, "error": 0, "warning": 0, ...},
    "metrics": {"coverage_rate": 1.0, ..., "overall": 1.0}, "top_errors": []}
⑤ {"ok": true, "case_id": "example-001", "status": "success", "case_status": "complete",
    "edits": 25, "changed": 13, "terminology": 6, "unmapped_fields": [], ...}
```

判读只有三件事：`ok` 为 `true`、`units` 等于你以为的句数、`status` 为 `success`。`/tmp/demo/out/` 下会出现 `result.json`、`polished.md`、`polished.txt`、`edits.jsonl`、`changes.md`、`terminology.csv`、`evidence.json`、`verification.json`、`verify_report.md`、`result.md`、`glossary.json`、`artifacts_manifest.json`。

退出码（写进自动化时用）：`extract.py` 0 成功 / 4 没有可用材料 / 5 材料抽不出句子；`verify.py` 0 无 blocking 无 error / 1 有 error / 3 有 blocking（不允许交付 success）/ 2 输入损坏；`assemble.py` 0 success 或 partial。

**没有 PDF 后端时会怎样**：`.md` / `.txt` / `.tex` / `.docx` 完全不受影响（示例全部是 Markdown，任何机器都能跑通）。只有 `.pdf` 材料走进 `_pdf_blocks()` 的三级降级，三级都失败时 `extract.py` 在 `extract_report.json` 里记一条 `{"kind": "pdf_unparsed", "detail": "没有 PDF 后端能读出文本…；未编造内容"}`：**不会猜正文、不会输出空改稿冒充成功**。扫描件（能开但没文字层）另记 `no_text_layer`。

---

## 5. 自测

```bash
cd /path/to/submission
python3 scripts/selftest.py
```

它用 `examples/sample_source.md` 离线跑完整链路，不联网、不读 PDF、约 1–2 秒。输出：

```text
{"ok": true, "passed": 33, "total": 33,
 "defect_passed": 17, "defect_tests": 17,
 "positive_passed": 16, "positive_tests": 16,
 "seconds": 1.236, "report": ".../tests/selftest_report.json", "failed": []}
```

**33 项 = 17 项缺陷注入 + 16 项正向**，两半缺一不可：

- **17 项缺陷注入**：把真实润色事故逐个注入到正确的改稿里（删引用、改数字、把 `correlated` 写成 `causes`、删 `may`、把 `No significant difference` 的 `No` 去掉、整句重写…），核验器**必须报出**对应 finding。一个永远说 `ok` 的核验器能过正向，却过不了这一半。
- **16 项正向**：正确的最小编辑应当顺利通过（`status=success`、`blocking=0`、`error=0`），装配出字段齐全、`case_id` 一致的 `result.json`。

运行后覆盖写 `tests/selftest_report.json`（`schema`、`skill_version`、`generated_at`、`seconds`、`counts`、逐项 `results`、`method`、`limits`），失败项在 `failed` 里给出 id 与期望/实测。退出码 0 全通过 / 1 有失败。**改了词表或阈值必须重跑它并保持 33/33。**

---

## 6. 关键设计一句话版

1. **逐句最小编辑**：改后句子与原文的相似度是被测指标，`<0.60` 判 `major_rewrite`（warning）、`<0.30` 判 `rewrite_not_edit`（error），从机制上堵住「整句重写冒充润色」。
2. **保护 token 先屏蔽再切句**：数字、单位、引用编号、图表指向、公式在切句阶段就被保护，改文里逐字比对，`mM` 与 `mm` 不会因为大小写折叠而混过去。
3. **限定强度守恒 L1–L5**：`may` 不许升级成 `will`、`suggest` 不许升级成 `demonstrate`、`remains unclear` 不许消失，相关不许写成因果；强度真要变，必须在 `reason` 里登记，否则按 error 处理。
4. **术语表驱动全篇一致，每条改动留 `type` + `reason`**：锁定术语在每一处出现位置检查，8 类修改类型是封闭词表，`changes.md` 让第三方能逐条复核「这处该不该改」。

---

## 7. 资源规模

统计口径：`scripts/`、`resources/`、`docs/`、`examples/`、`tests/` 与 `SKILL.md`、`README.md` 下的全部 UTF-8 文本文件（不含 `__pycache__`），字节数按文件实际大小。下列数字是交稿前的一次实测；`docs/` 与 `tests/` 若被重新生成会有几个字节的出入，重跑本节末尾的命令即得当前值。

| 目录 / 文件 | 文件数 | 字节 | 说明 |
|---|---:|---:|---|
| `scripts/` | 7 | 165,242（≈161.4 KB） | 7 个 Python 脚本，最大是 `polishlib.py` 44,200 B |
| `docs/` | 5 | 160,763（≈157.0 KB） | USAGE / QA / METHOD / LIMITS / SELFTEST |
| `examples/` | 8 | 69,679（≈68.0 KB） | 7 个示例 + README.md |
| `resources/` | 7 | 51,218（≈50.0 KB） | 7 个 JSON 词表，最大 `terminology_seed.json` |
| `SKILL.md` | 1 | 25,845（≈25.2 KB） | Skill 正文 |
| `README.md` | 1 | 16,776（≈16.4 KB） | 本文件 |
| `tests/` | 1 | 10,156（≈9.9 KB） | `selftest_report.json` |
| **合计** | **30** | **499,679（≈488.0 KB / 0.49 MB）** | 全部 UTF-8 文本，无二进制 |

| 约束 | 实测 | 上限 | 余量 |
|---|---:|---:|---|
| 文本文件数 | 30 | 50 | 20 个 |
| 总字节 | 499,679 B | 2,097,152 B（2 MB） | 约 1.5 MB |
| 最大单文件 | 44,200 B（`scripts/polishlib.py`） | 512,000 B（500 KB） | 约 457 KB |

三项均有余量。无二进制文件、无符号链接、无子模块；`examples/` 与 `tests/` 里的 JSON 是可读的明文，改词表不需要重新编译任何东西。

统计命令（可复现）：

```bash
cd /path/to/submission
python3 - <<'PY'
import os
roots = ["scripts", "resources", "docs", "examples", "tests"]
files = ["SKILL.md", "README.md"]
paths = []
for f in files:
    if os.path.isfile(f):
        paths.append(f)
for root in roots:
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d != "__pycache__"]
        paths += [os.path.join(dp, f) for f in fn]
sizes = [(os.path.getsize(p), p) for p in paths]
print("文本文件数:", len(paths))
print("总字节:", sum(s for s, _ in sizes))
print("最大单文件:", max(sizes))
PY
```

---

## 8. 版本与维护

- **版本 `1.0.0`**。单一真源是 `scripts/polishlib.py` 的 `VERSION` 常量；`resources/*.json` 各自带 `version: "1.0.0"`；`result.json` 的 `version`、`selftest_report.json` 的 `skill_version` 都取自它，改版本只改这一处再重跑自测。改版本号不影响判据，改词表与阈值才影响。
- **改什么要重跑自测**：改 `resources/*.json`（增删限定词、调整 `protected_patterns.json` 的**数组顺序**、加术语）、改 `scripts/verify.py` 的阈值（`SIM_REWRITE=0.60`、`SIM_HARD_REWRITE=0.30`、`LEN_MIN/LEN_MAX=0.45/1.90`）之后，必须 `python3 scripts/selftest.py` 并保持 **33/33**；顺序与阈值就是行为，改完不跑等于没验证。
- **变更记录位置**：本包不带独立 CHANGELOG。最近一次「改完并通过」的凭证是 `tests/selftest_report.json` 里的 `generated_at` + `skill_version` + `counts`（每次运行自测覆盖写）；词表与脚本各自的版本在 `resources/*.json` 的 `version` 与 `scripts/polishlib.py` 的 `VERSION`；行为约定写在 `SKILL.md` 第 12 节「依赖、版本与维护」。
- **维护顺序建议**：先改 `resources/*.json` → 重跑 `selftest.py` → 若失败，看 `failed[]` 的 id 回到 `verify.py` 对应检查族 → 通过后更新 `VERSION` → 重跑自测（`skill_version` 应同步变化）。不要反过来先改核验逻辑再补词表。

---

## 9. 已知边界

**本 Skill 不发现语法错误，由调用它的 Agent 发现；Skill 保证改动安全、可复核。** 把它当自动校对器会误用——它不会告诉你「这里少了个冠词」，但只要你改了，它会告诉你「数字、引用、否定、限定强度有没有被改坏」。

其余边界（版面极端时阅读顺序退化、扫描件与乱码字体、限定强度只是词表序数而非句法辖域、`human_review` 项必须人读、不联网核验 DOI、种子术语表是跨学科通用表需人工补、不做图像理解）逐条写在 [`docs/LIMITS.md`](docs/LIMITS.md)，附「什么会坏、怎么发现、怎么办」。
