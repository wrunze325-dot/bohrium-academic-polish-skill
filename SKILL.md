---
name: academic-language-polish
description: "学术语言润色：把真实科研文本逐句改成「改得对、说得像、没改坏、讲得清」的可复核改稿——最小编辑不整段重写，数字/单位/引用编号/图表指向/公式原样保留，限定强度（may/suggest/是否尚不清楚）逐句守恒检查，术语与 UK/US/连字符写法全篇锁定，输出润色后完整文本 + 逐句修改说明（原文/改文/修改类型/理由）+ 机械核验报告。Trigger on: 润色, 学术语言润色, 论文润色, 改稿, 审校, 校对, 改写, 语言润色, 润色这段, 帮我润色, 术语统一, 限定词, 语气学术化, 学术写作修改, academic language polish, polish this paper, proofread, copy-edit, academic editing, revise the manuscript, hedge preservation, terminology consistency, register check. 不用于: 纯内容问答、整篇翻译、从零生成新的研究发现。"
---

# academic-language-polish — 逐句最小编辑 + 限定强度守恒的可复核润色

这个 Skill 解决的不是「句子写得漂不漂亮」，而是润色最容易出的事故：

1. **改得对**：语法/搭配/标点错误是不是真被改掉，而不是换一种说法把错误盖过去。
2. **说得像**：改完是否仍像同一文体的同行写的——术语全篇一个写法，语域没漂。
3. **没改坏**：原意、限定强度、数据、单位、引用编号、图表指向是否原样。**这一条是本 Skill 的主战场。**
4. **讲得清**：每一处改动有没有原文、改文、类型、理由，别人能不能据此判断「这处该不该改」。

一句话分工：**语法错误由你（调用本 Skill 的 Agent）发现，Skill 负责让每一处改动安全、可复核、不越权。** 它不是自动校对器——`docs/LIMITS.md` 第 2 节写清了这一点。

---

## 0. 先读边界，再动手（不要先改句子）

输入在 `/input`：`case.json`（`case_id`、`task`、`output_contract`、可能的 `register`/`language`）、`task.md`、以及真实材料（`.md` / `.txt` / `.tex` / `.docx` / `.pdf`）。
工作区 `/app/work`，结果写 `/app/output`。

把下面这条顺序当成硬约束：

| 顺序 | 读什么 | 得到什么 | 不许做的事 |
|---|---|---|---|
| 1 | `/input/case.json` | `case_id`（原样进结果）、`output_contract` 要哪些字段、`register`、`language` | 不按字段名猜语义 |
| 2 | `/input/task.md` | 本题到底要润色什么、目标文体、有无特殊要求 | 不把"通读全文"当任务 |
| 3 | `$WORK/units.md` | 逐句工作单：pid、定位、受保护 token、限定词、否定、关系词 | 不看工作单直接改 |

**不许做的事**：不从领域标签、文件名、`case.json` 的 `title` 猜正文内容；材料解析失败时也要落盘一份说明失败原因的结果，而不是继续写改稿。

---

## 1. 五条命令跑完全流程

```bash
SKILL_DIR=/skills/weekly-skill
WORK=/app/work; OUT=/app/output
mkdir -p "$WORK" "$OUT"

# ① 材料 → 句子单元（units.json / units.md）
python3 "$SKILL_DIR/scripts/extract.py" --input /input --out "$WORK"

# ② 术语候选 + 预填术语表 + 写法一致性体检
python3 "$SKILL_DIR/scripts/glossary.py" --work "$WORK"

# ③ 【你来做】读 units.md，写 $WORK/glossary.json 与 $WORK/polished.json
#    格式见第 4 节；先落盘一版，再迭代

# ④ 逐句机械核验（不过就改，改完重跑）
python3 "$SKILL_DIR/scripts/verify.py" --work "$WORK"

# ⑤ 按 output_contract 组装 result.json 与全部交付件
python3 "$SKILL_DIR/scripts/assemble.py" --work "$WORK" --out "$OUT" --case /input/case.json
```

