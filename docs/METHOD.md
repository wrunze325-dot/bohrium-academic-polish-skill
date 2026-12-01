# METHOD — 学术语言润色：设计理由，以及它要挡的失效

本文档不是使用手册（那在 `docs/USAGE.md`），也不报告成绩。它回答一个问题：**为什么这套流程长成这样、它放弃什么**。
与 `SKILL.md` 的分工是：`SKILL.md` 规定操作顺序，本文解释理由与代价。阈值、字段名、退出码以 `scripts/` 与
`resources/` 为准；凡本文与代码冲突，代码正确。

前置立场只有一句：润色无法被证明"更好"，但可以被证明"没改坏"。后半句是守恒关系，机械可判；前半句需要读者。
所以本方法把全部工程力气压在"没改坏 + 可复核"上，把"更好"留给人——`scripts/verify.py` 的 `limits` 字段把这条
写进每一份核验报告。

---

## 1. 问题定义：学术润色的四类真实失效

按"编辑类型"（语法、用词、语域……）组织方法会误导，因为润色的事故不是"改得少"，而是"改坏了却看不出来"。
按失效组织（与 `SKILL.md` 第 0 节一致），并给每一类划出**可机械判定的子集**与**只能人工判断**的部分。这条
分界是第一约束：方法只承诺它能证明的东西。

| 失效类 | 典型事故 | 可机械判定的子集 | 只能人工判断 |
|---|---|---|---|
| 改得对 | 把错误连同句子一起换掉，错误被绕过 | `rewrite_not_edit`、`major_rewrite`、`type_mismatch`、`type_missing`、`reason_missing`、`bad_type` | 改后的句子语法是否真的对 |
| 说得像 | 术语两写、语域漂向宣传腔、绝对化 | `term_variant_present`、`term_missing`、`register_*`、`absolutizer_added`、写法体检 | 是否像该刊/该领域同行写的 |
| 没改坏 | 限定词、数值、单位、引用编号、图表指向被顺手改掉 | `number_*`、`citation_*`、`xref_*`、`formula_*`、`hedge_*`、`uncertainty_lost`、`negation_*`、`correlation_to_causation`、`conditional_removed` | 这些标记在上下文中是否真的承担原意 |
| 讲得清 | 没有原文与理由，别人无法逐处复核 | `coverage_missing`、`original_mismatch`、`edit_record_completeness`、`edits.jsonl` / `changes.md` 完整性 | 理由是不是一个好理由 |

### 1.1 「改得对」：错误被绕过，而不是被改掉

真实形态是：`These results proves …` 被整句换成 `These findings demonstrate …`。语法对了，但主张被重写，
`type` 却标成 `grammar`，看起来只是一处局部修错。可判定的只有"标签与差异是否自洽"：`verify.py` 用
`difflib` 比值判编辑还是重写（`SIM_REWRITE = 0.60`、`SIM_HARD_REWRITE = 0.30`），再用 `type_mismatch`
（`grammar`/`usage`/`format` 且相似度 `< 0.75`）判"标签说是修错、差异说是重写"。

不可判定的部分要说清：**本方法不发现语法错误**。`scripts/` 里没有句法分析器，`type=grammar` 的判定完全依赖
调用方。这就是 `SKILL.md` 13.1 的意思——语法错误由 Agent 发现，Skill 保证改动安全、可复核、不越权。

### 1.2 「说得像」：语域与术语漂移

可判定的是三个方向的新增性检查（只看"改文引入了原文没有的东西"）：`register_informal`/
`register_promotional`/`register_editorializing`/`register_person`（warning）、`absolutizer_added`（error）、
`term_variant_present`/`term_missing`（error）。不可判定的是"整体语域是否到位"，这需要语料比较，而
`verify.py` 的 `limits` 第 4 条明写"没有语料库比对，不评估『是否更像同行写的』"。因此策略是**只罚越权、
不奖达标**：删掉 `Obviously` 不加分，加进去会被报出来。

### 1.3 「没改坏」：限定强度、数据、引用被顺手改掉（主战场）

这是唯一接近完全机械化的失效类，因为它是**守恒关系**而非质量判断：原文的量集合必须等于改文的量集合
（`number_missing` / `number_fabricated`，error）；引用不许减不许增（`citation_*`）；交叉引用编号不变、标签
可译（`xref_*`）；公式整块原样（`formula_missing` error / `formula_added` warning）；限定强度、否定、
相关/因果/条件见第 5、6 节。不可判定的是"这些标记在句中真正的辖域"——词表只数标记，不做句法分析，所以这类
结论都留 `human_review` 出口。

### 1.4 「讲得清」：无法逐处复核

可判定：每个 `required` 单元有非空改文（`coverage_missing`，blocking）；被改句有 `type` 与 `reason`
（`type_missing`/`reason_missing`，error）；声明的 `original` 与原文一致（`original_mismatch`，error）；
未改动句也有 `no-change` 记录（`nochange_record_missing`，warning）。不可判定：理由是否成立。"因为更地道"
是个理由，但不是可复核的理由——机器只能查"有没有"。

