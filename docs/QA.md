# QA 参考：核验判据、指标口径与分诊手册

本文件描述 `scripts/verify.py` 的**实际**行为。判据、阈值、权重、分支顺序均从代码与 `resources/`
抄录并逐条核对；资源文件里的文字描述与代码不一致处，以代码为准并单独标注。目标读者是第三方复核者：
读完应能对一次给定改动预测核验器会说什么，并能对一条 finding 直接分诊。

- 核验引擎 `scripts/verify.py`；抽取/归一/词表实现 `scripts/polishlib.py`
- 词表 `resources/`：`protected_patterns.json`、`hedge_ladder.json`、`negation_lexicon.json`、
  `claim_links.json`、`register_profiles.json`、`change_types.json`、`terminology_seed.json`
- 术语候选与写法体检 `scripts/glossary.py`；装配 `scripts/assemble.py`；自测 `scripts/selftest.py`
- 示例固件 `examples/sample_source.md`、`examples/polished.example.json`、`examples/glossary.example.json`

§1 决定"这条要不要改"，§2 查"这条是什么、怎么改"，§3 查"指标为什么是这个数"，§4–§6 是三个最易
误判的子系统，§8 用来排除假阳性，§9 说明自测能证明到哪一步。

## 0. 一页速查

```
python scripts/verify.py --work <work>            # 主通道
python scripts/verify.py --work <work> --strict   # warning 也算不通过
```

输入 `<work>/units.json`（必需）、`<work>/polished.json`（必需）、`<work>/glossary.json`（可选）；
输出 `<work>/verify.json`、`<work>/verify_report.md` 与 stdout 一行 JSON 摘要；路径可用
`--units/--polished/--glossary/--out` 覆盖。

| status / 退出码 | 条件 |
|---|---|
| `success` / 0 | 无 blocking 且无 error（`--strict` 时还需无 warning） |
| `partial` / 1 | 有 error；或 `--strict` 下仅有 warning；或两者并存 |
| `failed` / 3 | 存在 blocking（必须修，不允许交付 success） |
| `failed` / 2 | `units.json` 缺失或损坏，核验未开始（仍会写 `verify.json` 与 `verify_report.md`） |

`human_review` 与 `info` 不影响 status，也不影响退出码。

## 1. 五个级别与门槛

级别元组定义在 `scripts/verify.py`（`LEVELS`），顺序即 `findings` 的排序键与 `verify_report.md` 的
分节顺序：`blocking → error → warning → human_review → info`。

| 级别 | 含义 | 典型来源 | 对 status | 对退出码 |
|---|---|---|---|---|
| `blocking` | 核验无法成立，或语义已被破坏到不可辩解 | 输入缺失/形状错、必修单元漏做、L1 不确定性消失 | `failed` | 3 |
| `error` | 确定的语义改动或记录缺陷 | 数值/引用/公式/否定/因果/术语/记录类 | `partial` | 1 |
| `warning` | 需人工确认的改动信号，不等于"错" | 改写幅度、长度比、新增否定、因果降级、语域、未改留痕 | 仅 `--strict` | 仅 `--strict` |
| `human_review` | 机器判不了，必须人读 | 否定辖域缩减、极性动词互换、增减方向净转移 | 无 | 无 |
| `info` | 声明保留位 | **当前没有任何检查会产生 info** | 无 | 无 |

关于 `info`：`LEVELS` 里有它，`Findings.counts()` 也会输出 `"info": 0`，但 `verify.py` 全文除定义处
没有第二处使用，`findings` 里不会出现 `level=info`。第三方不应假设存在 info 通道。

**谁决定 status**：只有 `counts`（各 level 条数）决定，不看 `metrics`，`overall` 不参与判定。顺序取最严：
`blocking > 0` → `failed`；否则 `error > 0` → `partial`；否则 `--strict` 且 `warning > 0` → `partial`；
否则 `success`。退出码独立计算：有 blocking 就返回 3（即使同时有 error）；否则
`ok = blocking==0 and error==0`（`--strict` 再叠加 `warning==0`），真为 0，假为 1。

## 2. 逐项检查表

findings 字段：`code`、`level`、`pid`、`locator`、`detail`、`original`、`revised`、`evidence`、`fix`
（后四项可为 `null`；`fix` 只在少数检查里写）。`pid=None` 表示跨句/全局检查（术语、覆盖、流程提示、
输入完整性），排序按空串处理，因此在同一级别里排最前。

规模：共 **44 个不同 code**，由 **38 处 `F.add(...)` 调用**产生——`f"polished_{kind}"` 一处产出 5 个
code，`f"register_{kind}"` 一处产出 4 个，其余 36 处各产一个（`type_mismatch` 出现两次）。

### 2.1 输入完整性（`polished.json` 解析）

- **`polished_missing`** `blocking` · 判据：`P.read_json` 返回 `None`，即文件不存在、JSON 解析失败、
  UTF-8 解码失败三者不可区分。修：修好路径或 JSON，空文件同样是解析失败。
  ↳ 误报/漏报：内容是字面量 `null` 也报这条；`units.json` 损坏时不会走到这里（退出码 2）。
- **`polished_bad_shape`** `blocking` · 判据：顶层解析成功但**不是对象**（数组、字符串、数字）。
  修：改为 `{"polished": […]}`、`{"units": {…}}` 或扁平 `{"U0001": "…"}` 三种写法之一。
  ↳ 误报/漏报：空对象 `{}` 不走这条（走扁平分支，随后由 `coverage_missing` 报）；
  `{"polished": {…}}` 误写成对象而非数组也不走这条，而会把 `polished` 当 pid 报 `polished_unknown_pid`。
- **`polished_bad_row`** `error` · 判据：列表写法中某元素不是对象，或 `pid` 为假值（缺失、`""`、`0`），
  该行被跳过。修：补真实 `pid`。
  ↳ 误报/漏报：被跳过的行不产生任何逐句检查，只留这一条记录，容易误以为"这行核验通过"。