时间不够时的强制顺序：**先跑通 ①→⑤ 落盘一版**（哪怕只改好摘要与前几段），再用剩余时间补段落并重跑 ④→⑤。**落盘的 partial 比没落盘的完整更有用。**

你只需要手写两个文件：`$WORK/glossary.json` 与 `$WORK/polished.json`。其余全部由脚本产生。

---

## 2. 第一步：抽取句子单元（`extract.py`）

它做的事，决定了后面能不能「逐句」而不是「逐段」：

- **先屏蔽保护 token 再切句**。`Figure 3.` 不会被切成两句，`Sec. 3.2` 不会被小数规则误断，`[12,13]` 不会被拆成 `12` 和 `13`。
- 中文按 `。！？；` 切，英文按 `.!?` 切，并避开缩写（`et al.` `e.g.` `Fig.`）、单字母人名首字母、小数与编号。
- 每个单元带：`pid`（`U0001…`，稳定）、`kind`（heading/body/caption/formula）、`section`、`locator`（`p.3 §2 Methods ¶2 s.4`）、`required`、`protected`（必须原样保留的 token）、`hedge_level`（L1–L5）、`negators`、`links`（相关/因果/条件）、`register_flags`。
- PDF 分页读，`pymupdf → pdfplumber → pypdf` 三级降级；无文字层会明说 `no_text_layer`，**不猜内容**。`.docx` 读 `word/document.xml`。PDF 的"一句一行"会按「上一行无句末标点」合并回段落。
- 参考文献节之后的内容标 `required=false`，不计入覆盖度。

产物：`units.json`（机器可读）、`units.md`（你照着改的工作单）。**`units.md` 是唯一权威的原句来源。**

---

## 3. 第二步：术语与写法（`glossary.py`）

产出 `glossary_candidates.json` / `glossary_work.json` / `glossary_todo.md`。人读件里三块：

1. **候选术语**（频次 × 标题摘要加权 × 短语长度排序），命中 `resources/terminology_seed.json` 的行已预填译名/写法。
2. **写法一致性**：UK/US 与连字符混用（`dataset` vs `data set`、`state-of-the-art` vs `state of the art`、`analyse` vs `analyze`）。给出多数写法与少数出现位置。
3. **缩写首现**：缩写早于全称、全称重复展开、全篇从未展开。

**你要做的**：只保留本文真正需要统一的行（建议 10–40 行），写进 `$WORK/glossary.json`，`locked: true`。

两条纪律：
- 一条术语只对应一个写法。`verify.py` 会在**每一处出现位置**检查它。
- 种子命中只是建议。**锁错译名比不锁更糟**——填之前先确认；不确定就删掉这一行。
- 人名、机构名、仪器型号、软件名保留原文，不译也不锁。

---

## 4. 第三步：逐句最小编辑（你的主要工作）

### 4.1 两个文件的确切格式

`$WORK/glossary.json` — 锁定术语表：

```json
{"schema": "academic-polish/glossary/v1", "target_language": "en",
 "terms": [
   {"term": "dataset", "final": "dataset", "variants": ["data set"], "locked": true,
    "note": "原文两种写法混用，统一为 dataset"},
   {"term": "binding affinity", "final": "结合亲和力", "locked": true}
 ]}
```

`$WORK/polished.json` — 逐句改文（外面包一层 `{"polished":[ … ]}` 最清楚，另两种写法也收）：

```json
{"schema": "academic-polish/polished/v1", "target_language": "en",
 "polished": [
   {"pid": "U0005", "revised": "Across 42 simulated transfers the schedule reduces the terminal position error from 12.7 km to 3.4 km.",
    "type": "grammar", "reason": "主语 the schedule 单数，reduce 改为 reduces；数值与单位未动"},
   {"pid": "U0006", "revised": "These results prove that gain scheduling is necessary for reliable low-thrust orbit raising.",
    "type": "grammar", "reason": "These results 复数，proves 改为 prove；作者原句的 necessary 保持不变"}
 ]}
```

