# USAGE — 学术语言润色 Skill 使用手册

执行手册，不是介绍材料。读者是平台上要跑完一个 case 的 Agent：读完后应知道第一步跑什么、手写哪两个文件、
每批改几句、核验报错时先修哪一类。

## 0. 运行时事实

| 项 | 值 |
|---|---|
| Skill 安装路径 | `/skills/weekly-skill` |
| 输入目录 | `/input`，内含 `case.json`、`task.md` 与材料文件 |
| 工作目录 | `/app/work`（所有脚本 `--work` 的默认值） |
| 输出目录 | `/app/output`（`assemble.py --out` 的默认值） |
| 执行预算 | 64 次模型请求；900 秒总时长；单次响应 16384 token（含推理） |
| 依赖 | 仅 Python 标准库；脚本不联网、不调用模型 API、无需 API key |
| 资源 | `resources/` 下 7 个 JSON 词表，脚本按 Skill 根目录相对定位 |

`scripts/` 下共 7 个 py 文件，其中 **6 个是入口**，`scripts/polishlib.py` 是库、不是入口：

| 入口 | 作用 | 默认读写 |
|---|---|---|
| `scripts/extract.py` | 材料 → 句子单元 | `/input` → `/app/work` |
| `scripts/glossary.py` | 术语候选 + 预填术语表 + 写法体检 | `/app/work` |
| `scripts/verify.py` | 逐句机械核验（主通道、门禁） | `/app/work` |
| `scripts/assemble.py` | 按 `output_contract` 组装交付件 | `/app/work` → `/app/output` |
| `scripts/compare.py` | 同一核验器下两份改稿对照（可选） | `/app/work` |
| `scripts/selftest.py` | 离线自测 33 项（安装自检） | 默认写 Skill 内部 |

`scripts/selftest.py` 当前为 **33/33 通过（17 项缺陷注入 + 16 项正向）**，用 `examples/sample_source.md`
合成示例跑，不联网、不读 PDF。它证明「安装完好」，不是平台评测结论；用例数会随脚本演进变化，
引用具体数字时以报告里的 `counts` 为准。

**最关键的一条约定：整个流程里，Agent 只用手写两个文件。**

```
/app/work/glossary.json     术语表（锁定写法）
/app/work/polished.json     逐句改文 + type + reason
```

除此之外的一切产物——`units.json`、`units.md`、`extract_report.json`、`glossary_candidates.json`、
`glossary_work.json`、`glossary_todo.md`、`verify.json`、`verify_report.md`，以及 `/app/output` 下的 12 个交付件
——全部由脚本生成，每次运行都会覆盖。不要手改这些产物。

## 1. 一句话说明这个 Skill 做什么、不做什么

**做什么**：把一份学术稿件（期刊论文 / 学位论文 / 基金申请 / 审稿回复 / 摘要 / 会议论文）逐句做**最小编辑**
式语言润色——语法、用法、语域、术语统一、清晰度、衔接、格式；同时用机械核验保证数值、单位、引用编号、
交叉引用、公式、限定强度、否定、相关/因果标记、术语写法**一字不动地保留**，并输出可复核的逐句修改台账。

**不做什么**：不重写论文、不增删论点、不做翻译、不补实验或文献、不改数值、不判断结论是否学术正确、
不联网核实 DOI 或作者年份、不评估「是否更像同行写的」这一层——最后一条没有机械判据，脚本不假装能测。

判断结构是两条通道：通道一是 `polished.json`（你写的改文与理由），通道二是 `scripts/verify.py`（机器逐句
核验）。通道二不评价文采，只回答一个可判定问题：**这次润色有没有把作者的意思改坏**。

## 2. 适用与不适用条件

**应当触发**：输入里有成篇学术文本（`.md` / `.markdown` / `.txt` / `.tex` / `.docx` / `.pdf`），要求是润色、
语言修订、术语统一、语法修订或学术表达规范化；任务要求保留事实与数值（「不要改数字」「保留引用」「保持
原意」是典型信号）；任务要求逐句可追溯的修改说明（`edits` / `changes` / 修改记录 / change log）；`case.json`
里有 `register`（或 `genre` / `document_type` / `文体`）或 `output_contract`。

**不应触发**：

- **纯内容问答不应触发本 Skill。** 例如「这篇论文的方法有什么局限」「解释一下这段摘要的意思」「两组结果
  哪个更好」——这类请求要的是理解与判断，本 Skill 没有对应产物，触发它只会浪费请求预算并产出一份没被
  要求的 `result.json`。
- 要求新增内容（补写讨论、补文献综述、扩写方法、生成摘要）——这是写作，不是润色。
- 要求翻译——`polished.json` 的改文与原文逐句对应，翻译会同时触发 `rewrite_not_edit` 与受保护 token 丢失。
- 要求判断学术正确性、复现实验、核实引用真伪——机械核验不会提高这一层的可靠性。
- 材料是无文字层的扫描 PDF——`extract.py` 以退出码 5 结束（第 9 节）。
- 文体非学术文本（营销文案、新闻稿、产品说明）——`register_profiles.json` 只覆盖 `journal` / `thesis` /
  `grant` / `referee-response` / `abstract` / `conference` / `unknown`。