**小结**：四类里只有第 3 类能被机械证明。这解释了权重为什么这样分：`coverage_rate` 0.30、
`number_preservation_rate` 0.15、`hedge_preservation_rate` 0.15，三项合计 0.60。

---

## 2. 为什么是「逐句最小编辑 + 双通道」，不是「整段重写」

### 2.1 整段重写为什么必然丢限定词

不是模型能力问题，是目标问题。段级重写的优化目标是"连贯与信息顺序"，而限定词（`only`、`may`、`at most`、
`respectively`、`尚不清楚`）恰恰是信息密度最低、删掉后更顺的成分。四个机制：

1. **压缩偏好**：`may be associated with` 与 `is associated with` 同段并置，后者更利落；重写会选后者，
   不会停下来问"作者的 L3 推断去哪了"。
2. **句界变化使守恒失去定位**：段级重写会合句、拆句、调序。`verify.py` 的检查单位是句子单元
   （`units.json` 的 `pid`），句界对不上就没有"哪一句对应哪一句"；`12.7 km` 还在，但"在哪一句、受哪个
   限定"已不可追踪。
3. **幅度阈值失效**：`SIM_REWRITE = 0.60` 是句级阈值，段级重写几乎必落 0.30 以下，全部触发
   `rewrite_not_edit`，等于没有约束力。约束必须施加在"最小"这个尺度上。
4. **失败是静默的**：整段重写读起来更顺，越顺越难发现 `only one thrust setting was tested` 已不在。
   这是最想避免的形态：**质量信号与正确性信号方向相反**。

代价：最小编辑不改善整体组织，句间衔接不会自动变好。所以分批改稿必须携带"上一批最后一句的已定改文"，
否则跨批会出现 `Therefore`/`Thus` 断裂（`docs/USAGE.md` 第 6 节）。

### 2.2 两个通道不能是同一次模型调用

通道一是 `$WORK/polished.json`（改文 + `type` + `reason`），通道二是 `scripts/verify.py`（确定性核验，不调模型）。
合成一次调用有三个具体问题：

1. **同一次生成里的审计已被生成过程锚定**：模型检查时读的是自己的意图，不是"原文 token 集合 vs 改文 token
   集合"的差。而本方法要抓的失效，全部发生在"意图保住了、字面没保住"的位置（`only` 掉了、`12.5 mM` 变
   `12.5 mm`）。
2. **自述不是证据**：`verify.py` 的核验对象是原文与改文两个字符串，`reason` 只被检查"存在"，从不被当真。
3. **可复算、可转移**：核验器对同一输入给同一输出，所以任何人都能拿它跑别人的输出——`compare.py` 就是靠
   这一点把两份改稿放进同一把尺子（第 9 节）。

一句话：写作通道**产生差异**，审计通道**约束差异**。二者共用一个"理解"，就只剩一个理解。限定词丢失是注意力
盲区，重读很难发现；换成一个只做字符串比较的过程，它变成平凡可查的多重集差。

---

## 3. 核心机制一：句子单元与稳定 pid

### 3.1 单元与 pid 的契约

`scripts/extract.py` 把材料切成句子单元，写 `units.json` + `units.md`。每个单元带 `pid`（`U0001` 起顺序编号）、
`kind`（`heading`/`body`/`caption`/`formula`）、`section`、`page`、`para_index`、`sent_index`、`locator`
（形如 `p.3 §2 Methods ¶2 s.4`）、`required`（`kind ∈ {body, caption, heading}` 且不在参考文献节）、
`translate`、`protected`、`hedge_level`/`hedges`/`negators`/`links`/`direction`/`register_flags`，以及该句
原文的 `sha256`（供 `evidence.json` 的 `source_sha256`）。

单元粒度是四个下游需求的最小公倍数：守恒检查要有局部范围（per-unit 多重集）、相似度阈值要有尺度、台账要能
一行一句（`edits.jsonl`）、人工工作单要能按 `pid` 截取（`docs/USAGE.md` 第 6 节的分批协议）。

**pid 稳定性的边界**：它是**顺序编号**，不是内容哈希。同一材料、同一顺序、同样截断参数下完全可复现；换材料
集合或改 `--max-pages`/`--max-units` 会让编号整体移位。所以跨 run 引用必须连同 `source_sha256` 或 `locator`
一起记。这是取舍，代价见 11.5。

### 3.2 切句为什么必须先屏蔽保护 token

`polishlib.mask_protected()` 先把受保护 token 换成 `\u0001{n}\u0002` 占位符，再由 `split_sentences()` 切句，
切完 `unmask()`。顺序不能换，理由三条，各有可复现反例。

**反例一：标签外的句点与标签内的句点长得一样。** 实测 `split_sentences("Figure 3. Error distribution across
seeds.")` → `["Figure 3.", "Error distribution across seeds."]`；`Table 2. Parameter values used in the fit.`
同样被切成两个单元。`Figure 3` 本身是 `xref` token（`xref_en` 把 `Figs?\.?` 与编号一起收），但图注习惯在标签后
再加一个句点，这个句点在 token 之外，仍是合法句界候选。**屏蔽解决不了标签外的句点**——记入第 11 节，不在此假装解决。