`revised` 必须写**改后的完整句子**（不是片段，不是"已润色"）。`type` 取下面八个之一，`reason` 一句话说清为什么改。

### 4.2 修改类型只能从这张表选（与 `resources/change_types.json` 一致）

| type | 用在哪 | 子类举例 |
|---|---|---|
| `grammar` | 目标语言的规则级错误 | 主谓一致、时态、冠词、介词、单复数、悬垂修饰、逗号粘连、句子残缺 |
| `usage` | 语法没错但词不对/搭配不对 | 搭配、错词、词性、冗余、假朋友 |
| `register` | 语法没错但不属于这个文体 | 口语化、宣传化、绝对化、人称误用、情感化评论 |
| `terminology` | 同一概念两种写法 | 术语漂移、缩写首现、大小写、连字符、UK/US |
| `clarity` | 读不懂而不是写错了 | 长句切分、名词化过度、歧义、信息顺序 |
| `cohesion` | 句间不接 | 缺过渡、连接词用错、指代顺序 |
| `format` | 标点、空格、引用格式、数字格式 | **改到数字时必须写「仅格式，未改数值」** |
| `no-change` | 读过、判断不该动 | 也要给理由：不动也是一个决定 |

### 4.3 编辑检查清单（照着找，不靠灵感）

逐句过一遍，命中哪条就改哪条；**不命中就不动**。

1. **主谓一致**：`These results proves` → `prove`；`the schedule reduce` → `reduces`；`no regime appear` → `appears`（`no + 单数`）。
2. **动词形式**：`be known to loses` → `lose`（不定式后原形）；`to + V-ing` 只有固定搭配才成立。
3. **冠词**：可数单数首次提及必须有 `a/an/the`；`an` 用于元音音素（`an MRI` 例外按音）。
4. **时态**：Methods/Results 过去时；已确立知识现在时；**不要为了"更统一"把时态全改成一种**——那会改掉句子承载的时间信息。
5. **逗号粘连（comma splice）**：两个独立句用逗号连 → 分号、句号或并列连词。`…variation, however the evidence…` → `…variation; however, the evidence…`。
6. **悬垂修饰**：`Comparing the two groups, the difference was significant.` → 补出主语。
7. **搭配**：`make an experiment` → `conduct an experiment`；`do a research` → `conduct a study`。
8. **名词化过度**：`The implementation of the evaluation of the model was performed by us.` → `We evaluated the model.`（仅在确实读不动时才改）
9. **术语一致**：按 `glossary.json` 统一；`data set`/`dataset` 全文一个写法。
10. **缩写首现**：`full form (ABBR)` 一次，之后只用 `ABBR`。
11. **语域**：删口语（`a lot of` `really` `pretty`）、宣传词（`novel` `groundbreaking` `remarkable` 视文体）、主观断言（`obviously` `clearly` `众所周知`）。
12. **标点与格式**：`92.4 %` → `92.4%`（依期刊惯例，但要全篇一致）；中文用全角标点；引用格式统一。

**禁止**：为了"更地道"把能读懂的句子整体重写；把被动改主动、名词化改动词化当作错误处理（除非确实造成歧义或违反目标语域）。`verify.py` 会用相似度抓这类改动（`rewrite_not_edit` / `major_rewrite` / `type_mismatch`）。

### 4.4 必须原样保留的东西（不可协商）

- **数字与单位**：`12.7 km`、`12.5 mN`、`0.62`、`92.4%`、`1,250 rpm`、`3,800 cycles`、`p < 0.01`、`±` 值、范围。
  **单位大小写是内容**：`mM`（毫摩尔）≠ `mm`（毫米）。`verify.py` 的数值归一**不折叠大小写**，正是为了不让这类量纲错误溜过去。