- 只要格式转换（LaTeX → Word 排版、模板套用）——`assemble.py` 只输出 Markdown 与 JSON/CSV，不做 Office 排版。

## 3. 五条命令的快速路径

在任意目录执行均可，脚本用绝对路径调用。五条覆盖「自检 → 解析 → 术语 → 核验 → 装配」；第 3 步（写两个
文件）是模型环节不是命令，见第 4、5 节。

```bash
SKILL_DIR=/skills/weekly-skill
WORK=/app/work
OUT=/app/output
IN=/input

# 1) 安装自检：33 项，0=全通过 / 1=有失败；建议显式给 --out；默认写到 $SKILL_DIR/tests/，只读挂载时 selftest 会自动退到临时目录
python3 "$SKILL_DIR/scripts/selftest.py" --out "$WORK/selftest.json"
# 2) 解析材料 → units.json / units.md / extract_report.json；0=成功 / 4=无可用材料 / 5=解析不出文本
python3 "$SKILL_DIR/scripts/extract.py" --input "$IN" --out "$WORK"
# 3) 术语候选 + 写法体检 → glossary_candidates/glossary_work/glossary_todo；0=成功 / 4=缺 units.json
python3 "$SKILL_DIR/scripts/glossary.py" --work "$WORK"
#    >>> 模型环节：手写 $WORK/glossary.json 与 $WORK/polished.json（第 4、5 节）<<<
# 4) 逐句核验 → verify.json / verify_report.md；0=通过 / 1=有 error / 2=units 损坏 / 3=有 blocking（优先于 1）
python3 "$SKILL_DIR/scripts/verify.py" --work "$WORK"
# 5) 装配 → /app/output 下 12 个交付件；0=success 或 partial / 4=无 units.json / 5=blocking 未清零
python3 "$SKILL_DIR/scripts/assemble.py" --work "$WORK" --out "$OUT" --case "$IN/case.json"
```

**第 6 条命令只在需要证据时跑。** `scripts/compare.py` 用同一个核验器给两份改稿打分，回答「同一原文、同一
检查、同一术语表下，两份输出的失败项与指标各是多少」。它需要对照侧的 `polished.json` 作 `--baseline`；没有
对照侧就不要跑，也不要编造基线。写出 `comparison.json` / `comparison.md`，退出码 0=完成 / 4=文件不存在。

```bash
python3 "$SKILL_DIR/scripts/compare.py" --work "$WORK" \
    --baseline "$WORK/baseline_polished.json" --skill "$WORK/polished.json"
```

脚本自带的声明要照说：这是「**没改坏**」的对照，不覆盖「改得是否更好」——后者需要人工或平台评审。

**实测耗时**（`examples/` 合成示例，25 个单元）：`extract.py` 0.24 s、`glossary.py` 0.16 s、`verify.py` 0.25 s、
`assemble.py` 0.28 s、`compare.py` 0.34 s、`selftest.py`（33 项）1.22 s，全部退出码 0。**脚本总耗时在 3 秒
以内**，900 秒预算几乎全部留给模型改稿。

## 4. 逐步操作手册

每步固定回答四个问题：读什么、写什么、产物文件名、失败怎么办。`$WORK` = `/app/work`，`$OUT` = `/app/output`，
`$SKILL_DIR` = `/skills/weekly-skill`。

### 第 0 步：读输入

**读什么**（按顺序，读完再动手）：`$IN/case.json`——取 `case_id`、`register`（或 `genre` / `document_type` /
`文体`）、`language`、`task`、`output_contract`，合同决定 `result.json` 必须有哪几个字段；`$IN/task.md`——取硬
约束（目标语言、允许改什么、禁止改什么、字数要求）；`$IN` 下的材料文件列表（`case.json` / `task.md` /
`readme.md` / `resources.yaml` 不会被当正文材料）。

**写什么**：不写文件。只建立判断：文体是什么、目标语言是什么、合同要几个字段。**产物**：无。

**失败怎么办**：`case.json` 缺失或非法时不要停——`extract.py` 退回默认值（文体按 `journal` 处理、
`register_detected` 置 `false`），`assemble.py` 以 `case_id = null` 装配，`result.json` 的 `uncertainties` 会写明
「文体未声明」。`output_contract` 写法看不懂（嵌套对象、字段名不常见）时先不要猜：跑完 `assemble.py` 看
`output_contract.unmapped_fields`，映射不上的字段会被如实列出、`status` 降为 `partial`（第 9 节）。

### 第 1 步：extract.py——材料变句子单元

```bash
python3 "$SKILL_DIR/scripts/extract.py" --input "$IN" --out "$WORK"
python3 "$SKILL_DIR/scripts/extract.py" --input "$IN" --out "$WORK" --text "$IN/paper.md"  # 只读指定材料
python3 "$SKILL_DIR/scripts/extract.py" --input "$IN" --out "$WORK" --max-units 200         # 截断
```

**读什么**：`$IN` 下的材料；`--text` 可重复，给了就不再扫目录。

**写什么**：三个产物，只读不写——`$WORK/units.json`（机器主索引：`pid`、`text`、`kind`、`section`、`locator`、
`required`、`protected`、`hedge_level`、`negators`、`links`、`language`）；`$WORK/units.md`（人读工作单：逐句
定位、受保护 token、限定词、否定标记、关系词与原文）；`$WORK/extract_report.json`（材料清单含编码与
warnings，以及单元数、`required` 数、受保护 token 数）。