**反例二：缩写表与小数规则都是启发式，覆盖不了未收录的标签。** 实测
`"Calibration is described in Sect. 3.2 …"` → `["… in Sect.", "3.2 …"]`；`Eqn. 4` 同样被切断。
`ABBREV` 收了 `sec`/`fig`/`eq` 等约 40 条，没有 `sect`/`eqn`。`Sec. 3.2` 之所以安全，是因为它被 `xref_en` 的正则
整体收成一个 token（内部两个点都不参与切句）；而小数规则只在"句点两侧都是数字"时生效，`Sect.` 的句点左侧是字母，
它挡不住。结论：**"不在 token 内部断句"靠缩写表与小数规则是拼不齐的，只能靠"先定 token 边界"这个结构性保证。**

**反例三：占位符让"下一个字符"判断看到控制字符。** 屏蔽后句点可能紧跟 `\u0001`；切句靠"下一个真实字符是不是
大写/数字/汉字"决定断不断，而 `"\u0001".isupper()` 为假，于是**该断的地方不断**。实测同一段文本，只换前瞻实现：
`"Reported elsewhere. Figure 3 shows the spread."` 在看占位符时被合成一句，在 `_next_real()`（把占位符展开成
原文再取前 6 字符，`need=6`）时正确切成两句。这条 bug 不报错，只让单元边界变粗，所以必须由正向自测钉住
（`scripts/selftest.py` 的 `L01`：小数/缩写/引用处不断句）。

### 3.3 切句规则的实际判据

中文按 `。！？；` 直接断；英文按 `.!?` 断，且满足任一条件就不切：前词去尾句点后命中 `ABBREV`；句点前是单字母
人名首字母；句点两侧都是数字。另有一条常被忽略：句末标点后紧邻的引号/括号（`CLOSERS`）会被吸收进同一句，
避免 `He said "done."` 被切开。

---

## 4. 核心机制二：保护 token 与匹配优先级

### 4.1 JSON 数组顺序就是优先级

`resources/protected_patterns.json` 的 `patterns` 顺序是**语义**，不是排版。`mask_protected()` 按序遍历，用
`taken` 位图记录已占字符区间，先到先占，重叠的后来者被跳过。资源文件的 `match_order_note` 写明：公式/引用/
交叉引用 → 带单位的量 → ± 值与范围 → 百分比 → 裸数字 → 符号；改顺序会改变抽取结果，改动前后都要跑
`scripts/selftest.py`。把顺序放 JSON 而不放代码，是为了让"词表维护"与"逻辑维护"分开；代价是**顺序成为隐性契约**。

### 4.2 为什么 `quantity` 必须先于 `number`

`kind` 相同不等于可按 `kind` 排序：`number` 与 `quantity` 的 `kind` 都是 `quantity`。`extract_quantities()`
因此按模式 id 排（`_QTY_ORDER = ["quantity", "p_value", "stat_test", "pm_value", "range", "percent", "number",
"symbol"]`）。实测只用 `number` 跑 `12.5 mM` → `"12.5"`（单位消失）；完整管线 → `"12.5 mM"`（归一 `"12.5mM"`）。
一旦裸数字先占位，`quantity` 因重叠被跳过，`12.5 mM` 在证据里只剩 `12.5`——后果不是少报一个 token，而是
**量纲错误变得不可见**：`mM` 改成 `mm`，两侧归一值都是 `12.5`，守恒检查通过。

### 4.3 为什么必须有尾界 `(?![A-Za-z])`

去掉它实测：`"42 simulated transfers"` → `"42 s"`，`"2 Methods sections"` → `"2 M"`；有尾界时不匹配
`quantity`，落回 `number`（`"42"`、`"2"`）。即"单位恰好是下一个词的首字母"时，模式会把词首字母吃成单位；
有尾界后量值仍被记录，只是不会凭空产生单位——这正是资源文件 `P5`"漏匹配降级为 warning，误匹配会破坏原文"的实现。

`12.5 mN` 另有第二层保护：单位枚举把 `mN` 排在 `m` 之前（长单位优先），实测去掉尾界后它仍整块匹配。两道防线
分工不同——枚举顺序防"短单位抢长单位"，尾界防"单位抢单词首字母"；把二者混为一谈，维护枚举顺序时就会误以为
尾界兜着，反之亦然。

### 4.4 归一化：可以统一格式，不可以统一语义

`norm_number()` 只做格式统一：短横线/全角归一、千分位去逗号（`1,250` → `1250`）、欧式小数逗号（`3,2` →
`3.2`）、`x10^` 写法、以及 `UNIT_SYNONYMS` 的同义写法（`hr/hours` → `h`、`um` → `μm`、`sec` → `s`）。
它**不折叠单位大小写**：`norm_number("12.5 mM") == "12.5mM"`，`norm_number("12.5 mm") == "12.5mm"`，两者不等。
大小写在这里是量纲信息，折叠会制造看不见的量纲错误。它也不做任何单位换算（`km` 不转 `m`）——是否需要换算不是
机器能替作者决定的事。

