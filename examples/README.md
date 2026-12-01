# examples/ — 示意示例（illustrative），不是任何正式评测案例的结果

## 0. 先读这段声明

**本目录的每一个文件都是示意示例。** 它们不是任何正式评测案例的输入或输出，不是任何模型、任何平台、任何基准的实测记录，也不能被引用为成绩、对照或证据。

- `sample_source.md` 是一篇**虚构稿件**：虚构标题、虚构作者、虚构实验（42 次转移、12.7 km → 3.4 km、12.5 mN 等数值全部是编造的），唯一目的是把 `verify.py` 的检查分支都触发一遍（数值、引用、图表指向、限定词、否定、相关/因果、术语混用、主谓一致、逗号粘连）。
- 这些数值与论断**不来自任何真实论文**，请勿当作领域数据。
- 唯一可以当真的东西是**文件格式与脚本行为**：这些 `.json` 的形状就是脚本真正读写、真正接受的形状。

| 文件 | 是否示例 |
|---|---|
| `case.example.json` | 示例（手写） |
| `sample_source.md` | 示例（手写虚构稿件） |
| `glossary.example.json` | 示例（手写） |
| `polished.example.json` | 示例（手写） |
| `baseline_naive.example.json` | 示例（手写，**不是平台基线**） |
| `result.example.json` | 示例（`assemble.py` 生成的示意输出） |
| `changes.example.md` | 示例（`assemble.py` 生成的示意输出） |

---

## 1. 逐文件说明

### `case.example.json` — 输入合同的示例

- **是什么**：一个最小 `case.json`：`case_id`、`register`、`language`、`task`，以及 `output_contract.fields`（6 个必需字段）。
- **谁生成**：**人手写**。它模拟平台把 `/input/case.json` 递给你时的形状。
- **能否当正式结果用**：不能。它是输入，不是输出；`case_id` 固定为 `example-001`。

### `sample_source.md` — 虚构待润色稿件

- **是什么**：约 280 词的英文 Markdown 稿，6 个标题、19 个正文句，共被切成 25 个句子单元。
- **谁生成**：**人手写**，为触发检查分支而刻意埋错（`These results proves`、`the schedule reduce`、`data set`/`dataset` 混用、逗号粘连、`correlated with` 被写成因果的机会、`No significant difference…` 这类易被误改的否定句）。
- **能否当正式结果用**：不能。它不是任何真实投稿，内容与数值均为虚构。

### `glossary.example.json` — 锁定术语表的示例

- **是什么**：6 行 `locked: true` 的术语表（`dataset`、`gain scheduling`、`terminal error`、`duty cycle`、`eclipse`、`warm-up transient`），其中 `dataset` 一行带 `variants: ["data set"]`，用来演示变体写法检查。
- **谁生成**：**人手写**。参考 `glossary.py` 产出的 `glossary_todo.md` 候选与写法冲突，但从 17 条候选里**只保留本文真正需要统一的 6 行**——这正是文档要求的人工判断步骤，脚本不替你做。
- **能否当正式结果用**：不能。换一篇稿件必须重做，锁错译名比不锁更糟。

### `polished.example.json` — 逐句改文的示例

- **是什么**：25 个 pid 全覆盖（`U0001`–`U0025`），13 句改、12 句 `no-change`。每条带 `revised`（完整改后句）、`type`（受控表 `grammar`/`format`/`terminology`/`no-change`）、`reason`（一句中文理由）。
- **谁生成**：**人手写**。这是本 Skill 里唯一需要「人/Agent 判断」的产物。
- **能否当正式结果用**：不能。它只对 `sample_source.md` 有效。

### `baseline_naive.example.json` — 「无约束流畅改写」的手写示意