`pid` 形如 `U0001`，同输入同顺序必然同 `pid`——这是后面所有脚本的锚点，不要自己重编。`required` 的判定是
`kind in ("body", "caption", "heading") and not in_refs`，即**参考文献区里的句子 `required=false`、不计覆盖
率**；`kind` 只有 `heading` / `body` / `caption` / `formula` 四类。`stats.required` 是覆盖率的分母，
`stats.protected_tokens` 是必须原样保留的 token 总数，`stats.units_with_hedge` 是带限定词的句数。示例档实测：
25 个单元、25 个必修为、21 个受保护 token、6 句带限定词、2 句带否定。

**失败怎么办**：退出码 4 表示 `reason=no_material`（目录里没有可识别材料）或 `material_missing`（`--text` 路径
不存在），处置见第 9 节——不要编造正文，直接跑第 5 步装配出 `status=failed` 的 `result.json`。退出码 5 表示
`reason=no_text`：材料读到了但没抽到句子，最常见原因是扫描 PDF 无文字层，看 `extract_report.json` 的
`warnings`（`kind` 为 `no_text_layer` / `pdf_unparsed` / `docx_unparsed`）。退出码 0 但 `required` 数远小于
预期时，检查是否误用了 `--max-units`（默认 0 = 全部）。

### 第 2 步：glossary.py——术语与写法工作单

```bash
python3 "$SKILL_DIR/scripts/glossary.py" --work "$WORK"
python3 "$SKILL_DIR/scripts/glossary.py" --work "$WORK" --max-terms 40
```

**读什么**：`$WORK/units.json`；没有它直接退出 4。

**写什么**：三个产物，脚本只给建议不做决定——`$WORK/glossary_candidates.json`（候选术语，按「频次 × 标题/
摘要加权 × 短语长度」排序，附写法一致性体检与缩写首现体检）；`$WORK/glossary_work.json`（预填草稿，种子表
命中的行带 `zh` / `locked=true`）；`$WORK/glossary_todo.md`（人读工作单：候选表、UK/US 与连字符写法冲突、
缩写「重复展开 / 先裸用 / 从未展开」）。

`glossary_work.json` 的 schema 与最终 `glossary.json` 相同但它是**草稿**：`locked` 只是建议，`term` 是原文里
抽到的形态（大小写、单复数各异），不是要锁定的最终写法。**锁定一个错译名比不锁更糟**：锁错之后
`verify.py` 会在每处位置要求改文使用这个错写法，而 `term_variant_present` 又禁止原文的其他写法。

**失败怎么办**：退出码 4（缺 `units.json`）回第 1 步。候选数百条时 `--max-terms` 只影响 `glossary_todo.md` 的
展示条数、不影响 `glossary_candidates.json` 全量；按 `score` 挑 10–40 条真正需要统一的写进 `glossary.json`，
用不到的不写——空行不是错误，但每条术语都多一次被误判的机会。写法冲突两侧各半时
`spelling_audit.findings[].majority` 为 `null`、`note` 写「无法判定」，此时由你指定一个写法写进 `variants`。

### 第 3 步：人工润色并落盘两个文件

整个流程唯一的创作环节，也是唯一需要手写文件的地方。

**读什么**：`$WORK/units.md`（或 `units.json`）——逐句原文 + `protected` token + `hedge_level` + `negators` +
`links`；`$WORK/glossary_todo.md` + `glossary_candidates.json`——候选术语与写法冲突；`$IN/task.md`——硬约束。

**写什么**：两个文件（格式见第 5 节）。`$WORK/glossary.json`——锁定术语（建议 10–40 行），一条术语一个最终
写法，在第 2 步之后、批量改稿之前先写定；`$WORK/polished.json`——逐句改文 + `type` + `reason`，**每个
`required` 单元都必须有一条**，分批写、每批落盘一次。

三条不可越界的规则：① **覆盖是硬要求**——每个 `required=true` 的单元都要有非空 `revised`，没改的句子也要写：
原文**逐字复制**进 `revised`、`type` 写 `no-change`、`reason` 写不动的理由；漏一句即 `coverage_missing`
（blocking）。② **`protected` 里的 token 原样保留**——数值、单位、引用编号、交叉引用的编号部分、公式、
DOI/URL/arXiv 号、p 值、符号逐字节复制；标签可以译（`Fig. 3` → `图 3` 的标签部分），数字不许变。
③ **限定强度只能照抄不能升级**——`may` / `might` / `suggest` / `is likely to` / 「尚不清楚」承载的是作者的
确定性水平，不是文风；删掉触发 `hedge_removed`（error），把 L1「尚不清楚」删干净是 `uncertainty_lost`
（blocking）。

**产物**：`$WORK/glossary.json`、`$WORK/polished.json`。

**失败怎么办**：这一步没有退出码，失败在第 4 步暴露。JSON 语法打错时 `verify.py` 会把整个文件当成不可解析，
报 `polished_missing` / `polished_bad_shape`（blocking）而不是逐行报错，所以写完立刻自检语法：

```bash
python3 -c "import json;d=json.load(open('/app/work/polished.json'));print(len(d.get('polished') or d.get('units') or d))"
```

### 第 4 步：verify.py 修复循环