- **`polished_duplicate_pid`** `error` · 判据：**只在列表写法**下统计，同一 `pid` 出现超过一次。
  修：每句一条记录。
  ↳ 误报/漏报：重复行不比较内容，后者静默覆盖前者（`put()` 覆盖字典键）；字典/扁平写法不查重。
- **`polished_unknown_pid`** `error` · 判据：记录 `pid` 不在 `units.json`。修：回填真实 pid。
  ↳ 误报/漏报：该行仍进入 `rev` 映射但不参与任何逐句检查，其中的数值与限定词改动都不会被发现。

### 2.2 覆盖

- **`coverage_missing`** `blocking` · 判据：`required=True` 的单元对应改文为空或纯空白。`required`
  由 `polishlib.build_units` 定义：段落类别 ∈ `body/caption/heading` 且不在参考文献节内；`detail`
  只列前 12 个 pid。修：补全；时间不够时标 `partial` 并说明范围。
  ↳ 误报/漏报：**故意删句**也算缺失（润色不允许用删句消除问题）；标 partial 不会让 status 变 success。

### 2.3 数值、引用、交叉引用、公式

- **`number_missing`** `error` · 判据：`Counter(原文 norm) - Counter(改文 norm)` 非空且 `norm` 非空；
  每个缺失的归一形报一条，`detail` 带原始写法。修：数值连单位原样写回；改格式时在 `reason` 写
  「仅格式，未改数值」。
  ↳ 误报/漏报：见 §4、§8——化学式/编号（`CO2`、`p53`、`Phase 2`、`COVID-19`）、`×` 与 `x`、
  en-dash 负号、全角 `％` 都会假阳性；单位换算会同时报 missing 与 fabricated。
- **`number_fabricated`** `error` · 判据：`Counter(改文) - Counter(原文)` 非空。修：删除该数值；
  若来自别处，写进 `uncertainties` 说明来源。
  ↳ 误报/漏报：中文数字改阿拉伯数字（"三项"→"3 项"）、单位换算、编号补全都会触发。
- **`citation_missing`** `error` · 判据：`norm_citation`（去空白、转小写、`–`/`—`→`-`）归一后原文
  计数更多。修：引用编号不得改。↳ 误报/漏报：`(Smith et al., 2020)` 与 `(Smith et al. 2020)` 的逗号
  差异、`[12,13]` 与 `[12-13]` 都判不等；作者名大小写差异不报。
- **`citation_added`** `error` · 判据：改文出现原文没有的引用归一形。修：删除新增引用。
  ↳ 误报/漏报：`[12]` 补写成 `[12,14]` 会报新增。
- **`xref_missing`** `error` · 判据：按 `num`（raw 中**最后一个**数字串，含 `3–5` 这类范围）比较
  图表/公式/章节指向，原文多于改文。修：**标签可译，编号不可变**（`Fig. 3`→`图 3` 通过）。
  ↳ 误报/漏报：`Figure 3 and 4` 只提取到 `3`，改文写成 `Figure 3 and Figure 4` 就会报 `xref_added`。
- **`xref_added`** `error` · 判据：改文出现原文没有的指向编号。修：删掉或还原编号。
  ↳ 误报/漏报：把裸数字补成 `Table 4` 这类完整写法也会报。
- **`formula_missing`** `error` · 判据：`extract_formulas` 的 `norm`（去掉所有空白后的原文）计数减少。
  修：公式片段逐字保留（行内 `$…$`、`\(…\)`、`\[…\]`、`\begin{}…\end{}`）。
  ↳ 误报/漏报：`$x$` 改写成 `\(x\)` 会被当成旧公式消失；公式内空白改动被归一忽略（有意为之）。
- **`formula_added`** `warning` · 判据：改文出现原文没有的公式 `norm`。修：确认是否真需新增公式。
  ↳ 误报/漏报：切句把一条公式切成两半时，两侧的不完整 `norm` 都与原文不同，会同时报 missing 与 added。

### 2.4 限定强度（`check_strength`）

- **`uncertainty_lost`** `blocking` · 判据：原文命中 L1（`remains unclear/unknown/preliminary/尚不清楚/
  有待研究…`）且改文无任何 L1。命中后**立即返回**，该句不再检查其它强度项。修：保留不确定表述，
  或移进 `uncertainties` 并说明。
  ↳ 误报/漏报：`preliminary`、`unknown`、`uncertain`、`初步`、`未知` 作定语时并不表示结论未定
  （`an unknown parameter`、`preliminary experiments`、`未知参数`），这是最高发的 blocking 假阳性。
- **`hedge_removed`** `error` · 判据：改文最强等级为 0（一个限定词都没有）。因 L1 分支先行返回，
  实际只在原文最强 ≥ L2 时触发。修：写回情态/程度限制。
  ↳ 误报/漏报：`may` 译成 `可以`（不在中文 L2 表）会报，译成 `可能` 通过；裸 `appear(s)` 不算限定词。
- **`claim_strengthened`** 级别动态 · 判据：改文最强 > 原文最强；`delta ≥ 2` **或**未登记 → `error`，
  `delta == 1` 且已登记 → `warning`。"已登记"三种认法：`type ∈ {hedge, strength, claim_strength}`、
  `also` 含这三个值之一、`notes` 任一条含 `hedge` 或 `强度`。修：退回原强度或按上述方式登记。
  ↳ 误报/漏报：`suggest`(L3)→`表明`(L4) 未登记时只是 warning，别按 error 处理。**漏报**：原文
  最强等级为 0 时整个 `check_strength` 提前返回，"原文毫无限定词的句子被加强"永远不报。
- **`claim_weakened`** `warning` · 判据：改文最强 < 原文最强。修：确认是否只是为忠实翻译而弱化；
  静默削弱同样是语义改动，要在记录里说明。↳ 误报/漏报：`表明`→`提示` 即 -1，属真实语义变化。