- **文献引用**：`[12,13]`、`(Smith et al., 2020)`、`\cite{...}`。不许删、不许改号、不许新增。
- **图表/公式/章节指向**：`Fig. 2` 可译成 `图 2`，**编号不可变**。
- **公式与 LaTeX 环境**：整块照抄，包括内部标点。
- **否定**：`No significant difference was observed` 是一个实质结论，不是冗词。删掉它等于把结论反转。
- **限定强度**：见第 5 节。

---

## 5. 第四步之前：限定强度守恒（本 Skill 的核心检查）

`resources/hedge_ladder.json` 把主张强度分成五级（序数，不是等距刻度）：

| 等级 | 含义 | 典型词 |
|---|---|---|
| **L5** 强断言 | 声称已证明/必然/普遍成立 | prove, demonstrate, establish, necessarily, always, 证明, 证实, 必然, 总是 |
| **L4** 强报告 | 报告明确发现或大幅效应 | show, indicate, reveal, find, observe, significant(ly), markedly, 表明, 显示, 显著 |
| **L3** 中等推断 | 从证据推断但不声称证明（Discussion 的安全档） | suggest, support, consistent with, associated with, correlated with, 提示, 支持, 相关 |
| **L2** 弱情态 | 显式模态/表象限定。**删掉它 = 把猜测写成断言** | may, might, could, possibly, potentially, appears to, seems, 可能, 也许, 似乎 |
| **L1** 显式不确定 | 明说问题未解 | remains unclear, unknown, warrants further study, preliminary, 尚不清楚, 有待研究, 初步 |

四条硬规则（`verify.py` 逐条实现）：

1. **相关不许写成因果**。原文 `correlated with` / `associated with` / `与…相关`，改文不许出现 `cause` / `lead to` / `导致` / `因此`。这是润色里最伤的一类改动，`correlation_to_causation` 直接判 error。
2. **否定与限定不进"风格"**。`may` 不许升级成 `will`；`suggest` 不许升级成 `demonstrate`；`only` `at most` `up to` `approximately` `respectively` 这类量词与条件（`only if` `unless` `under X`）必须留下。
3. **L1 不许消失**。原文说"尚不清楚"，改文说"尚不清楚"或把它写进 `uncertainties`；直接把句子改成结论是 blocking（`uncertainty_lost`）。
4. **强度变化必须登记**。如果你确实认为作者该升级/降级主张，把那句话的 `reason` 里写清"强度 L3→L4，理由……"，`hedge_changes` 会自动记一条。**未登记的强度变化按 error 处理。**

反过来也成立：**不要在润色时"顺手"削弱结论**。把 `prove` 改成 `may suggest` 也是语义改动（`claim_weakened`），除非作者要求或你有明确依据。

---

## 6. 第五步：机械核验与修复循环（`verify.py`）

`verify.py` 对每个单元逐条比对，产出 `verify.json`（机器）+ `verify_report.md`（人读）。**核对的是原文与改文，不是你的自述。**

| 检查族 | 判据 | 级别 |
|---|---|---|
| 覆盖 | 每个 `required` 单元有非空改文；无未知/重复 pid | blocking |
| 数值与单位 | 原文的量（含单位、百分比、p 值、± 值、范围）在改文里出现；改文不许出现原文没有的量 | error |
| 文献引用 | 引用标记原样保留，不许新增 | error |
| 交叉引用 | `Fig./Table/Eq./Sec.` 的编号不变 | error |
| 公式 | 公式片段原样 | error |
| 限定强度 | 见第 5 节（`hedge_removed` / `uncertainty_lost` / `claim_strengthened` / `hedge_marker_lost` / `absolutizer_added`） | blocking / error / warning |
| 否定 | 否定丢失 error；新增否定、辖域缩小、极性动词互换 → 转人工 | error / human_review |
| 相关因果条件 | 相关写成因果 error；因果降为相关 warning；条件限定丢失 error | error / warning |
| 术语一致 | 锁定术语不许出现变体写法；锁定形式出现次数不得少于原文 | error |
| 修改记录 | 改动的句子必须有 `type`（受控表）与 `reason`；声明的 `original` 必须与原文一致 | error |
| 最小编辑 | 改动句相似度 <0.30 判 `rewrite_not_edit`（error）；<0.60 判 `major_rewrite`（warning）；标 `grammar/usage/format` 但相似度 <0.75 判 `type_mismatch` | error / warning |
| 长度 | 长度比超出 0.45–1.90 → 疑似漏句或扩写 | warning |