```bash
python3 "$SKILL_DIR/scripts/verify.py" --work "$WORK"
python3 "$SKILL_DIR/scripts/verify.py" --work "$WORK" --strict   # warning 也算不通过
```

**读什么**：`$WORK/units.json` + `$WORK/polished.json`（+ 可选 `$WORK/glossary.json`）。

**写什么**：`$WORK/verify.json`——机器报告，含 `status`、`counts`（blocking/error/warning/human_review/info）、
`metrics`、`findings[]`（每条带 `code` / `pid` / `locator` / `original` / `revised` / `fix`）；`$WORK/verify_report.md`
——人读报告，含指标表、必须修清单、人工复核清单，这是修复循环的输入。

**判据只有一条：`counts.blocking == 0` 且 `counts.error == 0`。** 满足则 `status=success`；blocking 非 0 是
`failed`；仅 error 非 0 是 `partial`。warning 不阻塞交付但会拉低 `metrics`，建议清零（`--strict` 把 warning 也
判不通过，用于自查，不要拿它做交付判定）。循环写法：跑 verify → 退出码 0 则跳出、进第 5 步；非 0 则打开
`verify_report.md`，**只修 blocking 与 error**，按第 8 节顺序修（顺序影响效率，`coverage_missing` 会让整篇
指标全部失真）→ 修完回到第一步，每轮都重新落盘 `polished.json`。

**失败怎么办**（按退出码）：

| 退出码 | 含义 | 处置 |
|---|---|---|
| 0 | blocking=0 且 error=0 | 进第 5 步 |
| 1 | 无 blocking，但存在 error（或 `--strict` 下有 warning） | 按 `findings[].code` 逐条修，见第 10 节 |
| 2 | `units.json` 缺失或损坏，核验未开始 | 回第 1 步重跑 `extract.py`；不要手写 `units.json` |
| 3 | 存在 blocking（覆盖缺失、`polished.json` 缺失或形状错） | 先修覆盖与文件形状，这两类会让其余检查失去意义 |

### 第 5 步：assemble.py——按合同装配

```bash
python3 "$SKILL_DIR/scripts/assemble.py" --work "$WORK" --out "$OUT" --case "$IN/case.json"
```

**读什么**：`$WORK/units.json`、`polished.json`、`verify.json`、`glossary.json`，以及 `$IN/case.json`（取
`case_id` 与 `output_contract`）。

**写什么**：`$OUT` 下 12 个文件（示例档实测）——`result.json`（**唯一机器入口**：`case_id`、`status`、
`case_status`、`status_reason`、`polished_text`、`edits`、`terminology`、`hedge_changes`、`uncertainties`、
`verification`、`output_contract`、`stats`、`limits`）、`polished.md`、`polished.txt`、`edits.jsonl`（一行一句，
**含未改动句**）、`changes.md`、`terminology.csv`、`evidence.json`、`verification.json`、`verify_report.md`、
`glossary.json`、`result.md`、`artifacts_manifest.json`。

**`status` 由核验决定，不由乐观决定**，判定顺序固定：① 覆盖率 < 1.0 → `partial`（先报覆盖缺口，不管核验说了
什么）；② 有 `units.json` 但没跑 `verify.py` → `partial`（保真与限定守恒未经机器核验）；③ `blocking > 0` →
`failed`；④ `error > 0` → `partial`；⑤ 否则 `success`。`case_status` 与 `status` 同步（`complete` / `partial` /
`failed`）。`output_contract` 用「精确名 → 别名 → 整词模糊」三级映射；映射不上的写进 `unmapped_fields` 并把
`status` 从 `success` 降为 `partial`——宁可如实报缺，不要用假内容填合同。

**失败怎么办**：退出码 0 表示 `status` 为 `success` 或 `partial`、交付件已写出，检查 `status_reason` 决定是否再
迭代一轮；退出码 4 表示没有可用的 `units.json`（`status=failed`，仍会写出带 `case_id` 的 `result.json`），这是
**正常降级路径**，材料缺失/无文字层时就该走这里；退出码 5 表示覆盖完整但核验 blocking 未清零
（`status=failed`），回第 4 步，blocking 只能靠修不能靠重跑。一个容易误读的地方：**覆盖不完整时 `status` 是
`partial`、退出码是 0 而不是 5**——不要用退出码判断质量，看 `$OUT/result.json` 的 `status` 与
`verification.counts`。

## 5. 两个手写文件的完整格式契约

字段名必须逐字一致，来源只有两处：`scripts/verify.py` 的解析函数与 `scripts/assemble.py` 的装配函数。

### 5.1 `$WORK/glossary.json`

```json
{
  "schema": "academic-polish/glossary/v1",
  "target_language": "en",
  "terms": [
    {"term": "dataset", "final": "dataset", "variants": ["data set"], "locked": true,
     "note": "原文 data set 2 处、dataset 2 处，统一为 dataset"},
    {"term": "gain scheduling", "final": "gain scheduling", "locked": true}
  ]
}
```