- **`hedge_marker_lost`** `warning` · 判据：对每个 `lvl < src_lvl` 的等级，原文有该级命中而改文没有。
  例：`may … and suggests` 改成只剩 `suggests`，最强度没变但 L2 整体消失。修：补回该级情态或登记。
  ↳ 误报/漏报：只在 `src_lvl > 0` 且未被前两条分支提前返回时执行；每个低等级各报一条。
- **`absolutizer_added`** `error` · 判据：改文命中 `hedge_ladder.json` 的 `absolutizers`，且该词不在
  原文的 `absolutizers` 列表里。修：删除绝对化表述。↳ 误报/漏报：`not always` 的 `always`、
  `完全随机` 的 `完全` 会被判绝对化；**漏报**：原文无任何限定词时提前返回，查不到（与 R5 有差距，见 §5）。

### 2.5 否定与极性

- **`negation_lost`** `error` · 判据：原文否定标记非空且改文为空。修：写回否定（`did not improve`
  不得变成 `improved`）。↳ 误报/漏报：`no longer`（排除表只覆盖 `no longer limited`）会被 `no` 命中；
  真丢失时也可能被中文子串标记掩盖而**漏报**——`不同`、`未来`、`无论`、`非常` 都含否定字。
- **`negation_added`** `warning` · 判据：原文无否定标记而改文有。修：确认新增否定是否有原文依据；
  新增否定等于新增主张。↳ 误报/漏报：译文引入 `不同`(`不`)、`未来`(`未`)、`非常`(`非`)、`无论`(`无`) 即触发。
- **`negation_scope_reduced`** `human_review` · 判据：两侧都非空且 `len(改文) * 2 < len(原文)`
  （严格小于，即减少超过一半）。修：人读确认辖域没被缩小。
  ↳ 误报/漏报：合并同义否定（`did not differ and was not higher`→`无显著差异`）会触发；机器不判辖域。
- **`polarity_flip_suspected`** `human_review` · 判据：`negation_lexicon.json` 某一对极性动词
  （`increase/decrease`、`improve/worsen`、`higher/lower`…）在原文只出现一侧、改文只出现另一侧。
  修：人读；若非有意即结论反转。↳ 误报/漏报：每句最多一条（命中第一对后 `break`）；两侧都出现时不报。

### 2.6 相关、因果、条件、方向

- **`correlation_to_causation`** `error` · 判据：原文有相关标记且**没有**因果标记，改文出现因果标记。
  修：退回相关表述或删掉因果连接词。
  ↳ 误报/漏报：往带"相关"的句子里插入 `therefore/thus/因此/从而` 即触发（C5 的设计意图）；
  **漏报**：原文同时含因果词（哪怕只是 `because`）时完全不检查。
- **`causation_downgraded`** `warning` · 判据：原文有因果标记，改文无因果标记且有相关标记。
  修：确认是否为有依据的修正；是则登记。↳ 误报/漏报：`导致`→`与…有关` 会报。
- **`conditional_removed`** `error` · 判据：原文有条件标记、改文没有。修：写回条件限定。
  ↳ 误报/漏报：条件词表含裸 `provided`、`at least`、`up to`、`no more than`，所以
  `the data provided by the sensor`（`provided` 作后置定语）会被判"条件"，去掉后报假阳性；
  `at least 3`→`3` 才是真问题。
- **`direction_flip_suspected`** `human_review` · 判据：`up = |原文 increase| - |改文 increase|`，
  `down = |原文 decrease| - |改文 decrease|`；`(up>0 且 down<0)` 或 `(down>0 且 up<0)`。
  修：人读确认比较对象与方向。↳ 误报/漏报：机器不判比较对象；换用不在表内的近义词会漏报。

### 2.7 语域（级别固定 `warning`，词表硬编码在 `polishlib.Lexicons.__init__`）

- **`register_informal`** · 判据：改文命中口语词表且该词不在原文命中列表里（`really/very/just/simply/`
  `basically/actually/of course/` 缩写形式，`极其/非常/十分/特别/很多` 等）。修：换中性表述或量化。
  ↳ 误报/漏报：`just over 5%`（"刚好超过"）被判口语化；`of course` 同时命中 `informal` 与
  `editorializing`，一次改动可能报两条。
- **`register_promotional`** · 判据：改文引入宣传词（`novel/groundbreaking/remarkable/perfect/首创/`
  `突破性/填补空白/国际领先…`）。修：改成可核验陈述（量化差值、对比基线）。
  ↳ 误报/漏报：`novel method`（新颖方法）在学术写作中常用，仍是高频假阳性。
- **`register_editorializing`** · 判据：改文引入主观断言词（`obviously/clearly/undoubtedly/显然/众所周知/`
  `毋庸置疑…`）。修：改为有证据支撑的表述。↳ 误报/漏报：`clearly separated peaks` 的描述性用法会被判。
- **`register_person`** · 判据：改文引入第一人称/作者指称（`i think/we believe/in my opinion/笔者认为/`
  `本文认为`）。修：按目标文体改为无人称表述。
  ↳ 误报/漏报：中文用"本文认为"翻译 `the present study argues` 必触发；期刊论文允许 `we`，但表里含
  `we believe`，因此也会被判。

### 2.8 修改记录与改写幅度

- **`bad_type`** `error` · 判据：`type` 非空且不在 `change_types.json` 的 `types[].code` 集合
  （`grammar/usage/register/terminology/clarity/cohesion/format/no-change`）。**未改动的句子也检查**。
  修：改用受控 code。↳ 误报/漏报：写成 `no_change`（下划线）不是合法 code，会报 `bad_type`。
- **`type_missing`** `error` · 判据：句子被改动（空白归一后不等）且没有 `type`。修：补 `type`。
  ↳ 误报/漏报：纯空白差异不算改动，不报。
- **`reason_missing`** `error` · 判据：句子被改动且 `reason` 为 `null`/空串。修：补理由。
  ↳ 误报/漏报：只有空白的 `reason` 也算缺。