---

## 5. 核心机制三：限定强度阶梯（L1–L5）

### 5.1 序数，不是区间

`resources/hedge_ladder.json` 分五级：L5 强断言（`prove/demonstrate/necessarily/证明/必然`）、L4 强报告
（`show/indicate/significant/表明/显著`）、L3 中等推断（`suggest/associated with/提示/相关`）、L2 弱情态
（`may/might/could/appears to/可能/似乎`）、L1 显式不确定（`remains unclear/unknown/preliminary/尚不清楚/
有待研究`），方向 5 最强、1 最弱。这是**序数刻度**：5 与 4 的差距不等于 2 与 1。核验器只报"升/降几级"
（`delta`），不给强度分数；把序数当区间求平均会制造虚假精度。

### 5.2 同时看"最强等级"与"等级集合"

只比最强度会漏掉一种真实事故：`The schedule may generalise … and suggests a wider envelope.` 被改成
`The schedule suggests a wider envelope.`——最强度仍是 L3，但 `may` 没了，前半句从模态变成断言。实测原文
L3（命中 `may`=L2、`suggests`=L3）、改文 L3（只剩 `suggests`），`verify.py` 报 `hedge_marker_lost` (warning)。
因此 `check_strength()` 做两组比较：最强度升降，与**等级集合**中"低于最强级的某一级整体消失"。这是本方法里
少见的"不以结果论"的检查：最强度没变也要报。

反过来还有一种假阴：句子里有更强的词在，局部变化就看不见。例如 `… is necessary for …` 改成 `… is essential
for …`：`necessary` 与 `essential` 都不在词表里（L5 只收 `necessarily`），而句子里另有 `prove` 给出 L5，
于是最强度与等级集合都不变，核验器不发声。词表能守的是它收录的词，不是全部语义（见 11.1）。

### 5.3 为什么 L1 的不确定陈述单独按 blocking 处理

L1 不是"语气弱"，它是**"这个问题还没解决"的陈述**（`remains unclear`、`warrants further study`、`尚无定论`）。
删掉或升级它等于替作者宣布问题已解决——这是科学主张的改变，不是风格；而且这类句子最容易被当成"啰嗦"整句删掉，
删完文章更紧凑、更难发现。所以 `uncertainty_lost` 是唯一的限定类 blocking，且实现里提前 `return`：一旦 L1 消失，
同一句不再重复报 `hedge_removed` 或 `claim_strengthened`，避免一条事故拆成三条噪声。实测
`"Whether this holds at scale remains unclear; the trend may continue."` → `"The trend may continue."` 得
`uncertainty_lost / blocking`。

### 5.4 为什么裸 `appear/appears` 必须排除

`appear` 有两个意思：`it appears to depend on dose`（= seems，L2）与 `no orbital regime appear in both
partitions`（= occur，无限定含义）。把裸 `appear` 计入 L2，会让大量"其实没有限定"的句子被算成有 hedge，
后果双向失真：`hedge_preservation_rate` 分母虚高，真正的 `may` 丢失被稀释。资源文件 L2 的 `gloss` 明写这条排除，
实现只收 `appears to`/`appear to`/`appeared to`。实测裸 `appear` → L0，`appears to` → L2。

同理，`exclusions` 先剔除 `may be due to`、`could be attributed to` 这类**因果**短语，否则因果句会被误记为弱情态，
第 6 节的 `correlation_to_causation` 就可能被"限定强度没变"掩盖。实测 `the shift could be attributed to drift`
→ L0。

### 5.5 绝对化词是独立检查

`absolutizers`（`completely/entirely/always/完全/彻底/无一例外`）单独成表：hedge 词全在，新增绝对化词仍是 error
（`absolutizer_added`）。因为"限定词守恒"不等于"主张守恒"：`may be necessary` 与 `may be completely necessary`
的 hedge 都在，后者多了一层无条件断言。实测 `prove … completely necessary` → `absolutizer_added / error`。

### 5.6 「登记」通路有一道缝（诚实记录）

设计意图：确实要升降强度时，在修改记录里登记，核验器把 error 降为 warning。实现判断"已登记"的依据是
`entry["type"]` 属于 `hedge/strength/claim_strength`、或 `entry["also"]` 含这三个词、或 `entry["notes"]` 里出现
`hedge`/`强度`。问题在于：`resources/change_types.json` 的受控词表里没有这三个 code（用了先触发 `bad_type`），
而文档化的 `polished.json` 只有 `type` 与 `reason`。实测：

| 记录写法 | 结果 |
|---|---|
| `{"type":"register","reason":"强度 L3→L4，理由…"}` | `claim_strengthened / error` |
| `{"type":"usage","reason":"x","notes":["强度 L3→L4，…"]}` | `claim_strengthened / warning` |
| `{"type":"usage","reason":"x","also":["strength"]}` | `claim_strengthened / warning` |