| 字段 | 必填 | 语义 |
|---|---|---|
| `schema` | 建议 | `academic-polish/glossary/v1`；缺失不影响核验，保留便于追溯 |
| `target_language` | 建议 | `en` 或 `zh`，跟随正文主语言 |
| `terms[].term` | 是 | **原文里的形态**（英文侧），用它统计原文出现次数 |
| `terms[].final` | 是 | **改文里必须使用的唯一写法**；缺省时依次回退到 `zh`、`term` |
| `terms[].variants` | 否 | 禁止在改文里出现的其他写法；命中即 `term_variant_present`（error） |
| `terms[].locked` | 否 | 默认 `true`；只有 `locked` 为真的行参与检查 |
| `terms[].note` | 否 | 给复核者的说明，不参与机器判定 |

两条机器判据决定了怎么写：改文出现任一 `variants` 写法 → `term_variant_present`（error）；`final` 在改文中
出现次数**少于** `term` 在原文中的出现次数 → `term_missing`（error），说明术语被换掉或漏译。推论：`variants`
是黑名单不是参考列表，「本来就可能合法出现的近义表达」不要填。人名、机构名、仪器型号、软件名保留原文，
不译也不锁。

### 5.2 `$WORK/polished.json`

`verify.py` 与 `assemble.py` 共用同一个解析函数，**三种形状都收**，任选一种，同一文件内不要混用。

**形状 A（推荐，可读性最好）**：

```json
{
  "polished": [
    {"pid": "U0003", "revised": "Fixed-gain controllers are known to lose accuracy near the eclipse boundary.",
     "type": "grammar", "reason": "be known to 后接动词原形；loses 改为 lose"},
    {"pid": "U0004", "revised": "Low-thrust transfers require long burn arcs.",
     "type": "no-change", "reason": "原句无硬错误，按最小编辑原则不动"}
  ]
}
```

**形状 B（按 pid 索引）**：

```json
{"units": {
  "U0003": {"revised": "Fixed-gain controllers are known to lose accuracy near the eclipse boundary.",
            "type": "grammar", "reason": "be known to 后接动词原形"},
  "U0004": {"revised": "Low-thrust transfers require long burn arcs.", "type": "no-change", "reason": "不动"}}}
```

**形状 C（扁平，最省字符）**：

```json
{
  "U0003": "Fixed-gain controllers are known to lose accuracy near the eclipse boundary.",
  "U0004": {"revised": "Low-thrust transfers require long burn arcs.", "type": "no-change", "reason": "不动"}
}
```

| 字段 | 必填 | 语义 |
|---|---|---|
| `pid` | 是 | 必须来自 `units.json`，形如 `U0003`；不存在即 `polished_unknown_pid`（error），重复即 `polished_duplicate_pid`（error） |
| `revised` | 是 | 改文，也可写 `text`；空串等于没写，计入 `coverage_missing` |
| `type` | 改过则必填 | 受控词表，见下；缺失即 `type_missing`（error），越界即 `bad_type`（error） |
| `reason` | 改过则必填 | 一句话说明改了什么、为什么；缺失即 `reason_missing`（error） |
| `also` | 否 | 次要类型数组（一条记录只有一个主类型） |
| `original` | 否 | 若写，必须与 `units.json` 的原文**逐字一致**，否则 `original_mismatch`（error）；不确定就别写 |
| `notes` | 否 | 自由备注，不参与判定 |

`type` 的受控词表来自 `resources/change_types.json`，共 8 个码，不在表里的写法会被判 `bad_type`：

| 码 | 用途 |
|---|---|
| `grammar` | 语法/句法规则性错误：一致性、时态、冠词、介词、单复数、悬垂修饰、句子边界 |
| `usage` | 语法没错但用词错、搭配错、词性错、冗余 |
| `register` | 语法没问题但语域不对：口语化、宣传腔、绝对化断言、人称/语态与文体不符 |
| `terminology` | 术语统一、译名统一 |
| `clarity` | 歧义、指代不清、信息顺序造成的难读 |
| `cohesion` | 句间衔接、连接词、段落内逻辑流的修补 |
| `format` | 纯格式：标点、大小写、单位写法、空白 |
| `no-change` | 读过并**有意不动**的句子；它也要带 `reason`——「没动」同样是一个决定 |

两条来自实测的推论：`format` 类改动**碰到数字时**，`reason` 必须写明「仅格式，未改数值」，否则复核者无法区分
「改了格式」和「改了数」；标成 `grammar` / `usage` / `format`（局部修错）但改动幅度很大时，会额外报
`type_mismatch`（warning）——标签说是修错、差异说是重写，要么换标签、要么把改动收小。

## 6. 分批协议（batched editing protocol）

**每批处理 8–12 个 `required` 单元。** 少于 8 个浪费请求数；多于 12 个容易在单次响应里被上下文挤掉后半段
（单响应 16384 token 含推理，把整篇 `units.md` 塞进去会直接吃掉预算）。

**每批的输入携带**：① **本批 8–12 个单元**——`pid`、原文、`protected` token、`hedge_level`、`negators`、
`links`、`locator`，都在 `units.md` 里，按 `pid` 截取即可，不要每次全量读；② **当前 `glossary.json` 全文**——
保证本批所有句子用同一套最终写法，这是批与批之间唯一必须重复携带的东西；③ **上一批最后一句已定改文**——
只用来对齐术语、连接词与语气，**不要再改它**，跨批衔接断裂（上一批收尾用 `Therefore`、下一批开头又用
`Thus`）是分批编辑最常见的质量损失；④ **`$IN/task.md` 的硬约束**——一次读完记住，不必每批重读全文。