判定：**blocking 必须为 0**；error 未清零则 `assemble.py` 会把 `status` 降为 `partial`（这是有意的，不许把有错的说成 success）。

**修复顺序**（按这个顺序改，收敛最快）：

```
coverage_missing
→ term_variant_present / term_missing
→ number_missing / number_fabricated / citation_* / xref_* / formula_*
→ negation_lost / hedge_removed / uncertainty_lost / correlation_to_causation / conditional_removed
→ rewrite_not_edit / type_mismatch
→ 其余 warning
```

每轮改完重跑 ④。一般 2 轮内收敛。`warnings` 不要求全改，但会进结果的 `uncertainties`，需要人工看的会标 `human_review`。

`docs/QA.md` 是完整判据表（含每个 code 的已知误报），改到不确定时查那里。

---

## 7. 分批协议（900 秒 / 64 次请求怎么花）

脚本总共 < 3 秒，预算几乎全花在改稿调用上。

1. 每次处理 **8–12 个 `required` 单元**（约 1200–2500 词）。顺序：标题/摘要 → 正文 → 图注与表头 → 脚注/参考。
2. 每次调用携带三样东西：① 已锁定术语表（相关行即可）；② **上一批最后一两句的已定改文**（保持衔接与指代一致）；③ 本批每个单元的 `pid`、`locator`、`protected` 列表。
3. 先只在脑子里改，**按批落盘** `polished.json`；不要攒到最后一次性写。落盘后立刻跑 ④。
4. 建议分配：70% 用于正文段落，20% 用于修复轮，10% 留给失败兜底。
5. 页面很多时先 `--max-pages N` 或 `--max-units N` 跑通全链路并落盘，再逐批扩大范围。
   **注意 `--max-units` 的语义**：它把后面的单元从 `units.json` 里裁掉，被裁掉的内容不进覆盖度分母，
   所以核验仍可能报 `coverage_rate=1.0`、`status=success`。这是有意的（截断是"本次只处理到这里"，
   不是"漏改"），但**意味着你必须在 `status_reason` 或 `uncertainties` 里自己写明处理范围**，
   否则读者会以为全文都改过了。要证明"全文已处理"，就别用 `--max-units`。

---

## 8. 异常处理：如实报告，不猜内容

| 情况 | 行为 |
|---|---|
| 无文字层 / 扫描件 | `extract.py` 报 `no_text_layer`；**不猜内容**，不产出臆造改稿；结果 `status=failed` 并写明可人工接管的位置 |
| PDF 加密 / 损坏 / 无可用后端 | 报 `pdf_unparsed`，写明哪个后端失败；不写空结果冒充成功 |
| 乱码字体（缺 ToUnicode） | 原样保留并标 `garbled_text`，不"修复"成看似合理的内容 |
| 双栏 / 跨页 / 表格单元格 | 段落恢复会退化；`units.md` 里能一眼看出错序，先人工核对再改；`uncertainties` 留一条说明 |
| 编码混乱 / 中日英混排 | 按实际字符判定语言；`quote` 保留原文语言；不能判断的部分标 `human_review` |
| `output_contract` 字段看不懂 | **不猜**：`unmapped_fields` + `uncertainties`，`case_status=partial`。宁可如实报缺，不要幻觉填充 |
| 术语表内部冲突 | 以多数用法为准，冲突点在 `uncertainties` 列出请人确认 |
| 目标文体不明 | 按 `journal` 处理并 `register_detected=false`，提示可切换。**文体不明时只做在任何文体下都算错的修改**（语法/搭配/标点） |
| 材料缺失 | `extract.py` 退出码 4；`assemble.py` 仍写出带 `case_id` 的 `status=failed` 结果，不留空目录 |
| 时间不够 | 先落盘已改部分 → `verify` 如实显示覆盖缺口 → `assemble` 输出 `partial`，`status_reason` 写明剩余范围 |
| 输入是"先翻译再润色" | 先翻译再进本流程，并在 `reason` 里区分两类操作；不要混在一次改动里 |