- **`type_mismatch`** `warning` · 判据（两处）：① 句子**未改动**却标了非 `no-change` 类型
  （`no_change`/`none` 不报）；② 标成 `grammar/usage/format` 且相似度 `< 0.75`。
  修：① 改 `no-change`；② 改真实类型或缩小改动量。↳ 误报/漏报：② 的 0.75 是硬编码，长句改三个词
  就可能跌破。
- **`original_mismatch`** `error` · 判据：给了 `original` 且与原文在 `norm_ws`（仅折叠空白、大小写
  敏感）下不等。修：逐字复制原文。↳ 误报/漏报：从 PDF 复制的原文可能带软连字符或被重排，与
  `extract.py` 规整后的 `units.text` 不同即报。
- **`rewrite_not_edit`** `error` · 判据：相似度 `< 0.30`（`SIM_HARD_REWRITE`）。相似度是
  `difflib.SequenceMatcher` 的**字符级** ratio，四舍五入到 4 位。修：退回最小编辑。
  ↳ 误报/漏报：只对"已改动"句计算；中英逐句翻译天然低于阈值——本 Skill 的核验假设是同语言润色。
- **`major_rewrite`** `warning` · 判据：`0.30 ≤ 相似度 < 0.60`（`SIM_REWRITE`）。修：确认每处改动
  都必要，或拆小。↳ 误报/漏报：阈值硬编码，改它必须重跑自测。
- **`length_out_of_range`** `warning` · 判据：`len(改文)/len(原文)` 不在 `[0.45, 1.90]`
  （`LEN_MIN`/`LEN_MAX`，按**字符**计、含空白；原文为空记 1.0）。修：补回漏句或删掉扩写。
  ↳ 误报/漏报：英译中天然缩短，容易跌破 0.45。

### 2.9 术语

- **`term_variant_present`** `error` · 判据：`glossary.json` 中 `locked` 为真、`final` 非空的术语，
  其 `variants` 任一写法在**改文全文**（各单元以 `\n` 拼接）的 `count_form` 计数 > 0。
  修：把变体统一成 `final`。↳ 误报/漏报：命中即报一条（多变形合并），不按次数加权；`final` 与变体
  相同会被过滤（`v != final`）。
- **`term_missing`** `error` · 判据：该术语原文全文出现次数 `> 0`，改文更少，且未命中任何变体。
  修：术语被换掉或漏译时改回 `final`。↳ 误报/漏报：`count_form` 无词形还原（`dataset` 不匹配
  `datasets`），单复数会造成计数偏差；跨语言时原文按英文形式、改文按 `final` 计数，口径不同。

### 2.10 流程性提示（`warning`）

- **`nochange_record_missing`** · 判据：`required` 且改文非空、空白归一后与原文相同，但 `polished.json`
  里没有该 pid 的记录；且 `entries` 必须非空。修：给"不动的决定"补 `type: no-change` + 理由。
  ↳ 不影响覆盖度；`polished.json` 为空对象时整条不触发（由 `coverage_missing` 兜底）。
- **`no_edits_made`** · 判据：`stats.changed == 0` 且 `required > 0`。修：若原文确实没有硬错误，这是
  正确结果，在 `status_reason` 说明判断依据；否则说明漏改。
  ↳ 全量 `no-change` 也会报，属设计（提醒复核者确认"确实不用改"）。

## 3. 指标定义与权重

全部在 `metrics` 里，`round(x, 4)`；分母为 0 时一律取 `1.0`（表示没有可检查对象，不扣分）。

| 指标 | 分子 | 分母 |
|---|---|---|
| `coverage_rate` | `required - missing_required` | `stats.required` |
| `number_preservation_rate` | 原文数值实例中改文仍存在的数目 | 原文数值实例总数（只计**有**原文数值的单元） |
| `citation_preservation_rate` | 原文引用实例仍存在的数目 | 同上口径 |
| `xref_preservation_rate` | 原文交叉引用实例仍存在的数目 | 同上口径 |
| `hedge_preservation_rate` | 改文最强等级 ≥ 原文最强等级的单元数，**或**该单元记录里有 `notes` | 原文最强等级 > 0 的单元数 |
| `negation_preservation_rate` | 改文仍有 ≥1 个否定标记的单元数 | 原文有否定标记的单元数 |
| `term_consistency_rate` | `1 - 违反行数 / 受检行数` | `locked` 且 `final` 非空的术语行 |
| `edit_record_completeness` | `typed + reasoned` | `2 × changed_n` |
| `minimal_edit_mean_similarity` | 相似度之和 | 被处理（有非空改文）的必修单元数 |
| `mean_length_ratio` | 长度比之和 | 同上集合 |
| `overall` | 见下式 | — |

`overall` 的精确权重（`verify.py` 的 `metrics["overall"]`，八项之和为 1.00）：

```
0.30 × coverage_rate
0.15 × number_preservation_rate
0.10 × citation_preservation_rate
0.10 × xref_preservation_rate
0.15 × hedge_preservation_rate
0.05 × negation_preservation_rate
0.10 × term_consistency_rate
0.05 × edit_record_completeness
```

口径注记（决定"为什么这个数看起来偏高"）：

1. `minimal_edit_mean_similarity` 与 `mean_length_ratio` **不进入** `overall`，它们是给复核者看的
   幅度信号，不是分数项。
2. 数值/引用/交叉引用三个比率只测"原文的东西还在不在"。`number_fabricated`、`citation_added`、
   `xref_added` 是独立 error，**不会**拉低对应 preservation rate；"保真率 1.0"不等于没有数值问题。
3. `hedge_preservation_rate` 的分子含"记录里有 `notes`"这一逃逸口：登记过说明的句子即使强度下降
   也计通过；`notes` 为空列表时为假。