也就是说，**写在 `reason` 里的强度说明不改变判定**，只有走 `notes`/`also` 才行。实际效果是强度变化基本按"未登记"
处理（`delta == 1` 仍 warning，`delta >= 2` 恒 error）。本文不掩饰：在这个版本里，强度升级的默认结论是"不许"，
而不是"登记即可"。

---

## 6. 核心机制四：相关 / 因果 / 条件，与方向词净转移

### 6.1 三张表分开，因为回答三个不同问题

`resources/claim_links.json` 给三组独立标记：`causal`（`cause/lead to/due to/therefore/导致/因此`）、
`correlational`（`associated with/correlated with/与…相关`）、`conditional`（`only if/unless/at most/只有/
除非/至多`）。分开是因为保真要求不同：相关说成因果是**放大结论**，因果说成相关是**缩小结论**，丢掉条件是
**放宽适用范围**——严重度与修法都不同。同一个词可同时出现在阶梯与关系表（`associated with` 既在 L3 也在
`correlational`），这不是冗余：两条通道各自判断，才能在"限定强度没变"的句子里抓到"相关被写成因果"。

### 6.2 单向 error，反向 warning

原文只有相关、改文出现因果 → `correlation_to_causation`，**error**（`claim_links.json` 的 `C1` 称它是
"single most damaging polish defect"：它改变了研究到底证明了什么）。原文因果、改文降为相关 →
`causation_downgraded`，**warning**：可能是一次合理修正，但仍改变了语义。原文有条件、改文没有 →
`conditional_removed`，**error**：条件承载主张范围，丢了就成无条件断言。实测 `is only correlated with eclipse
duration` → `causes the eclipse duration` 得 `correlation_to_causation / error`；`Only if the gain is tuned …`
→ `… when the gain is tuned` 得 `conditional_removed / error`。

`C5` 还有一条容易漏的规则：`therefore/thus/hence/因此/从而` 也算因果标记。给一个本来的顺序句加"因此"，就是在
制造因果主张——看起来只是"加了个过渡词"。

### 6.3 方向词净转移只做弱信号（human_review）

`direction` 收 `increase`（`rise/higher/improve/增加/升高`）与 `decrease`（`fall/lower/reduce/降低`）。判据不是
"某个词变了"，而是**净转移**：`up = 原文 increase 数 − 改文 increase 数`，`down` 同理；若 `up > 0 且 down < 0`
或 `down > 0 且 up < 0` → `direction_flip_suspected / human_review`。实测 `falls from 12.7 km to 3.4 km` →
`rises …` 命中该 code。

为什么只报不判：机器不知道"比较对象"是什么。`improves accuracy` 与 `raises error` 词面同属 increase，语义相反。
做成 error 会大量假阳，不报会漏掉最危险的反转，所以把它放在 `human_review` 这一档。

---

## 7. 核心机制五：术语表驱动的一致性

### 7.1 种子只做预填，必须人工确认

`resources/terminology_seed.json` 有 108 条跨学科种子术语与 28 组写法对。`glossary.py` 把命中种子的候选行预填
`zh` 并给 `locked: true` 作为**建议**（`glossary_work.json` 的 `source` 区分 `seed` 与 `candidate`）；真正生效的
是手写的 `$WORK/glossary.json`。

为什么不直接锁种子：一旦锁定，`check_terminology()` 在**每一处出现位置**检查它——锁定写法之外的变体一律
`term_variant_present / error`，锁定形式出现次数不得少于原文（`term_missing / error`）。一个错译名不是"一处小错"，
而是**把全文正确的写法判成错误**，并压着 `term_consistency_rate`（`overall` 权重 0.10）一起下降。这就是"锁错译名
比不锁更糟"的机制，不是一句提醒。种子里本就有一词多义：`bias`（偏倚/偏差）、`yield`（产率/收率）、
`performance`（性能/表现）、`reviewer` 与 `referee` 都译"审稿人"，必须由 run 按领域决定。种子表的 `S2` 还有
反向纪律：**不要锁定原文没用的术语**——从未出现的锁定行只会制造假阳。

### 7.2 `count_form` 的词间分隔符是必需的

`count_form()` 把写法拆词、用 `\s+` 连接，并对 ASCII 加 `(?<![A-Za-z])`/`(?![A-Za-z])` 边界，**不用**可选的
`[\s\-]?`。实测 `count_form("data set", "the dataset was split") = 0`、`count_form("data set", "the data set was
split") = 1`。若分隔符可选，`data set` 会命中 `dataset`——而 `dataset` 正是锁定的最终写法，两组计数互相污染，
变体检查会永远报假阳（或永远报不出真阳）。连字符变体不在这里混算，由 `spelling_variants` 单独负责。

### 7.3 写法一致性是"一致性检查"，不是"正确性检查"