- **是什么**：同一批 pid 的**另一种改法**：为读起来顺而重写句子，顺手丢掉一条引用、改了一个数字（`12.7` → `12.8`）、改了一个图号（`Figure 3` → `Figure 4`）、删掉 `No`、把 `may… unclear` 升级成 `will`、把 `correlated with` 升成 `causes`。
- **谁生成**：**人手写**，不是任何模型的真实输出。
- **能否当正式结果用**：**绝对不能**，也**不得**被引用为「平台基础 Agent 基线」或任何实测对照。它只用于演示 `compare.py` 的对照能力。详见第 3 节。

### `result.example.json` — 组装产物的示例

- **是什么**：`assemble.py` 的完整输出（`case_id`、`status`、`polished_text`、25 条 `edits`、6 条 `terminology`、`hedge_changes`、`uncertainties`、`evidence`、`verification`、`output_contract`…）。
- **谁生成**：**脚本生成**。用本目录的四个输入跑 `assemble.py`，重跑结果与它逐字段一致，**唯一会变的是 `environment.generated_at` 时间戳**（已实测核对）。
- **能否当正式结果用**：不能。里面是 `example-001` 与虚构稿件；正式结果是运行你自己的 `/input` 后写到 `/app/output/result.json` 的那一份。

### `changes.example.md` — 人读对照表的示例

- **是什么**：13 行修改对照（定位·类型·原句·改句·理由·相似度）+ 12 句未改动留痕。
- **谁生成**：**脚本生成**（`assemble.py`），与 `polished.example.json` 一起重跑时**字节完全一致**。
- **能否当正式结果用**：不能，理由同上。

---

## 2. 最小调用示例（可直接复制）

在 **skill 根目录** 执行。示例里两个「手写」文件已经备好，直接拷进工作目录当成本次的手写产物：

```bash
cd /path/to/submission          # 进去后应能看到 SKILL.md / scripts/ / examples/
rm -rf /tmp/demo && mkdir -p /tmp/demo

# ① 材料 → 句子单元（25 句）
python3 scripts/extract.py --input examples --text examples/sample_source.md --out /tmp/demo

# ② 术语候选 + 写法一致性体检
python3 scripts/glossary.py --work /tmp/demo

# ③ 这两步本该由你手写；演示时直接复用示例文件
cp examples/glossary.example.json /tmp/demo/glossary.json
cp examples/polished.example.json /tmp/demo/polished.json

# ④ 逐句机械核验
python3 scripts/verify.py --work /tmp/demo

# ⑤ 按 output_contract 组装
python3 scripts/assemble.py --work /tmp/demo --out /tmp/demo/out --case examples/case.example.json
```

Windows 上把 `python3` 换成 `python`，路径分隔符不影响脚本。

**真实会打印的关键字段**（本机实测，空格为可读性加了换行；脚本实际输出单行 JSON）：

```text
# ① extract.py
{"ok": true, "case_id": null, "register": "journal", "register_detected": false,
 "language": "en", "units": 25, "required": 25,
 "by_kind": {"heading": 6, "body": 19}, "protected_tokens": 21,
 "out": "<你传给 --out 的绝对路径>"}

# ② glossary.py
{"ok": true, "candidates": 17, "prefilled_from_seed": 0,
 "spelling_conflicts": 1, "abbrev_problems": 0,
 "wrote": ["glossary_candidates.json", "glossary_work.json", "glossary_todo.md"]}

# ④ verify.py
{"ok": true, "status": "success",
 "counts": {"blocking": 0, "error": 0, "warning": 0, "human_review": 0, "info": 0},
 "metrics": {"coverage_rate": 1.0, "number_preservation_rate": 1.0,
             "citation_preservation_rate": 1.0, "xref_preservation_rate": 1.0,
             "hedge_preservation_rate": 1.0, "negation_preservation_rate": 1.0,
             "term_consistency_rate": 1.0, "edit_record_completeness": 1.0,
             "minimal_edit_mean_similarity": 0.9964, "overall": 1.0},
 "top_errors": []}

# ⑤ assemble.py
{"ok": true, "case_id": "example-001", "status": "success", "case_status": "complete",
 "coverage": 1.0, "edits": 25, "changed": 13, "terminology": 6,
 "hedge_changes": 0, "uncertainties": 1, "output_contract_fields": 6,
 "unmapped_fields": [], "out": "<你传给 --out 的绝对路径>"}
```

