# SELFTEST.md — 离线自测说明

`scripts/selftest.py` 是这个 Skill 唯一自带的可执行证明。它**离线**运行（不联网、不读 PDF、不调用模型），
用合成示例 `examples/sample_source.md` 把四步主流程（`extract → glossary → verify → assemble`）和核心词表跑一遍，
再向"正确改稿"里注入 17 类真实的润色事故，要求核验器必须报出来。约 1–2 秒跑完。

本文按当前 checkout 记录；路径均相对 Skill 根。数字来自 `tests/selftest_report.json` 与本机实际运行，
**不是平台成绩**。逐 code 的判据见 `docs/QA.md`，限制见 `docs/LIMITS.md`。

---

## 1. 自测跑什么

```bash
python scripts/selftest.py                      # 默认写 tests/selftest_report.json
python scripts/selftest.py --out /tmp/st.json   # 写到别处，不覆盖仓库里的报告
python scripts/selftest.py --keep               # 保留临时工作目录（排查失败用）
```

- **离线**：只用 Python 标准库；不打开任何 `.pdf`（自测没有 PDF 固件），不调用模型 API。
- **固定固件**：`examples/sample_source.md`（合成示例，25 个句子单元）、`examples/case.example.json`、
  `examples/polished.example.json`（正确改稿）、`examples/glossary.example.json`。
- **临时目录**：建 `work/` 与 `input/`，把 `case.json` 复制进去；不污染 Skill 目录。
  如果 `tests/` 不可写（评测环境常把 Skill 目录挂成只读），脚本会退写到系统临时目录并在 stderr 说明，
  不会让自测失败——此时 stdout 的 `report` 字段给的是真实落盘路径。
- **退出码**：`0` 全部通过，`1` 有失败；失败项在 stdout 的 `failed[]` 里给出 `id/title/expected/observed`。

它同时验证两类事：**正确的最小编辑能通过**（且装配出完整 `result.json`），
**以及注入的失效会被报出**。只做前者等于没测（理由见第 5 节）。

---

## 2. 结果结构

报告是一个 JSON 对象（`schema = academic-polish/selftest/v1`），顶层字段：

| 字段 | 含义 |
|---|---|
| `generated_at` | 生成时间（带时区） |
| `skill_version` | 被检 Skill 版本（当前 `1.0.0`） |
| `fixture` | 固件说明：`examples/sample_source.md（合成示例，非任何正式案例）` |
| `seconds` | 本次墙钟耗时（秒，带 3 位小数） |
| `counts` | 汇总计数，见下 |
| `results[]` | 每项用例的结果，见下 |
| `method` | 正向/反向两类用例各自要证明什么 |
| `limits` | 自测自身的边界声明 |

`counts` 的七个键：

```json
{"total": 33, "passed": 33, "failed": 0,
 "defect_tests": 17, "positive_tests": 16,
 "defect_passed": 17, "positive_passed": 16}
```

`results[]` 每项固定含 `id / kind / title / ok / expected / observed / detail`：

- `kind`：`positive`（正向用例）或 `defect`（缺陷注入）。
- `ok`：反向用例的 `ok=true` 表示 `expected` 列表里**至少一个 code 与实际报告的交集非空**；
  正向用例的 `ok=true` 表示该用例的断言成立。注意这是"命中其一"，不是"精确命中"。
- `expected` / `observed`：断言与实测值，失败时用来定位。
- `detail`：人读补充（例如命中了哪些 code、解析出几个单元）。

---

## 3. 17 项缺陷注入清单（D01–D17）

全部从 `scripts/selftest.py` 的 `DEFECTS` 列表逐条抄录，编号未改。做法是：拿正确的
`examples/polished.example.json`，只改一个 pid 的改文（或删行、或改声明字段），再跑 `verify.py`，
断言"必须报出预期 code 之一"。"为什么真实"一列说明这类事故在润色里怎么发生。