**每批的处理顺序**：批内按 `pid` 顺序处理，保证 `locator` 单调、便于事后核对；**跨批按优先级推进**：

| 优先级 | 单元 | 判据 | 理由 |
|---|---|---|---|
| 1 | 标题与摘要 | `kind=heading` 且 `para_index<=2`；或 `section` 含 `abstract` / `摘要` | 第一眼看到的部分，术语首次锁定也在这里定调 |
| 2 | 正文 | `kind=body` | 覆盖率主体，`required` 的大头 |
| 3 | 图注、表头 | `kind=caption` | 单独成句、措辞固定，改起来快但容易被漏 |
| 4 | 脚注、参考文献 | 参考文献区单元 `required=false` | 不计覆盖率，时间有余才做 |

注意：`units.json` **没有 `priority` 字段**。上面的优先级由 `kind`、`section`、`para_index`、`required` 推出，
不要去找不存在的字段。

**每批的落盘方式**：每批写完**立刻**落到批次文件，最后合并成 `polished.json`。这样任何时刻被打断，手上都有
一份能直接跑 `verify.py` 的中间稿。

```bash
# 每批写一个扁平文件：/app/work/batches/b01.json、b02.json ……；合并成 units 形状
python3 - <<'PY'
import json, glob
out = {}
for fp in sorted(glob.glob('/app/work/batches/b*.json')):
    out.update(json.load(open(fp, encoding='utf-8')))
json.dump({"units": out}, open('/app/work/polished.json', 'w', encoding='utf-8'),
          ensure_ascii=False, indent=1)
print(len(out))
PY
```

合并后跑一次 `verify.py`。文档量大时不必每批都核验：每 2–3 批核验一次，或每完成一个优先级层核验一次，
把请求数留给改稿本身。

## 7. 时间与预算分配

预算是三个约束：**64 次模型请求 / 900 秒总时长 / 单次响应 16384 token（含推理）**。按 `900 / 64` 算，平均
每次请求只有约 14 秒额度；而第 3 节实测显示五个脚本加起来不到 1.4 秒。**时间几乎全部花在模型改稿上，脚本
开销可以忽略，不要为省脚本时间做任何优化。**

| 用途 | 占比 | 说明 |
|---|---|---|
| 正文改稿 | 70% | 按第 6 节分批推进，覆盖所有 `required` 单元 |
| 修复循环 | 20% | 跑 `verify.py`、读 `verify_report.md`、按优先级修 error/blocking |
| 兜底 | 10% | 补覆盖缺口、跑 `assemble.py`、写 `status_reason`、处理降级路径 |

请求数的粗略切分：`selftest` 1 次 + `extract` 1 次 + `glossary` 1 次 + `verify` 2–4 次 + `assemble` 1–2 次，脚本
回合约 6–9 次，剩下约 55 次给改稿与修复。按每批 10 句算可覆盖 500 句以上——请求数对普通稿件不是瓶颈，
**900 秒总时长才是**，不要用「多跑几轮核验」换安全感。

**先落盘一版 partial，再迭代——不要攒到最后。** 理由不是悲观，是三个具体失败模式：① 预算按总量计不按进度
计，攒到最后一次性写 `polished.json` 时被打断，`/app/output` 里什么都没有；② `coverage_missing` 会掩盖其他
问题，覆盖率不到 100% 时指标没有解释力；③ `assemble.py` 对不完整输入是宽容的，覆盖不全时仍写出全套交付件、
`status=partial`、`status_reason` 写明缺了哪些 pid——**先落盘一版的成本几乎为零**，收益是任何时刻都有可交付物。

具体做法：第 3 批结束时（约 24–36 句）就跑一次 `verify.py` + `assemble.py`，确认链路通、`result.json` 能生成；
之后每 2–3 批覆盖一次 `polished.json`；进入最后 10% 预算时**停止开新句**，把余额全部用于补齐 `required` 覆盖
→ 修 blocking → 修 error → 跑最终 `assemble.py`。

## 8. 修复循环优先级

`findings` 已按 `blocking > error > warning > human_review > info` 排序，但**同级之内**仍需按下面顺序修，
因为修复成本与连带影响差别很大：

| 顺序 | 类别 | 典型 `code` | 为什么排这里 |
|---|---|---|---|
| 1 | 覆盖缺失 | `coverage_missing`、`polished_missing`、`polished_bad_shape`、`polished_unknown_pid`、`polished_duplicate_pid` | blocking；`coverage_rate` 权重 0.30，是 `overall` 最大一项，且它失真时其他指标都不可解释 |
| 2 | 术语违规 | `term_variant_present`、`term_missing` | error；修法机械（全篇替换/补回），一次改完全篇生效、连带风险低；权重 0.10 |
| 3 | 受保护 token | `number_missing`、`number_fabricated`、`citation_missing`、`citation_added`、`xref_missing`、`xref_added`、`formula_missing` | error；数值/引用/交叉引用是**不可协商**的事实层，合计权重 0.35，一处丢失整份改稿即不可用 |
| 4 | 限定与否定 | `hedge_removed`、`uncertainty_lost`、`claim_strengthened`、`absolutizer_added`、`negation_lost` | `uncertainty_lost` 是 blocking，其余多为 error；`hedge_preservation_rate` 权重 0.15；往往需回退整句，成本更高 |
| 5 | 改写幅度 | `rewrite_not_edit`、`major_rewrite`、`length_out_of_range` | error/warning；本身是「改太多」的信号，修法是把句子**收回去**，会牵动前面已通过的检查 |
| 6 | 其余 warning | `type_mismatch`、`no_edits_made`、`nochange_record_missing`、`register_*`、`claim_weakened`、`negation_added` | 不影响 `status`，但影响 `metrics` 与可复核性，用剩余预算清理 |