`spelling_variants` 的 28 组对含 UK/US（`analyse/analyze`、`modelling/modeling`）、连字符
（`dataset/data set`、`state-of-the-art/state of the art`）、缩写式（`p-value/p value`）。`V1` 明写：两种写法
都对，混用才是缺陷。`spelling_audit()` 因此只做三件事：数两种写法各几次、报多数写法、列出少数写法位置（最多
6 处）；各占一半时**不选**（`V3`："两种写法各半，无法判定；请人工指定"）。级别是 `warning`，进
`glossary_todo.md`，不直接改文。

### 7.4 缩写首现的三类问题

`abbreviation_audit()` 报 `never_expanded`（全篇无全称展开）、`expansion_repeated`（全称重复展开）、
`abbr_before_definition`（缩写早于定义）。第三类实现粗糙：比较的是 `locator` 字符串而非严格位置序（代码注释
承认"靠 locator 字符串无法严格排序"），因此只能提示"需人工确认"。这可接受：误报的代价是看一眼，漏报的代价是
审稿人挑刺。

---

## 8. 核心机制六：修改记录即证据

### 8.1 未改动的句子也要留痕

`assemble.py` 的 `collect_edits()` 为**每一个**有改文的单元（含逐字未改的）产出一条 `edits` 记录；未改句 `type`
默认 `no-change`，`reason` 默认"逐字保留：原文在该文体下无硬错误，按最小编辑原则不动"。`changes.md` 有一节
"未改动的句子（也留痕）"。三个理由：① 审稿人要区分"漏改"与"故意不改"，两者在成品里长得一样；② 覆盖度与
最小编辑统计需要分母；③ `no-change` 本身是决定，也要理由（`change_types.json` 的 `T2`："I did not touch it
is also a decision"）。对应两条检查：`nochange_record_missing`（warning）与 `no_edits_made`（warning，整篇零
改动——可能确实没有硬错误，也可能漏改，需回读确认）。

### 8.2 `original` 必须逐字复制：`original_mismatch` 挡的是什么

`polished.json` 可带 `original`。`check_edit_record()` 拿它与 `units.json` 原文比，不一致报 `original_mismatch /
error`，文案是"原句必须逐字复制，不许凭记忆重写"。它挡的不是手误，而是**证据链脱钩**：如果 `original` 是凭记忆
重写的，那么 `similarity`、`diff`、`reason` 全建立在模型记忆上，核验器看上去还在比对，实际比的是两段生成文本。
这条链一断，"逐处复核"就不成立。`selftest.py` 的 `D13` 专门注入这个缺陷。

一处必须说明：比较用 `norm_ws()`（空白归一），所以"逐字"的准确含义是**除空白外逐字**；换行与连续空格不触发，
字符级改动触发。

### 8.3 `type` 必须是受控词表

`resources/change_types.json` 只有 8 个 code：`grammar`、`usage`、`register`、`terminology`、`clarity`、
`cohesion`、`format`、`no-change`；`bad_type` 是 error。封闭表的用途是可审计（`T1`：一条记录一个主类型，次要
类型放 `also`）：第三方可以数出"12 处语法修正、3 处术语统一、0 处语域改动"，也能立刻发现一种伪装：
`type=grammar` 但相似度只有 0.4（`type_mismatch` 抓，`T3` 原文是"标签说是局部修错，差异说是重写"）。强制的还有
`reason`：改动句缺 `type` 报 `type_missing`、缺 `reason` 报 `reason_missing`，都是 error；
`edit_record_completeness`（权重 0.05）是"改动句同时有 type 与 reason 的比例"。

---

## 9. 增益如何被度量，而不是被声称

### 9.1 `compare.py` 的口径

它回答一个可核验的问题：**同一份原文、同一套检查、同一份术语表下，两份改稿的失败项与指标各是多少。** 实现上把
`units.json` 与 `glossary.json` 复制进临时目录，分别配两份 `polished.json` 各跑一次 `verify.py`，输出
`comparison.json`/`comparison.md`：`metrics` 逐项对照、`metric_deltas`、`finding_codes` 逐 code 差值、
`hard_defects`（blocking + error 计数）。它的 `statement` 是固定文案："这是「没改坏」的对照，不覆盖「改得是否
更好」——后者需要人工或平台评审。"`limits` 还有一条纪律：不得把合成的弱基线说成平台基线。

### 9.2 为什么"没改坏"可测，"改得更好"不可

"没改坏"是**守恒关系**：原文的量集合 = 改文量集合；引用集合不变；每个单元限定等级不升；否定标记不消失。守恒
关系可在字符串上判定，结果与判定者品味无关，因此可复算、可对照、可交第三方。"改得更好"是读者反应，需要目标
期刊语料、审稿人偏好、领域惯例；没有机械判据，`verify.py` 就明确不测（`limits` 第 4 条）。把评估做成"看起来
更专业"的打分，只会把不可测的东西伪装成指标。

### 9.3 `examples/baseline_naive.example.json` 是什么、不是什么