| 编号 | 注入的失效模式（title） | 期望报出的 code | 为什么这是真实会发生的润色事故 | 本次实际报出 |
|---|---|---|---|---|
| D01 | L1「尚不清楚」+ `may` 被整句抹掉 | `uncertainty_lost` / `hedge_removed` / `claim_strengthened` | 改写把作者明确的不确定陈述写成确定，是最伤的语义损失 | `uncertainty_lost` |
| D02 | 相关被写成因果 | `correlation_to_causation` | 原文只写 `correlated with`，改文写 `causes`——流畅改写最容易顺手升格 | `claim_strengthened`, `correlation_to_causation` |
| D03 | 否定丢失（`No significant difference` → `A significant difference`） | `negation_lost` | 否定被抹掉，结论直接反转 | `negation_lost` |
| D04 | 数值被顺手指改（12.7 → 12.8） | `number_missing` / `number_fabricated` | 润色最不该碰的就是数据，但"看起来更整齐"的诱惑很常见 | `number_fabricated`, `number_missing` |
| D05 | 文献引用编号丢失 | `citation_missing` | 重排句子时把 `[12,13]` 掉了，读者无法回溯 | `citation_missing` |
| D06 | 图表指向编号被改（Figure 3 → Figure 4） | `xref_missing` | 编号对不上，读者找不到图；标签可译、编号不可变 | `xref_added`, `xref_missing` |
| D07 | 单位被吃掉（12.5 mN → 12.5 m） | `number_missing` | 量纲错误，数值看着没变，最隐蔽 | `number_fabricated`, `number_missing` |
| D08 | 整句重写冒充「修语法」 | `rewrite_not_edit` / `type_mismatch` | 标签说是局部修错，差异说是重写：记录与改动不一致 | `type_mismatch` |
| D09 | 漏处理一个必修句子 | `coverage_missing` | 覆盖度缺口必须是 blocking：没处理的句子不会被"看起来完整"掩盖 | `coverage_missing` |
| D10 | 编造 pid | `polished_unknown_pid` | 改文必须回填真实 pid；凭记忆写 pid 会让记录对不上原文 | `polished_unknown_pid` |
| D11 | 修改类型不在受控表（`type=style`） | `bad_type` | 受控表外的类型无法审计，等于没写类型 | `bad_type` |
| D12 | 改了但不给理由 | `reason_missing` | 无理由的改动，第三方无法判断该不该改 | `reason_missing` |
| D13 | 声明的原句与原文不符 | `original_mismatch` | 原句必须逐字复制；凭记忆重写会让对照表失真 | `original_mismatch` |
| D14 | 锁定术语仍用变体写法（术语表写 `dataset`，改文留 `data set`） | `term_variant_present` | 术语"统一"只改了一半，是术语类最常见的返工点 | `term_variant_present` |
| D15 | 润色引入宣传化/主观化语气（`obviously`/`completely`） | `register_editorializing` / `absolutizer_added` | "显然/完全必须"类表述属于语域漂移与绝对化 | `absolutizer_added`, `register_editorializing` |
| D16 | 因果被降成相关 | `causation_downgraded` | 反向改动同样是语义变化：`Because...` 被改成 `associated with` | `causation_downgraded` |
| D17 | 新增了原文没有的否定 | `negation_added` | 新增否定等于新增主张（`updates occur` → `updates do not occur`） | `negation_added` |

**读表要注意**：这些用例只要求"命中 `expected` 中任一 code"，**不断言 level、不检查 `status` 与退出码**。
所以"17/17 通过"证明的是这些分支在当前词表与阈值下可达，不证明精确率/召回率（详见第 5、9 节）。
另外 `scripts/selftest.py` 顶部 docstring 还写着"15 类真实失效模式"，是早期版本留下的文字漂移；
以 `DEFECTS` 列表的 **17 条**和报告里的 `method` 段为准。

---

## 4. 16 项正向用例清单（P01–P10、L01–L06）

正向用例分两组：**P 类**以端到端链路为主（P01–P07：解析 → 术语 → 核验 → 装配 → 失败路径），
P08–P10 是解析层回归（LaTeX / BOM / 中文）；**L 类**是 `polishlib` 的库级单测
（切句、抽取、限定等级、变体计数、关系识别）。
当前共 16 项（早期版本是 13 项，后追加 P08–P10 覆盖 LaTeX、BOM 与中文）。