4. `term_consistency_rate` 的分母只含 `locked` 且 `final` 非空的术语；`locked: false` 的候选行不参与。
5. `coverage_rate` 的分母是 `required`（非参考文献的 `body/caption/heading`），公式块与参考文献段
   不要求改文，也不进分母。
6. `negation_preservation_rate` 只看"改文是否仍有 ≥1 个否定标记"，否定条数下降不扣分——条数变化由
   `negation_scope_reduced`（human_review）单独提示。

## 4. 数值归一规则（`polishlib.norm_number`）

判定链是"先抽取，再归一，再按归一形做多重集比较"。`norm_number` 只做格式统一，**不做任何换算**，
且只用于比较，从不写回文本。步骤顺序固定：

1. 去首尾空白；
2. 字符统一：`−`(U+2212)、`–`(U+2013)、`—`(U+2014) → ASCII `-`；不间断空格 → 空格；全角 `，` → `,`；
3. **删除所有空白**，因此 `12.5 mN` ≡ `12.5mN`、`1 250` ≡ `1250`、`50 per cent` ≡ `50percent`；
4. 拆"符号 + 数字 + 其余"，数字按两条正则之一改写：`\d{1,3}(?:,\d{3})+(?:\.\d+)?` → 去掉千分位
   逗号（`1,250`→`1250`）；`\d+,\d{1,2}` → 小数逗号变小数点（`3,2`→`3.2`）；
5. 科学计数法记号统一：`[xX]\s*10\s*\^?` → `x10^`；
6. 单位同义映射（`UNIT_SYNONYMS`）：归一形以小写形式以该键**结尾**时替换；
7. 返回。

| 写法 A | 写法 B | 等价？ | 原因 |
|---|---|---|---|
| `1,250` | `1250` | 等价 | 千分位逗号被删 |
| `1,250` | `1 250` | 等价 | 空白先被删光 |
| `3,2` | `3.2` | 等价 | 小数逗号规则 |
| `−12.5` | `-12.5` | 等价 | U+2212 统一成 `-` |
| `12.5 mN` | `12.5mN` | 等价 | 空白被删 |
| `30 sec` | `30 s` | 等价 | 单位同义映射 |
| `45 um` | `45 µm` | 等价 | 单位同义映射 |
| `12.5 mM` | `12.5 mm` | **不等价** | 大小写不折叠：毫摩尔 ≠ 毫米 |
| `8 km` | `8000 m` | **不等价** | 不做换算，会同时报 missing + fabricated |
| `3.0 × 10^8` | `3.0 x 10^8` | **不等价** | 只统一 `[xX]`，`×` 不在其中 |
| `3.0 × 10^8` | `3.0 × 10⁸` | **不等价** | 上标数字不在数字模式内 |
| `3,125` | `3.125` | **不等价** | 三位分组规则优先，被读成 `3125` |
| `50 ％` | `50%` | **不等价** | 抽取模式不认全角 `％`，只抽到 `50` |

`UNIT_SYNONYMS` 实际映射：`percent/％ → %`、`µm/um → μm`、`hrs/hr/hour/hours → h`、
`mins/minute/minutes → min`、`sec/secs/second/seconds → s`、`da → Da`。实现细节：用小写 `low` 比对
小写键，所以表里带大写的键（如 `mN`）永远不会命中。

**大小写不折叠的理由**：`mM`（毫摩尔）与 `mm`（毫米）是两个量纲。折叠后一次单位误写会被归一成同一
token，检查器给出"数值保真"的假安全感。代价是 `kDa` 与 `kda` 之类判不等，被接受为精度优先。