它是一份**手写的合成示意**，用来演示"模型被告知 make this read better、但没有任何守恒约束"时输出长什么样。它的
`note` 写得比任何转述都清楚：*ILLUSTRATIVE BASELINE — NOT the platform's baseline and NOT a real agent run …
Do not cite it as a measured baseline.* 它在样例里制造的事故可以逐条对上 code：`U0005` 把 `12.7 km` 写成
`12.8 km`（`number_missing`/`number_fabricated`）、`U0009` 丢 `[12,13]`（`citation_missing`）、`U0020` 删
`No`（`negation_lost`）、`U0021` 把 `Figure 3` 写成 `Figure 4`（`xref_missing`）、`U0023` 把 `may … remains
unclear` 改成 `will … although`（`uncertainty_lost / blocking`；因为 L1 分支提前返回，不会再报
`hedge_removed`）。

它**不是**平台基线、**不是**真实运行产物、**不是**任何"优于"结论的依据。它唯一的用途是让 `compare.py` 的对照在
一个具体输入上可复现：方法需要示例，示例不能冒充测量。

### 9.4 `overall` 是什么，不是什么

`metrics.overall` 是 8 项固定加权：`coverage_rate` 0.30、`number_preservation_rate` 0.15、
`hedge_preservation_rate` 0.15、`citation_preservation_rate` 0.10、`xref_preservation_rate` 0.10、
`term_consistency_rate` 0.10、`negation_preservation_rate` 0.05、`edit_record_completeness` 0.05。它是
**内部汇总**，不是平台评分（`verify_report.md` 的指标表直接写着"加权综合（不是平台评分）"）。权重是设计判断
（覆盖最重要，其次数值与限定），不是统计拟合结果；换一套权重，数值就变。引用 `overall` 时必须带这句，否则就是
把设计参数当测量结果。

### 9.5 判定归属表

| 结论 | 归属 | 依据 |
|---|---|---|
| 覆盖完整、每个 required 单元有改文 | 机械 | `coverage_missing`、`coverage_rate` |
| 数值/单位/引用/交叉引用/公式未变 | 机械 | 多重集比较 |
| 限定等级未升、L1 未消失、否定未丢 | 机械（信号级） | 词表判定 |
| 相关/因果/条件未互换 | 机械（信号级） | `claim_links` 三张表 |
| 术语写法全篇一致 | 机械 | `count_form` + `check_terminology` |
| 改动是"编辑"而非"重写" | 机械（阈值） | `difflib` 相似度 0.60/0.30/0.75 |
| 这处该不该改 | 人工 | `human_review` 与 `reason` |
| 改后的语法是否正确 | 人工 | 无句法分析器（`SKILL.md` 13.1） |
| 是否更像同行写的、文采是否提升 | 人工 | 无语料、无判据 |
| 强度变化是否有理由 | 人工 | 登记通路见 5.6 的缝 |

---

## 10. 与已有做法的关系与边界

**通用写作助手 / 语法检查器**：优化可读性与流畅度，输出"更好的句子"，没有原句 vs 改句的守恒账本。本方法不比
流畅度，比的是它们不承诺的那件事：改完后数值、引用、限定强度是否与原文一致，理由是否落盘。反过来说，本方法在
流畅度上不会超过通用助手——它被"最小编辑"约束住了。

**翻译工具**：润色不是翻译。流程里 `translate` 与 `required` 是两个字段：参考文献节 `required=false`、
`translate=false`，不计覆盖、不要求改。若输入是"先翻译再润色"，`SKILL.md` 第 8 节要求先翻译再进本流程，并在
`reason` 里区分两类操作——翻译会同时触发 `rewrite_not_edit` 与受保护 token 丢失，混在一次改动里两个信号都失真。

**人工润色 / 编辑**：人工是唯一能判断"这处该不该改"的角色，本方法不替代它。它提供两样人工不便规模化提供的东西：
机械红线（守恒、覆盖、记录完整性）与逐句可复核的台账。分工是机器守"不许改坏"，人守"该不该改"；`human_review` 档
（否定辖域、极性动词互换、方向词净转移）就是交回给人的那部分。

**明确不解决**：不发现语法错误、不判断语法改得对不对；不判断研究结论是否为真、不重算数据；不联网核验
DOI/作者/年份；不做图像理解（图内文字不构成证据）；不评估文采、不做语料比对；不区分 `significant` 的统计义与
幅度义；不做 Office 排版与格式转换。

---

## 11. 设计取舍的代价（诚实清单）

### 11.1 词表判定不可避免有假阳与假阴

词表只看词形，不看句法辖域，两类错误都实存。实测假阳：

- `"该结论不可能成立"` → hedge 命中 L2「可能」（同时否定命中「不」）；句子的实际强度是"断言不可能"。
- `"结果不完全一致"` → `absolutizer` 命中「完全」；实际语义是"部分一致"，不是绝对化。
- `"the fit is not completely adequate"` → 命中 `completely`。