| 编号 | 验证什么 | 断言（expected） | 本次观察（observed） |
|---|---|---|---|
| P01 | `extract.py` 解析合成示例 | `exit=0` 且 `units>=20` | `rc=0`、`units=25` |
| P02 | `glossary.py` 产出候选与写法体检 | `exit=0` 且候选 `>0` | `candidates=17`、`spelling_findings=1` |
| P03 | 正确的逐句最小编辑通过核验 | `status=success` 且 `blocking=0 error=0` | `success`，全 0，`overall=1.0` |
| P04 | `assemble.py` 装配 `result.json` 与交付件 | `status=success`、合同字段全填、edits 全覆盖 | `case_status=complete`、`edits=25`、`satisfied=true` |
| P05 | 逐字不改（`no-change`）不被判为错误 | `blocking=0 error=0` | `blocking/error/human_review=0`，`warning=1`（`no_edits_made`） |
| P06 | 没有材料时如实返回失败 | `exit=4` | `rc=4` |
| P07 | 解析失败时仍写出带 `case_id` 的 `failed` 结果 | `exit=4` 且 `status=failed` 带 `case_id` | `rc=4`、`status=failed`、`case_id=example-001` |
| P08 | LaTeX 无空行也能按 `\section`/环境切分，且保护 `\cite`/`\ref`/`12.5 mM` | `units>=5`，`\cite{lee2020}`、`\ref{eq:einstein}`、`12.5 mM` 都在 `protected` 里 | `units=5`，三者均在 `protected`；preamble 与 `\end{document}` 之后被裁掉 |
| P09 | 带 UTF-8 BOM 的 `case.json` 正确解析 | `case_id=bom-001` | `case_id=bom-001` |
| P10 | 中文材料能切句并识别中文限定/否定 | 2 句；最强等级 L2（`可能`）；否定识别到 `未` | `sentences=2`、`level=2`、`neg=["未"]` |
| L01 | 切句不在小数/缩写/引用处断开 | 3 句 | 3 句 |
| L02 | 带单位的量不丢单位、不误吃单词首字母 | 含 `12.5mN/0.62/30s/p<0.01`，且不含 `42s` | 含四项，`42` 独立存在 |
| L03 | 限定强度取最强等级 | L3（`suggest`/`associated with`） | `level=3`，命中 `may/suggest/associated with` |
| L04 | L1 不确定陈述被识别 | 1 | 1 |
| L05 | `data set` 不匹配 `dataset`（变体检查不假阳性） | `0` 与 `1` | `[0, 1]` |
| L06 | 因果与相关分别识别 | 同时命中 `causal` 与 `correlational` | `causal=["causes"]`、`correlational=["correlated with"]` |

P05、P06、P07 是"负向期望的正向用例"：它们断言系统在没材料、没改、解析失败时**如实失败**，
而不是编造成功。这三项与 D 类互补——一个"永远报错"的系统也能过缺陷注入，但过不了 P03/P04/P05。

---

## 5. 为什么必须同时有正向和反向

- **只有正向**：一个"永远返回 `ok`"的核验器能通过全部 16 项正向用例（P03/P04 只是要求它不报错）。
  正向回答的是"会不会误伤正确改稿"，不能回答"该报的会不会报"。
- **只有反向**：一个"见谁都报错"的核验器能通过全部 17 项缺陷注入（甚至 D01–D17 全中）。
  反向回答的是"该报的能不能报"，不能回答"会不会误伤"。
- 所以本套用例把两类都放进同一个脚本、同一份固件：正向证明**不误伤**，反向证明**能报出**；
  缺任何一边，通过率都不说明核验器有效。
- 仍然不对称：D 类只要求"命中 `expected` 中任一 code"，不校验等级、`status`、退出码；
  按 `docs/QA.md` §9 的统计，44 个 code 里只有 21 个被 `DEFECTS` 断言。
  未被覆盖的 code（例如 `citation_added`、`formula_missing`、`major_rewrite`、
  `polarity_flip_suspected`）只能靠代码审阅与真实案例手工验证。

---

## 6. 真实自测数字

以下原样引自仓库里的 `tests/selftest_report.json`（本机作者 checkout，非平台评测；
报告每次运行都会重写 `generated_at` 与 `seconds`，下列是撰写本文件时的快照，以文件当前值为准）：

- `generated_at`: `2026-11-28T11:18:37+08:00`
- `skill_version`: `1.0.0`
- `fixture`: `examples/sample_source.md（合成示例，非任何正式案例）`
- `seconds`: `1.055`
- `counts`: `total=33`、`passed=33`、`failed=0`、`defect_tests=17`、`positive_tests=16`、
  `defect_passed=17`、`positive_passed=16`