---

## 9. 产物清单

| 位置 | 文件 | 用途 |
|---|---|---|
| `$WORK` | `units.json` / `units.md` | 句子单元与逐句工作单（**原句唯一来源**） |
| `$WORK` | `glossary_candidates.json` / `glossary_work.json` / `glossary_todo.md` | 术语候选与写法体检 |
| `$WORK` | `glossary.json` / `polished.json` | **你手写的两个文件** |
| `$WORK` | `verify.json` / `verify_report.md` | 机器可读 / 人读的核验报告 |
| `$OUT` | `result.json` | **唯一机器入口**（含 `case_id` 与 `output_contract` 全部字段） |
| `$OUT` | `polished.md` / `polished.txt` | 润色后完整文本（保留 Markdown/LaTeX 结构） |
| `$OUT` | `edits.jsonl` | 逐句记录（含未改动句，一行一句） |
| `$OUT` | `changes.md` | 人读的原文/改文对照表（逐条：定位·类型·原句·改句·理由·相似度） |
| `$OUT` | `terminology.csv` | 术语表（写法、出现次数、是否已统一、首现位置） |
| `$OUT` | `evidence.json` | 每句的定位、受保护 token、限定等级、原文 SHA-256 |
| `$OUT` | `verification.json` / `verify_report.md` | 核验件 |
| `$OUT` | `result.md` / `artifacts_manifest.json` | 一页纸摘要 / 产物清单（含 sha256） |

`result.json` 必带：`case_id`、`status`、`status_reason`、`polished_text`、`edits`、`terminology`、`hedge_changes`、`uncertainties`、`verification`、`evidence`、`output_contract`、`change_log`、`limits`。合同要求而本 Skill 产不出的字段，写进 `output_contract.unmapped_fields` 并降 `case_status=partial`。

---

## 10. 最小调用示例（示例，不是正式案例结果）

输入 `examples/case.example.json`（**示意**）：

```json
{"case_id": "example-001", "register": "journal", "language": "en",
 "output_contract": {"fields": ["polished_text", "edits", "terminology",
                                "hedge_changes", "uncertainties", "status"]}}
```

```bash
cd /skills/weekly-skill
python3 scripts/extract.py  --input examples --text examples/sample_source.md --out /tmp/demo
python3 scripts/glossary.py --work /tmp/demo
# 手写 /tmp/demo/glossary.json 与 /tmp/demo/polished.json（示例见 examples/）
python3 scripts/verify.py   --work /tmp/demo
python3 scripts/assemble.py --work /tmp/demo --out /tmp/demo/out \
        --case examples/case.example.json
```

示意输出（节选，**example**）：

```json
{"case_id": "example-001", "status": "success", "case_status": "complete",
 "register": "journal", "language": "en",
 "polished_text": "# Adaptive Gain Scheduling for Low-Thrust Orbit Raising\n\n…",
 "edits": [{"pid": "U0005", "location": "§Abstract ¶3 s.3", "type": "grammar",
            "original": "Across 42 simulated transfers the schedule reduce the terminal position error from 12.7 km to 3.4 km.",
            "revised": "Across 42 simulated transfers the schedule reduces the terminal position error from 12.7 km to 3.4 km.",
            "reason": "主语 the schedule 单数，reduce 改为 reduces；数值与单位未动",
            "changed": true, "similarity": 0.996}],
 "terminology": [{"term": "dataset", "final": "dataset", "occurrences_source": 1,
                  "occurrences_revised": 2, "unified": true}],
 "hedge_changes": [],
 "verification": {"status": "success",
                  "metrics": {"coverage_rate": 1.0, "number_preservation_rate": 1.0,
                              "citation_preservation_rate": 1.0, "xref_preservation_rate": 1.0,
                              "hedge_preservation_rate": 1.0, "term_consistency_rate": 1.0,
                              "overall": 1.0}}}
```