**尾界 `(?![A-Za-z])` 的必要性**：`protected_patterns.json` 的 `quantity` 模式结尾带该断言。没有它，
`42 simulated` 会被读成 `42 s`、`12.5 mN` 会被读成 `12.5 m`、`45 min` 会被读成 `45 m`，于是"改文
逐字保留原句"也会报 `number_missing`。自测 `L02` 固定该行为：`42 simulated, 12.5 mN, 0.62 duty,
30 s, (p < 0.01)` 必须抽到 `12.5mN / 0.62 / 30s / p<0.01`，且**不得**出现 `42s`。

**抽取顺序**（`_QTY_ORDER`）：`quantity → p_value → stat_test → pm_value → range → percent → number →
symbol`，命中区间互斥。顺序是硬约束：引用/交叉引用先于裸数字，否则 `[12,13]` 会被拆成两个数字；
带单位的量先于裸数字，否则 `12.5 mM` 会丢单位。**改顺序会改变抽取结果**。

已知假阳性（详见 §8）：`CO2`→`2`、`p53`→`53`、`Phase 2`→`2`、`COVID-19`→`-19`；
`3.0 × 10^8` 里的 `^8` 会先被 `citation_superscript` 抢走，成为一条 citation 而不是数值。

## 5. 限定强度判定

来源：`resources/hedge_ladder.json`。序数量表 **L1–L5**（5 最强、1 最弱），另有一张**不参与序数
比较**的 `absolutizers` 词表（可视为第 6 类，只用于"新增绝对化"检查）。

| 等级 | name | gloss 摘要 | 例 |
|---|---|---|---|
| L5 | strong_assertion | 断言已证明/必然 | `prove`、`establish`、`confirm`、`always`、`必然`、`证明` |
| L4 | strong_report | 报告明确发现或强效应 | `show`、`indicate`、`significant`、`表明`、`显著` |
| L3 | moderate_inference | 从证据推断，不断言证明 | `suggest`、`support`、`consistent with`、`提示`、`相关` |
| L2 | weak_modal | 显式情态/表观 | `may`、`might`、`likely`、`seems`、`appears to`、`可能`、`似乎` |
| L1 | explicit_uncertainty | 明说问题未解决 | `remains unclear`、`unknown`、`preliminary`、`尚不清楚` |
| 独立 | absolutizers | 无限定断言词，不产生等级 | `completely`、`universally`、`never`、`完全`、`无一例外` |

匹配规则（`polishlib._entry_regex`）：ASCII 按**字母边界**、大小写不敏感、内部空白弹性（`\s+`），
含连字符时连字符可省（`[- \s]?`）、含撇号时撇号可省；含 CJK 的按**纯子串**匹配。重叠命中保留最长者
（`_match_no_overlap`）。`exclusions` 先整段剥离：`may be due to`、`could be attributed to`、
`as may be expected`、`可以认为`——被排除区间内的所有命中都不计数。

**为什么取"最强等级 + 等级集合"两个视角**：只比最强等级会漏掉"最强度没变、局部变硬"——`may … and
suggests` 改成只剩 `suggests` 时最强仍是 L3，但 `may` 已变断言，这由 `hedge_marker_lost` 抓；只比集合
又无法表达"上调了几级"，而 `delta` 正是 error/warning 的分界。L1 还必须单独优先：它一旦缺失即
blocking 并提前返回，因为"把未解问题写成结论"比"强度上调一级"严重一个数量级。
两种视角都在 `check_strength` 里：`src_lvls = Counter(hedge level)` 与 `src_lvl = u["hedge_level"]`
（抽取时算好写入 `units.json`），改文侧用 `L.hedge_levels(revised)` 现算。

**为什么裸 `appear/appears` 被排除**：L2 只收 `appears to / appear to / appeared to`。理由见
`hedge_ladder.json` L2 的 gloss：在 `no regime appear in both partitions` 里 `appear` 是"出现"(occur)
而不是"似乎"(seem)，计入即假阳性。实测 `no regime appear in both partitions` 与 `the effect appears
large` 的最强等级都是 0，只有带 `to` 的才计数。代价是明显的**漏报**：`The effect appears large.`
删掉 `appears` 不会被任何检查抓到。

**R1–R7 如何落到代码**：

| 规则 | 代码 | 偏差 |
|---|---|---|
| R1 上调 ≥1 级是 finding，≥2 是 error，恰好 1 级是需理由的 warning | `delta = dst - src`；`"error" if (delta >= 2 or not recorded) else "warning"` | 一致 |
| R2 下调 ≥1 级是 warning | `claim_weakened`，固定 warning | 一致 |
| R3 原文有 ≤L4 标记、改文一个都没有 → error | `hedge_removed`（`dst_lvl == 0`） | 因 L1 分支先行返回，实际只在原文最强 ≥ L2 时可达 |
| R4 L1 不确定陈述不得消失 → blocking | `uncertainty_lost`（`src_lvls[1] and not dst_lvls[1]`），命中即 return | 一致 |
| R5 引入原文没有的 absolutizer 是 error | `absolutizer_added` | **只在原文最强等级 > 0 时执行**；原文无任何限定词时查不到，属已知漏报 |
| R6 逐句比较，不做全文平均 | 主循环逐 unit 调用 `check_strength` | 一致 |
| R7 有意的强度变化须登记 | "已登记"= `type` ∈ {hedge,strength,claim_strength}，或 `also` 含之，或 `notes` 任一条含 `hedge`/`强度` | 代码**不读** `hedge_changes` 字段；写它不会让 `claim_strengthened` 降级 |

**三条提前返回决定可预测性**（按顺序）：`src_lvl == 0` 直接返回（该句不做任何强度检查，含
absolutizer）；L1 消失则报 `uncertainty_lost` 并返回；`dst_lvl == 0` 则报 `hedge_removed` 并返回。
因此同一句上 `claim_strengthened` 与 `uncertainty_lost` 不会同时出现，`hedge_removed` 与
`claim_weakened` 也不会同时出现。

## 6. 术语一致性的正确口径

`polishlib.count_form(form, text)`：含 CJK 的 `form` 直接 `text.count(form)`（纯子串、无边界）；
纯 ASCII 的按空白切词，词间用 `\s+`（**至少一个空白**）连接，两端加 `(?<![A-Za-z])` /
`(?![A-Za-z])`，标志 `re.IGNORECASE`。

**为什么词间分隔符必须是"必需"的**：若把 `\s+` 写成可选的 `[\s\-]?`，`count_form("data set", …)`
就会匹配 `dataset`。`data set` 与 `dataset` 是两个不同写法（`spelling_variants` 把它们列为一对），
一旦互通，只要术语表锁定其中一种，另一种就永远"出现"，`term_variant_present` 变成永久假阳性。
当前实测：`count_form("dataset", "a data set and a dataset") == 1`，
`count_form("data set", "a data set and a dataset") == 1`，互不串味（自测 `L05` 固定）。

**连字符变体为什么不在这里混算**：`count_form` 对连字符是**字面**的——`count_form("p-value", …)`
只匹配带连字符的形式，`count_form("gain scheduling", …)` 不匹配 `gain-scheduling`。成对关系由两级
独立机制负责：① `terminology_seed.json` 的 `terms[].variants_en`（`dataset → ["data set"]`、
`p-value → ["p value"]`、`hyperparameter → ["hyper-parameter"]`），`glossary.py` 生成候选时写成
`variants` 字段，`check_terminology` 再逐个用 `count_form` 按**各自完整字面形式**计数，因此不存在
"一个变体吃掉另一个"；② `terminology_seed.json` 的 `spelling_variants.pairs`（28 对：`dataset/data
set`、`analyse/analyze`、`modelling/modeling`、`e-mail/email`…）由 `glossary.py` 的 `spelling_audit`
处理：同文档内两种写法并存即报多数派与少数派位置，这是"一致性提醒"，**不进入** `term_consistency_rate`。
所以 `verify.py` 的术语检查只回答两件事：锁定写法是否被变体污染、锁定写法出现次数有没有变少。

**计数口径的四个限制**：① 大小写不敏感（`Dataset`、`DATASET` 都算）；② **无词形还原**
（`count_form("dataset", "two datasets") == 0`），单复数会让 `src_n`/`dst_n` 偏差；③ 多空白可匹配
（`data  set` 命中 `data set`），其它变化不匹配；④ 术语检查在**全文拼接**上做（各单元 `text` 以
`\n` 连接），跨句生效；某 unit 没有改文时回退用**原文**顶替，所以"漏做"不会额外制造 `term_missing`。

`term_missing` 的判定链是 `if not bad and src_n and dst_n < src_n`——同一术语有变体命中时只报
`term_variant_present`，不再报 `term_missing`（每行至多一条）。

## 7. 已知边界与不可判定项

机器**不**做以下事，任何一条被当成"核验通过"都是误读：

1. **不解析句法辖域**：否定、情态、条件都按词表计数。`not … because …` 的辖域、`only` 的作用对象、
   `unless` 的例外范围都不判定，所以 `negation_scope_reduced` 只能是 `human_review`。
2. **不评估文采**：`minimal_edit_mean_similarity`、`mean_length_ratio` 只是幅度信号，不表示"改得
   更好"；`overall` 不含这两项，正因为它无法度量文采。
3. **不判断学术正确性**：结论是否过强、因果是否有设计支持、统计是否成立，全不在核验范围；
   `correlation_to_causation` 只比对词表，不判断这里有没因果证据。
4. **不做在线核验**：不联网，不查 DOI 是否存在、引用是否对应真实文献、数值是否与外部数据一致。
5. **不判断"这句话该不该改"**：`change_types.json` 是类型分类，不是必要性判据。
6. **不判断译法优劣**：跨语言场景只做 token 与词表层面的守恒检查。
7. **不评估"是否更像同行写的"**：没有语料库比对（`verify.py` 的 `limits` 明写这一点）。
8. **不防止"为消 finding 而改坏"**：核验器无法区分"修复"与"迎合检查器"，改回不合格英文同样能让
   `number_missing` 消失。

**必须转人工的情形**：三个 `human_review` code（`negation_scope_reduced`、`polarity_flip_suspected`、
`direction_flip_suspected`）；`claim_strengthened`（恰好 1 级且已登记——登记只说明作者知道，不说明改动
正确）；`claim_weakened` 与 `causation_downgraded`（可能是合理修正，须人确认）；审稿回复中的引语
（`register_profiles.json` 的 `referee-response` 约定引语必须逐字保留，其内的限定词、否定、数字都不能
为通过检查而改写）；术语取舍与 `spelling_variants` 的多数派选择；任何 blocking 背后的科学判断。

## 8. 误报排查手册

原则一致：**先确认 finding 的 `evidence` 是否就是你以为的那个 token，再决定改文本还是记录为已知
误报**；不要为了让检查器闭嘴而改回不合格的表达。

1. **化学式/基因名/阶段编号被当数值**：`CO2`→`2`、`p53`→`53`、`Phase 2`→`2`、`COVID-19`→`-19`
   （`number` 模式没有前边界，字母后的数字也算量）。译成"二氧化碳/第 2 阶段/新冠"即报
   `number_missing`。处理：保留阿拉伯数字（"第 2 阶段"而非"第二阶段"），或在 `uncertainties` 登记。
2. **科学计数法被上标引用抢走**：`3.0 × 10^8` 的 `^8` 先被 `citation_superscript` 命中，数字模式
   因区间被占用而放弃，结果是一条 citation 而不是数值；改成 `10⁸` 会同时丢 citation 并制造新数值。
   处理：保持 `^` 形式；统一写法时先接受 `citation_missing` 并在记录里说明。
3. **全角符号与 en-dash 负号**：`50 ％` 只抽到 `50`（`percent` 模式不认全角 `％`）；`–12.5`(U+2013)
   被当分隔符而非负号、归一成 `12.5mN`（负数当正数，属**漏报**风险）。处理：`％` 保持全角或在记录
   里说明；负号统一用 U+2212 或 ASCII `-`。
4. **引语里的限定词/否定**：审稿回复中引用的审稿人原句若被"顺手润色"，会命中 `hedge_removed`、
   `negation_lost`。按 `register_profiles.json` 引语必须逐字保留（含其错误）。处理：引语原样保留，
   `reason` 写"引语保持原样，未译"。
5. **中英断言口径不一致**：词表以英文为主、中文表有限。`may`→`可以`（不在中文 L2）报
   `hedge_removed`；`suggest`→`表明`（L4）报 `claim_strengthened`；中文 `不/未/无/非` 的单字子串
   让 `不同`、`未来`、`无论` 变成否定标记。处理：优先选词表内同义写法（`可能/提示/相关/导致/显著`），
   或在 `uncertainties` 登记为已知误报。
6. **表格单元格与公式块被当句子**：`build_units` 只把 `body/caption/heading` 标为 `required`；公式段
   （`kind=formula`）整段成一个单元但不要求改文，主循环直接跳过。若表格行被判成 `body`，单元格里的
   数字会按句比较，行内重排即产生 `number_missing` + `number_fabricated`。处理：回看 `units.json`
   的 `kind`/`locator`，把表格行重建为 `caption` 或独立块，而不是改数字。
7. **`not only` 类伪否定与排除表缺口**：`false_friend_exclusions` 覆盖 `not only/not just/not merely/`
   `not simply/no longer limited/nothing but/none other than/not to mention` 与
   `不仅/不但/不光/不只/非但/不再局限/无不`。仍会误判 `no longer`（不带 `limited`）、`not until` 等。
   处理：确认改动只是改写后，把该 finding 记为已知误报，不要反向把英文改坏。
8. **术语计数口径差**：英文原形在原文 3 次、译文合并同义表达后只 2 次 → `term_missing`；原文用复数
   `datasets` 而术语表只有 `dataset`（无词形还原）→ 两侧同时少计。处理：在 `glossary.json` 为该术语
   补 `variants`（含复数），或置 `locked: false` 让它退出检查——**不要**为了计数把中文改回英文。

**分诊流程**：① 读 `findings[].level`：blocking/error 必改，warning 看是否已登记，human_review 必须
人读；② 读 `findings[].evidence`：数值类是 `{"token","norm"}`，限定类是
`{"from","to","delta","recorded"}`，术语类是整行统计（`source_occurrences`/`revised_occurrences`/
`variant_forms_found`）；③ 用 `locator` 回到句子，`pid` 为 `null` 时是跨句检查；④ 需要"卡死 warning"
时加 `--strict` 复跑看 status 是否变 `partial`；⑤ 判为误报时写进 `uncertainties` 并给出理由，
不要只删记录。

## 9. 自测与回归

```
python scripts/selftest.py                 # 输出 tests/selftest_report.json
python scripts/selftest.py --out /tmp/st.json
python scripts/selftest.py --keep          # 保留临时工作目录便于排查
```

结构：**33 项 = 17 项缺陷注入（D01–D17）+ 16 项正向（P01–P10、L01–L06）**。

- 正向：`P01` 解析合成示例（`units ≥ 20`）、`P02` 术语候选与写法体检、`P03` 正确改稿必须
  `status=success` 且 blocking/error 为 0、`P04` 装配 `result.json` 与交付件、`P05` 逐字不改
  （`no-change`）不被判错、`P06` 无材料时 `extract.py` 返回 4、`P07` 解析失败时仍写带 `case_id` 的
  `failed` 结果；`L01` 切句不在小数/缩写/引用处断开、`L02` 带单位的量不丢单位也不误吃单词首字母、
  `L03` 取最强等级、`L04` 识别 L1、`L05` `data set` 不匹配 `dataset`、`L06` 因果与相关分别识别。
- 缺陷注入把 17 类真实失效改到正确改稿上，断言"改后必须报出预期 code 之一"（命中其一即通过）：

| 用例 | pid | 注入 | 期望报出 |
|---|---|---|---|
| D01 | U0023 | L1 + may 被整句抹掉 | `uncertainty_lost` / `hedge_removed` / `claim_strengthened` |
| D02 | U0010 | 相关写成因果 | `correlation_to_causation` |
| D03 | U0020 | `No significant difference` → `A significant difference` | `negation_lost` |
| D04 | U0018 | 12.7 → 12.8 | `number_missing` / `number_fabricated` |
| D05 | U0009 | `[12,13]` 丢失 | `citation_missing` |
| D06 | U0021 | `Figure 3` → `Figure 4` | `xref_missing` |
| D07 | U0014 | `12.5 mN` → `12.5 m` | `number_missing` |
| D08 | U0003 | 整句重写冒充 `grammar` | `rewrite_not_edit` / `type_mismatch` |
| D09 | U0005 | 删掉一个必修单元 | `coverage_missing` |
| D10 | U9999 | 编造 pid | `polished_unknown_pid` |
| D11 | U0008 | `type=style` | `bad_type` |
| D12 | U0008 | 改了不给理由 | `reason_missing` |
| D13 | U0001 | `original` 与原文不符 | `original_mismatch` |
| D14 | U0013 | 锁定术语仍写 `data set` | `term_variant_present` |
| D15 | U0006 | 引入 `obviously`/`completely` | `register_editorializing` / `absolutizer_added` |
| D16 | U0024 | 因果降成相关 | `causation_downgraded` |
| D17 | U0015 | 新增 `do not` | `negation_added` |

**它证明什么**：这些分支在当前词表与阈值下确实可达；正确的最小编辑能通过且不被误罚；失败路径
（无材料、解析失败）会如实返回而不是编造；阈值或词表被改坏时至少这 21 个 code 会变红。

**它不证明什么**：

1. 不证明精度与召回：`expect` 只要求"命中其一"，且**不断言 level**——把某个 error 降级成 warning，
   D 类用例仍然通过。
2. 不证明 status/退出码：缺陷用例不检查 `status`、exit code、`counts`。
3. 不覆盖全部 code：44 个 code 中只有 **21 个**出现在 `DEFECTS` 的 `expect` 里。未被断言的是
   `polished_missing`、`polished_bad_shape`、`polished_bad_row`、`polished_duplicate_pid`、
   `citation_added`、`xref_added`、`formula_missing`、`formula_added`、`claim_weakened`、
   `hedge_marker_lost`、`negation_scope_reduced`、`polarity_flip_suspected`、`conditional_removed`、
   `direction_flip_suspected`、`register_informal`、`register_promotional`、`register_person`、
   `type_missing`、`major_rewrite`、`length_out_of_range`、`term_missing`、`nochange_record_missing`、
   `no_edits_made`——只能靠代码审阅与手工用例确认。
4. 不证明文采、学术正确性、跨语言适用性：`examples/sample_source.md` 是合成示例，数值与结论均为
   虚构，只为触发分支。
5. 不替代真实案例回归：合成固件句子短、结构整齐，真实论文的长句、表格、公式密度都更高。

**必须重跑自测的改动**：任何 `resources/*.json` 词表条目（`hedge_ladder.json`、`negation_lexicon.json`、
`claim_links.json`、`protected_patterns.json`、`change_types.json`、`terminology_seed.json`）；
`verify.py` 的 `SIM_REWRITE`、`SIM_HARD_REWRITE`、`LEN_MIN`、`LEN_MAX`；`polishlib.py` 的抽取/归一/
切句/`count_form`/`_entry_regex`；`glossary.py` 写出 `variants` 的方式或 `examples/` 固件；
`overall` 权重（改了必须同步更新 §3 的公式与本文件）。

**文档漂移（已记录、未修）**：`scripts/selftest.py` 顶部 docstring 写"15 类真实失效模式"，实际
`DEFECTS` 表是 17 条，报告里的 `method` 段也写 17。以 17 为准；docstring 滞后不影响行为，但改动时
不要被它误导。

最后一次本机核对（与本文档同一 checkout）：`python scripts/selftest.py` 返回
`ok=true, passed=33, total=33`（defect 17/17、positive 16/16），耗时约 1.2 s。这是本地自测结果，
不是任何外部评分或基准成绩。