`metrics.overall` 的权重构成（来自 `verify.py`，合计 1.00）：`coverage_rate` 0.30、`number_preservation_rate`
0.15、`hedge_preservation_rate` 0.15、`citation_preservation_rate` 0.10、`xref_preservation_rate` 0.10、
`term_consistency_rate` 0.10、`negation_preservation_rate` 0.05、`edit_record_completeness` 0.05。

两个容易误判的顺序问题：**不要先清 warning**——`type_mismatch` 这类 warning 常常是「这句本来就不该改这么多」
的提示，先修 error 时顺手就消掉了，先清 warning 会白跑一轮；**`human_review` 类不要当 error 修**——
`polarity_flip_suspected` / `direction_flip_suspected` / `negation_scope_reduced` 是「机器看不懂，请人确认」的
信号，脚本刻意不判对错，照着提示硬改会把正确句子改错；正确做法是回原文确认方向，确认无误后保留原样，并在
该句 `reason` 里写「已确认方向未反」。

## 9. 失败与降级处置表

总原则：**任何失败都要落成一份带 `case_id` 的 `result.json`，不要交空目录。** 完全没有 `units.json` 时
`assemble.py` 仍会写出 `status=failed` 的 `result.json` 与 `result.md`、退出码 4——这是设计好的降级路径。

| 情形 | 可观测信号 | 处置 | 最终形态 |
|---|---|---|---|
| 无材料 | `extract.py` 退出码 4，`reason=no_material` / `material_missing` | 不要编正文；直接跑 `assemble.py` 产出 `failed` 结果，在 `status_reason` 说明输入为空 | `failed`，退出码 4 |
| PDF 无文字层 | 退出码 5，`reason=no_text`，`warnings[].kind=no_text_layer` | 先看是否有同名 `.md` / `.tex` / `.docx` 可用 `--text` 指定；没有就如实报失败，不要 OCR 猜文字 | `failed`，`uncertainties` 写明无文字层 |
| docx 损坏 | `warnings[].kind=docx_unparsed` | 该文件被跳过、其余材料继续；全部失败则退出码 5 | 部分成功时 `partial`，`warnings` 落进 `uncertainties` |
| 编码混乱 | `materials[].encoding` 为 `gb18030` / `big5` / `cp1252` / `latin-1` | 解码按 `utf-8-sig → utf-8 → gb18030 → big5 → cp1252 → latin-1` 降级，`latin-1` 是最后的替换解码，可能出现替换字符 | 疑似乱码处**不要润色**（宁可漏改），在 `uncertainties` 说明哪些段落编码可疑 |
| 输出契约字段看不懂 | `assemble.py` 退出码 0 但 `output_contract.unmapped_fields` 非空、`status=partial` | 不要用假内容填合同；能映射的补映射，确实没有的信息保持未映射并写进 `status_reason` | `partial`，如实报缺 |
| 时间不够 | 预算余量不足，还有 `required` 未落盘 | 停止开新句，余额全部用于补 coverage 与修 blocking，然后跑 `assemble.py` | `partial`，`status_reason` 自动列出未处理的 pid |
| 语言混杂 | `units.json` 的 `language` 为 `bilingual`，逐句 `language` 有 `zh` 有 `en` | 按句判断，不做「统一语言」；本 Skill 不是翻译器，中英混排按原语言各自润色，术语表 `target_language` 跟随主语言 | 正常交付，`language=bilingual` 记在 `result.json` |

## 10. 常见错误与排查

`code` 都来自 `verify.py` 的 `findings[].code`。先看 `pid` 与 `locator`，再回 `units.json` 看该句原文与
`protected` token 列表。