第一个假阳的后果很具体：如果改文改成"该结论成立"，`hedge_removed` 可能不触发（原文 L2 被否定"抵消"了）；如果
保留"不可能"，又可能被当成 L2 已守恒。这类句子上的强度结论只能当信号，`human_review` 出口就是为它们留的。

假阴同样存在：词表之外的限定表达（5.2 的 `necessary` → `essential`）不会被识别，限定守恒检查可能"通过"
而实际限定已变。资源文件的 `P5`/`R7` 都承认：词表是可维护的近似，不是完备描述。

### 11.2 对中文句法辖域覆盖弱

英文的 `not … because`、`only if`、双重否定，中文的"不/未/非/无"与"未必/不见得/并非"的辖域差异，都需要句法分析。
当前实现是**子串匹配 + 少量假朋友排除**（`not only`、`不仅`、`不但`、`无不` 等），能挡住最常见误报，挡不住辖域：
否定辖域缩小只报 `negation_scope_reduced / human_review`，不自动判错（`negation_lexicon` 的 `N6`："counts
negators, does not resolve their scope"）；中文短限定词会命中更长组合（11.1 的「不可能」）；中文 `显著` 与英文
`significant` 一样兼有统计义与幅度义，词形无法区分。这是本方法最实质的能力上限，也是 `SKILL.md` 13.3 的由来。

### 11.3 对表格内文字与双栏 PDF 的段落恢复有限

`polishlib.reflow_lines()` 的判据只有一条：上一行没有句末标点、下一行不是列表项/标题/图表题注，就合并。它不是版面
分析：**双栏**下三个 PDF 后端给的都是阅读顺序的近邻而非真正栏分离，左栏末句可能与右栏首句粘成一段；**跨页**处段落
被截断，函数不知道下一页开头是续句；**表格单元格**没有对应 `kind`（`classify_paragraph()` 只有 heading/caption/
formula/body 四类），表格文字会作为 `body` 进入 `required` 单元，于是可能被"润色"。`SKILL.md` 第 8 节因此要求
人工核对 `units.md` 的错序。`reflow_lines` 的注释里有一句判断值得引用："无法判断时宁可多分段——错的段落边界比
碎段落更难发现。"代价是碎段落，收益是错误可见。

### 11.4 900 秒预算下的覆盖策略

预算是 64 次请求 / 900 秒 / 单响应 16384 token（含推理）。脚本总耗时在秒级，几乎全部预算花在改稿上
（`SKILL.md` 第 7 节记作 <3 秒；`docs/USAGE.md` 第 3 节有逐脚本实测）。策略是**用覆盖换安全**：每批 8–12 个
`required` 单元（少于 8 浪费请求，多于 12 容易被单次响应挤掉后半段）；先跑通 ①→⑤ 落盘一版再扩大范围；大材料先用
`--max-pages`/`--max-units` 跑全链路再逐批扩大。

**这里有一条必须说清的代价**：截断发生在 `extract.py` 内部，被截掉的内容不会出现在 `units.json` 里，核验器因此
看不见它们——`partial` 不会自动出现。所以用过截断参数时，必须在 `status_reason` 里写明"材料被截断、范围是
前 N 页/前 N 单元"，否则"看起来完整"就是一次误导。正常路径下覆盖缺口是可见的：`coverage_missing` 是 blocking，
`assemble.py` 在覆盖不全时把 `status` 降为 `partial`；`blocking` 未清零降为 `failed`，`error` 未清零降为
`partial`——状态由核验决定，不由乐观决定。

### 11.5 其余代价

- **`pid` 跨 run 不稳定**：顺序编号，材料集合或截断参数一变就整体移位（3.1）；跨 run 引用必须带 `source_sha256` 或 `locator`。
- **模式表需要维护**：23 条正则、顺序即语义；改顺序或改单位枚举都要重跑 `scripts/selftest.py`（33 项），否则会像 3.2 那样在未收录标签上悄悄断错句。
- **最小编辑限制改善幅度**：本方法不会把一段平庸摘要改得漂亮，只把它改对、改安全。追求"读起来明显更好"的需求
  应当用别的方法——但那时得不到守恒账本。
- **图注拆分**：`Figure 3. Error …` 会被拆成两个单元（3.2 实测）；缓解是段级 `classify_paragraph()` 已把整段判为
  `caption`，两单元都保留 `caption` kind，不会当正文改，但逐句台账会多一行、`locator` 的 `s.1`/`s.2` 会分开。
- **自述不可代替核验**：`reason` 只是"存在性检查"的对象；证据是 `verify.json` 的 `findings` 与 `edits.jsonl`。

---

## 结语

这套方法的产出不是"更好的文章"，而是**一份可以被别人复核的改动**：每个改动有原句、改句、受控类型、理由与相似度；
每个未改动句有留痕；每个受保护 token 有守恒检查；每个存疑处有 `human_review` 出口；每个结论都标了它是机械证明的
还是需要人读的。

它测不了文采，也不假装能测。把这一点写进 `limits`、写进核验报告、写进本文档，是这个方法的一部分：**一个不肯说
自己测不了什么的方法，它的"通过"也不值得相信。**