即 **33 项 = 17 项缺陷注入 + 16 项正向**，全部通过。`seconds` 是墙钟时间，随机器与磁盘状态波动；
同一 checkout 上本会话多次运行观察到 1.05–1.35 s，属正常范围。

这些数字的适用边界：

1. 跑在**作者本机**（Windows，Python 3.11.9），不是评测平台。
2. 固件是**合成示例**：句子短、结构整齐，数值与结论均为虚构，只用于触发检查分支。
3. 因此它**不是任何正式案例的成绩，也不是平台分数或基准**；不能引用成"33/33 即评测通过"。

---

## 7. 如何复现

```bash
cd <skill root>
python scripts/selftest.py --out /tmp/selftest_report.json    # 推荐：复核用，不覆盖仓库报告
python scripts/selftest.py                                    # 预期会覆盖 tests/selftest_report.json
```

Windows 上用 `python`；Linux/macOS 上可用 `python3`（脚本本身兼容两者）。
若 Skill 目录只读，默认路径写不进去时脚本会退写到系统临时目录，stderr 会打印改写的路径。

**预期输出形状**（stdout，单段 JSON）：

```json
{"ok": true, "passed": 33, "total": 33,
 "defect_passed": 17, "defect_tests": 17,
 "positive_passed": 16, "positive_tests": 16,
 "seconds": 1.2, "report": ".../tests/selftest_report.json",
 "failed": []}
```

判定标准：进程退出码 `0`；`ok=true`；`passed == total == 33`；`failed == []`；
`report` 指向的文件可解析，且 `counts` 与 stdout 一致。
要确认"不是假过"，可以故意破坏一个词表（例如把 `hedge_ladder.json` 的某个等级改空），
预期至少一个 D 类用例变红、退出码变 `1`——改完记得还原。

---

## 8. 回归纪律

改动以下任何一处，**必须重跑自测**并保持 33/33：

1. **词表**：`resources/hedge_ladder.json`、`negation_lexicon.json`、`claim_links.json`、
   `protected_patterns.json`、`change_types.json`、`terminology_seed.json`、`register_profiles.json`。
2. **阈值**：`scripts/verify.py` 的 `SIM_REWRITE=0.60`、`SIM_HARD_REWRITE=0.30`、
   `LEN_MIN=0.45`、`LEN_MAX=1.90`，以及 `overall` 的权重。
3. **抽取与切句**：`scripts/polishlib.py` 的 `split_sentences`、`mask_protected`、`extract_quantities`、
   `norm_number`、`count_form`、`_entry_regex`。
4. **固件**：`examples/` 下的示例被改动时，自测的期望值也要同步更新（否则测的是旧固件）。
5. **顺序敏感项**：`resources/protected_patterns.json` 的**数组顺序就是匹配优先级**
   （公式/引用/交叉引用 → 带单位的量 → `±` 与范围 → 百分比 → 裸数字 → 符号）。
   改顺序会改变抽取结果，必须重跑自测。
6. **自测自身**：改 `DEFECTS`/正向用例/断言后，重跑并更新 `tests/selftest_report.json`。

失败时先看 `results[]` 里 `ok=false` 的那几条的 `expected`/`observed`，再决定是词表/阈值改坏了，
还是断言该更新。注意：**自测通过不等于行为没变**——往某个等级加一个词、放宽一条排除表，
可能 33 项全绿但线上误报已经变了；这类改动要补 `docs/LIMITS.md` §3 的手工探针，并重跑真实示例。

---

## 9. 自测不证明什么

1. **不证明任何具体稿件的润色质量**：固件是合成的短句；真实论文的长句、表格、公式、扫描件都不在覆盖内。
2. **不证明学术正确性**：不判断结论、统计、因果证据是否成立。
3. **不证明语法改对了**：整套检查不发现语法错误（`docs/LIMITS.md` §2）；自测也不测这一层。
4. **不证明精度与召回**：D 类只要求命中其一，不校验等级；44 个 code 中只有 21 个被断言。
5. **不覆盖版面问题**：没有 PDF/docx 固件，双栏、表格、修订痕迹、扫描件的行为不在自测里。
6. **不构成基准分数**：`33/33` 是作者本机的自测结果，不是平台评分，也不是和其他方案的可比成绩。

一句话：自测证明"核验逻辑按设计工作、且不是永远说 ok"；
它不证明"这个 Skill 能用来自动改好任何一篇论文"——后者需要真实案例与人。