| `code` | 原因 | 修法 |
|---|---|---|
| `coverage_missing`（blocking） | ① `required` 单元的 pid 没出现在 `polished.json` 里，最常见是漏了「没改的句子」；② pid 拼错（同时出现 `polished_unknown_pid`）；③ `revised` 是空串或纯空白；④ JSON 语法错误导致整个文件解析失败（表现为 `polished_missing` / `polished_bad_shape`，同属 blocking） | `findings[].detail` 列出前 12 个缺失 pid（`…` 表示还有更多）；把原文逐字复制进 `revised`、`type` 写 `no-change`，补完立刻跑 JSON 语法自检 |
| `original_mismatch`（error） | 记录里的 `original` 与 `units.json` 原文不是逐字一致：凭记忆重打、引号/破折号被换成别的字符、复制时带多余空白（判定是归一空白后全等，会抓出非空白差异） | 最省事是**删掉 `original` 字段**（它可选，核验用的是 `units.json` 的原文）；确实要留就从 `units.json` 复制，不要手打 |
| `rewrite_not_edit`（error） | `revised` 与原文相似度低于 0.30（`SIM_HARD_REWRITE`）：两短句合一或一句拆二、调换从句顺序、主动改被动并重排成分、用同义长句整体替换。这是设计判断不是误报——整句重写是限定词与否定辖域消失的主要来源 | 把句子收回原文骨架，只留真正必要的 1–2 处局部修改，使相似度回到 0.60 以上；确需大改就在 `reason` 里说清必要性，并接受它成为 `major_rewrite`（warning，0.30–0.60）而不是 error |
| `term_variant_present` / `term_missing`（error） | 锁定术语没有全篇落实：前者是改文出现 `variants` 里的写法，后者是 `final` 在改文出现次数少于 `term` 在原文的次数（通常是漏译一处或被换成同义词） | 前者全篇替换成 `final`，后者把 `final` 补回去；若某处语义上确实不该统一（原文刻意区分了两个概念），**从术语表删掉这一行或拆成两条**，而不是留着它一直报错 |
| `number_missing` / `citation_missing` / `xref_missing` / `formula_missing`（error） | 受保护 token 在改文里消失。四个常见来源：改单位写法（`mM` → `mmol/L` 已算改数值）、把 `(Zhang et al., 2020)` 改写成「Zhang 等的研究」、把 `Fig. 3` 译成「图 3」时把编号也改了（标签可译、编号不可变）、公式行内改写漏了上下标 | 原样写回（`findings[].evidence` 有 `token` 与归一后的 `norm`）；若确是原文单位笔误，`reason` 写明「仅格式，未改数值」，该 case 的 `status` 应为 `partial` 待确认 |
| `hedge_removed`（error）/ `uncertainty_lost`（blocking） | 限定强度被削掉。5 级序数量表：5 `strong_assertion`（prove / demonstrate / always / 证明 / 必然）、4 `strong_report`（show / indicate / 表明）、3 `moderate_inference`（suggest / imply / 提示）、2 `weak_modal`（may / might / could / 可能）、1 `explicit_uncertainty`（尚不清楚 / 有待验证 / it remains unclear） | 把原限定词写回去：原文任何 ≤4 级标记在改文完全消失即 error，原文 1 级「显式不确定」在改文消失即 blocking；这一条不能靠改 `reason` 绕过（`reason` 只解释改动，不改变判定） |
| `type_missing` / `reason_missing` / `bad_type`（error） | 改了句子但没声明类型或理由，或 `type` 不在 8 个受控码里（`"polish"`、`"rewrite"`、`"minimal_edit"`、`"content"` 都不在表里） | 补 `type` 与一句话 `reason`；未改动的句子不需要（但建议写 `no-change` + 理由，规则 T2） |
| `polished_missing` / `polished_bad_shape` / `polished_unknown_pid` / `polished_duplicate_pid` | 文件不存在或不是合法 JSON；顶层既不是对象也不是数组（误存成 `.jsonl`、顶层是字符串）；pid 不在 `units.json` 里；同一 pid 出现多次 | 查路径是否为 `$WORK/polished.json` 并过一遍语法；用第 5.2 节三种形状之一重写顶层；从 `units.md` 复制真实 pid，不要自己编号；去重保留最后确认的那条。扁平形状里 `schema` / `version` / `target_language` / `instructions` / `generated_at` / `case_id` / `notes` / `meta` 会被当元数据跳过，**不要用这些词当 pid** |
| `type_mismatch`（warning） | 标成 `grammar` / `usage` / `format`（局部修错）但相似度低于 0.75，标签说是修错差异说是重写；反向情形是句子没改却标了非 `no-change` 的类型 | 把改动收小（推荐，回到最小编辑），或换成 `clarity` / `cohesion` 这类允许结构性调整的类型；没改的句子一律 `no-change` |
| `no_edits_made`（warning） | `stats.changed == 0`。这不是错误：原文确实没有硬错误时，不改就是正确结果 | 回读原文确认是否真的漏改；确认无错可改就保留原样，并在 `result.json` 的 `status_reason` / `uncertainties` 里说明判断依据。**不要为了「显得改过」制造无意义的同义替换**——那会立刻引入 `rewrite_not_edit` 与 `type_mismatch` |
| `verify.py` 退出码 2（无 finding） | `units.json` 缺失或损坏，核验根本没开始（`verify.json` 的 `status=failed`，`reason` 写明路径） | 回第 1 步重跑 `extract.py`；不要手写或修补 `units.json`——`pid`、`protected`、`hedge_level` 都是抽取时算出来的，手补的字段不可信 |

**交付前最后三项检查**：

```bash
python3 -c "import json;r=json.load(open('/app/output/result.json'));print(r['status'],r['case_status'],r['output_contract']['satisfied'])"
python3 -c "import json;v=json.load(open('/app/output/verification.json'));print(v['counts'])"
python3 -c "import json;m=json.load(open('/app/output/artifacts_manifest.json'));print(len(m['artifacts']))"
```

要看到的是：`counts.blocking == 0`、`counts.error == 0`、`status` 与 `case_status` 自洽、`artifacts` 为 12 个文件。
若 `status=partial`，`status_reason` 必须说明原因——一份**解释清楚的 partial** 比一份来路不明的 `success` 更有用，
也更符合本 Skill「宁可如实报缺，不要用假内容填合同」的设计。