完整示例见 `examples/result.example.json` 与 `examples/changes.example.md`。**全部示例都是示意，不是任何正式案例的成绩。**

---

## 11. 自查（60 秒）

```bash
python3 scripts/selftest.py    # 离线自测：33 项（17 项缺陷注入 + 16 项正向），约 1–2 秒
```

自测同时验证两件事：正确的改稿能通过，**以及**注入的 17 类真实润色事故会被报出来。
只做正向的自测等于没测——一个永远说 ok 的核验器也能过正向。

交付前再手工确认：

```bash
python3 - <<'PY'
import json
r = json.load(open('/app/output/result.json', encoding='utf-8'))
v = json.load(open('/app/output/verification.json', encoding='utf-8'))
print('case_id', r.get('case_id'), '| status', r.get('status'))
print('edits', len(r.get('edits', [])), '| changed',
      sum(1 for e in r.get('edits', []) if e.get('changed')))
print('blocking', v['counts']['blocking'], '| error', v['counts']['error'])
print('overall', v['metrics']['overall'])
print('contract', (r.get('output_contract') or {}).get('satisfied'),
      '| unmapped', (r.get('output_contract') or {}).get('unmapped_fields'))
PY
```

通过标准：`case_id` 与输入一致；`blocking=0`；每条 `edits` 都有 `location/type/reason`；`status` 与 `verification.status` 不自相矛盾；不确定项都进了 `uncertainties`。

---

## 12. 依赖、版本与维护

- Python ≥3.9，**只用标准库**；PDF 可选后端按 `pymupdf` → `pdfplumber` → `pypdf` 降级（缺了仍可处理 md/txt/tex/docx）。不联网、不调用模型 API。
- 版本 `1.0.0`。资源：8 个 JSON 词表 + 13 个脚本 + 5 篇文档 + 8 个示例 + 4 份自测/消融/红队报告，全部 UTF-8 文本，无二进制、无符号链接，符合 ≤50 文件 / 单文件 ≤500KB / 总计 ≤2MB 的限制。
- 改 `resources/*.json` 或 `scripts/verify.py` 的阈值后**必须重跑 `scripts/selftest.py`**（应保持 33/33）。
- `resources/protected_patterns.json` 的**数组顺序就是匹配优先级**（公式/引用 → 带单位的量 → ± 与范围 → 百分比 → 裸数字 → 符号）；改顺序会改变抽取结果，改完同样要重跑自测。

---

## 13. 限制（不含糊）

1. **不发现语法错误**。语法错误由调用本 Skill 的 Agent 发现；Skill 保证改动安全、可复核、不越权。把它当自动校对器会误用。
2. **机械核验证明保真与覆盖，不证明文采**。「改得是否更像同行写的」需要人工或评审判断。
3. **限定强度是词表序数判定**，不解析句法辖域；`significant` 的统计义与幅度义区分不了；中文否定的辖域比英文更难判。`human_review` 项必须由人读。
4. **版面极端时阅读顺序会退化**（正文绕图、三栏夹通栏图、跨页表格列错位）：`units.md` 里能看出错序，先人工核对再改。
5. **不联网核验** DOI / 作者 / 年份；不重算实验数据；不判断结论是否为真。
6. **种子术语表是跨学科通用表**，细分领域必须人工补；锁定错译名比不锁定更糟。
7. **不做图像理解**：图内文字若不在正文或图注里，不构成证据，也不臆造。
8. 详见 `docs/LIMITS.md`（逐条：什么会坏、怎么发现、怎么办）。