三次判读就够：`ok` 是不是 `true`、`units` 是不是你以为的句数（25）、`status` 是不是 `success`。`status` 不是 `success` 说明 `verify.py` 报了 error 或 blocking，按它的 `top_errors` 改 `polished.json` 再重跑 ④。

`/tmp/demo/out/` 里会写出 12 个文件：`result.json`、`polished.md`、`polished.txt`、`edits.jsonl`、`changes.md`、`terminology.csv`、`evidence.json`、`verification.json`、`verify_report.md`、`result.md`、`glossary.json`、`artifacts_manifest.json`。

---

## 3. `baseline_naive.example.json` 到底算什么（必读）

**它是「无约束流畅改写」的手写示意，不是平台的基础 Agent 基线。**

- 这 25 条改文是**人工照着「没有守恒约束时会怎么改」写出来的**，用来演示 `scripts/compare.py` 把两边的失败项摆在一起这件事；它不是任何模型、任何 Agent、任何平台的运行记录。
- 因此**不得**把它写成「基础 Agent 基线」「实测对照」「比基线好 X」。它没有测量过任何东西。

`compare.py` 能把「同一份原文、同一套检查、同一份术语表」下的两份改稿并排打出来。本机用示例文件跑：

```bash
python3 scripts/compare.py --work /tmp/demo \
        --baseline examples/baseline_naive.example.json \
        --skill   /tmp/demo/polished.json
```

真实打印的形状（**全部处在示意基线下**，编号即脚本输出）：

```text
{"ok": true,
 "hard_defects": {"baseline": 11, "skill": 0},
 "overall":      {"baseline": 0.7833, "skill": 1.0},
 "improved": ["number_preservation_rate", "citation_preservation_rate",
              "xref_preservation_rate", "hedge_preservation_rate",
              "negation_preservation_rate", "minimal_edit_mean_similarity", "overall"],
 "regressed": [],
 "out": "/tmp/demo/comparison.json"}
```

读法：示意基线一侧 `blocking 1 + error 10`＝`hard_defects 11`，`overall 0.7833`；本 Skill 一侧 0 个硬缺陷、`overall 1.0`。**这两个数字只说明「这套检查和这两份文件」的差别，不构成任何对模型或平台的评价**，也不能外推成「本 Skill 提升 21.7%」之类的说法。真实对照必须用你自己跑的、同一 `units.json` 下的两份改稿，并保留 `comparison.json` 作为可复核依据。

---

## 4. 从示例到真实案例

正式运行时**不用 `--text`**，输入是平台给的三个东西：

| 示例里的做法 | 正式运行时 |
|---|---|
| `--text examples/sample_source.md` + `--input examples` | `--input /input`，里面是 `/input/case.json`、`/input/task.md` 和真实材料（`.md`/`.txt`/`.tex`/`.docx`/`.pdf`） |
| `--out /tmp/demo` | `--out /app/work` |
| `cp examples/*.example.json` | 你**手写** `/app/work/glossary.json` 与 `/app/work/polished.json` |
| `--out /tmp/demo/out` | `--out /app/output`，产出 `result.json` |
| `case.example.json` | `/input/case.json`（真实 `case_id`、`output_contract`） |

`--text` 只是本地演示开关：给了它就不再扫输入目录。没有 PDF 后端时，`.pdf` 材料会报 `pdf_unparsed`（并如实说明），而 `.md`/`.txt`/`.tex`/`.docx` 照常工作——示例全部是 Markdown，所以在任何机器上都能跑通。

示例的 pids（`U0001`…`U0025`）来自 `sample_source.md` 这一次抽取；换任何材料都必须重新 `extract.py`，**pid 不能手抄**，`polished.json` 里的 pid 必须与新的 `units.json` 对得上。
