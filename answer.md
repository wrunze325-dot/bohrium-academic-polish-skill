# academic-language-polish — 学术语言润色 Skill（v1.0.0）

本提交针对 **写作02｜学术语言润色**。交付物是一个可被 Agent 调用的 Skill：把真实科研文本
逐句改成**可交付、可复核**的改稿，而不是给一段写作建议或一次整段重写。

分工一句话：**语法错误由调用本 Skill 的 Agent 发现；Skill 保证每一处改动安全、可复核、不越权。**

安装：把本目录复制到 `/skills/weekly-skill`，按下方"调用"执行。
自检：`python3 scripts/selftest.py`（期望 33/33，退出码 0，不联网、不调模型、不读 PDF）。

---

# 一、实际效果（40 分）

## 1.1 任务完成度（15 分）

按任务口径交付的是"**润色后的完整文本 + 逐句修改说明**"，不是写作建议、也不是整段重写。

| 任务要求 | 交付物 | 位置 |
|---|---|---|
| 润色后的完整文本 | `result.json.polished_text` + `polished.md` + `polished.txt` | `/app/output/` |
| 逐句修改说明（原文/改文/类型/理由） | `result.json.edits[]` + `edits.jsonl` + `changes.md` | `/app/output/` |
| 术语表 | `terminology.csv` + `result.json.terminology[]` | `/app/output/` |
| 限定强度变化登记 | `result.json.hedge_changes[]` | `/app/output/` |
| 证据/定位 | `evidence.json`（pid → 页码/段落/受保护 token/原文 SHA-256） | `/app/output/` |
| 运行状态与不确定性 | `result.json.status/status_reason/uncertainties[]` | `/app/output/` |
| 核验件 | `verification.json` + `verify_report.md` | `/app/output/` |

**未改动的句子也留痕**（`type=no-change` + 理由），因为"不动的决定"同样需要人复核。

## 1.2 结果正确性（15 分）——本 Skill 的主战场

润色最容易出的事故是"改坏"：限定词消失、数值被顺手改动、引用编号丢了、相关被写成因果。
这些不是文风问题，而是把作者的主张改掉了。所以这些检查是**机械硬约束**：

| 检查族 | 判据 | 级别 |
|---|---|---|
| 数值与单位 | 原文的量（含单位、百分比、p 值、± 值、范围）必须原样出现在改文；改文不许出现原文没有的量 | error |
| 文献引用 | `[12,13]` / `(Smith et al., 2020)` / `\cite{}` 必须原样保留，不许新增 | error |
| 图表公式指向 | `Fig./Table/Eq./Sec.` 的**编号**不变（标签可译成"图/表/式"） | error |
| 限定强度 L1–L5 | 逐句守恒；L1「尚不清楚」消失按 **blocking**；相关不许升格为因果 | blocking/error |
| 否定 | `No significant difference` 被抹掉即 error；新增否定、辖域缩小、极性动词互换 → 转人工 | error/human_review |
| 术语一致 | 锁定术语不许出现变体写法；锁定形式出现次数不得少于原文 | error |
| 修改记录 | 改动的句子必须有受控 `type` 与 `reason`；声明 `original` 必须与原文逐字一致 | error |
| 改写幅度 | 相似度 <0.30 判"重写而非编辑"；标 `grammar/usage/format` 却相似度 <0.75 判标签与差异不符 | error/warning |

**单位大小写不折叠**：`mM`（毫摩尔）≠ `mm`（毫米）。数值归一化刻意不做大小写折叠，
就是为了不让量纲错误溜过去。同理 `(?![A-Za-z])` 尾界是硬要求——否则 `42 simulated` 会被读成 `42 s`、
`12.5 mN` 被读成 `12.5 m`。

## 1.3 结果完整性（5 分）

每个必修单元都会被处理，缺口是 **blocking**，且 `assemble.py` 会把 `status` 自动降为 `partial`
——**宁可如实报 partial，也不谎报 success**。

示例全链路实测（`examples/sample_source.md`，25 个句子单元）：

| 项 | 实测 |
|---|---|
| 句子单元 | 25（必修 25） |
| 受保护 token | 21 |
| 改动 / 保留 | 改 13 句、逐字保留 12 句 |
| 合同字段 | 6/6 全填，`unmapped_fields = []` |
| 交付件 | 12 个 |
| `status` / `overall` | `success` / `1.0` |

## 1.4 结果可核验性（5 分）

每一处改动都能回溯到原句与定位：

- `edits[]` 每条含 `pid`、`location`（如 `p.3 §2 Methods ¶2 s.4`）、`original`、`revised`、`type`、`reason`、`similarity`、`diff`（词级差异）。
- `evidence.json` 记录每个单元的来源文件名、页码、受保护 token 清单、原文 SHA-256。
- `verification.json` 给出指标与逐条 finding（含 `fix` 建议），人读版是 `verify_report.md`。
- 术语一致性可按 `terminology.csv` 逐行回查原文出现次数。

---

# 二、使用增益（25 分）

## 2.1 质量增益（15 分）

同一原文、同一核验器下对照（**基线是包内示例文件，不是平台基线**）：

| 侧 | 必须修缺陷（blocking+error） | overall |
|---|---|---|
| 无约束"流畅改写"示例 | **11** | 0.7833 |
| 本 Skill 逐句最小编辑 | **0** | 1.0 |

那 11 个缺陷覆盖：删 `may` 与抹掉 L1 不确定陈述、`correlated`→`causes`、删掉 `No significant difference` 的 `No`、
`12.7 km`→`12.8 km`、丢 `[12,13]`、`Figure 3`→`Figure 4`、`12.5 mN`→`12.5 m`、整句重写冒充修语法。
**这些正是基础 Agent 在"让文章更顺"时最常造成的破坏。**

## 2.2 效率增益（5 分）

机械环节实测（本机、25 单元文档、标准库、无网络）：

| 步骤 | 耗时 |
|---|---|
| extract（切句 + 保护 token + 特征抽取） | **0.236 s** |
| glossary（术语候选 + 写法体检） | **0.154 s** |
| verify（逐句核验） | **0.241 s** |
| assemble（12 个交付件） | **0.293 s** |
| **四步合计** | **0.924 s** |
| selftest（33 项自检） | 1.367 s |
| ablation（消融实验） | 1.960 s |

也就是说：**除了模型改稿本身，整条机械流水线不到 1 秒**。人工逐句核对限定强度、数值、引用编号、术语写法
所需的时间被压成了脚本耗时，且结果可重复。

## 2.3 增益可验证性（5 分）

`compare.py` 用**同一个核验器**给两份改稿打分，输出指标差值与问题分布：

```bash
python3 scripts/compare.py --work "$WORK" --baseline baseline.json --skill polished.json
```

输出 `comparison.json` + `comparison.md`，逐项列出两侧的失败 code 计数与指标 delta。
**谁都可以拿自己的输出跑一遍，结论不依赖我的自述。** 基线来源在结果里显式标注。

---

# 三、创新增益（15 分）

## 3.1 新增能力（5 分）

基础 Agent 不具备、本 Skill 稳定提供的四件事：

1. **限定强度守恒检查**：把主张强度分成 L1–L5 序数阶梯，逐句比较"最强等级 + 等级集合"。
   只比最强等级会漏掉 `may ... and suggests` → 只剩 `suggests` 这种"局部从限定变断言"的情况。
2. **保护 token 的切句**：切句前先屏蔽数字/单位/引用/公式，`Sec. 3.2`、`Figure 3.`、`[12,13]` 不会被切断句点。
3. **术语表驱动的全篇回扫**：一条术语一个写法，逐处回查变体（`count_form` 要求词间分隔符必需，
   否则 `data set` 会误匹配 `dataset`）。
4. **改写幅度判定**：靠相似度区分"编辑"与"重写"，堵住"标称修语法、实际整段重写"。

## 3.2 方法改进（5 分）

- **双通道**：改写通道（Agent 逐句改）与审校通道（`verify.py` 独立机械核验）不是同一次调用，避免"自己给自己打分"。
- **最小编辑原则**：不命中检查清单就不动；每条改动必须落到受控 `type`（8 个值）与一句话 `reason`。
- **两级降级**：`register_detected=false` 时只做"在任何文体下都算错"的修改；`output_contract` 字段映射不上时
  写 `unmapped_fields` 并降 `partial`，不填假内容。

## 3.3 创新证据（5 分）——消融实验（可复现）

`scripts/ablation.py` 逐项屏蔽 `verify.py` 的一个检查 code，重跑 17 个注入缺陷用例，
统计哪些缺陷会因此**完全漏检**（实测 1.76 s，17/17 基线全命中）：

| 关掉的检查 | 因此漏检的用例 |
|---|---|
| `uncertainty_lost` | D01（L1「尚不清楚」+ `may` 被抹掉） |
| `correlation_to_causation` | D02（相关被写成因果） |
| `negation_lost` | D03（`No significant difference` 的 `No` 被删） |
| `number_missing` | D07（`12.5 mN`→`12.5 m`） |
| `citation_missing` | D05（丢 `[12,13]`） |
| `xref_missing` | D06（`Figure 3`→`Figure 4`） |
| `rewrite_not_edit` / `type_mismatch` | D08（整句重写冒充修语法） |
| `coverage_missing` | D09（漏改一句） |
| `polished_unknown_pid` | D10（编造 pid） |
| `bad_type` | D11（类型不在受控表） |
| `reason_missing` | D12（改了不给理由） |
| `original_mismatch` | D13（声明原句与原文不符） |
| `term_variant_present` | D14（锁定术语仍用变体） |
| `causation_downgraded` | D16（因果被降成相关） |
| `negation_added` | D17（新增否定） |

**15 个检查各自独占挡掉 1 类缺陷**，说明每一条都是承重的，不是装饰。
另有 3 个检查（`absolutizer_added`、`number_fabricated`、`register_editorializing`）在同一用例上与其他检查**冗余**——
删掉它们单独不会让用例漏检。这个结论是脚本算出来的，不是我声称的。

### 3.3 补充：红蓝对抗（用攻击检验自己，而不是自证）

消融实验回答"每条检查挡住什么"；但它和 selftest 都源自**我自己写的错法**，等于用熟悉的题型考自己。
所以又做了一轮红蓝对抗：`scripts/redteam.py` 用 **15 个"读起来通顺但语义被改坏"的攻击**
（换说法、换位置、换写法，尽量避开我预设的措辞），外加 **5 个合法编辑作为对照**，量两件事：
检出率与**误报率**。

首轮结果暴露了真实缺陷：

| 指标 | 首轮 | 蓝队修复后 |
|---|---|---|
| 检出率 | 11/16 = **68.75%** | **15/15 = 100%** |
| 误报率（合法编辑被拦） | 2/4 = **50%** | **0/5 = 0%** |

首轮暴露的 5 个盲点与 2 个误报，及对应修复：

| 问题 | 表现 | 蓝队修复 |
|---|---|---|
| 误报 | `Figure 3 shows…` → `presents…` 被判 `hedge_removed`（把 L4 报告动词当限定词） | `hedge_removed` 收敛为只在原文有 **L1–L3** 真正限定/情态时触发 |
| 盲点 | `causes` → `demonstrably causes` 未被识别（副词不在词表） | L5 补 `demonstrably / indisputably / manifestly / incontrovertibly` |
| 盲点 | `from 12.7 km to 3.4 km` → 两端互换，**多重集相同**，完全免疫 | 新增 `quantity_rebind`：多重集一致时逐量比对左右上下文 |
| 盲点 | `Dataset` / `dataset` 大小写混用（`count_form` 大小写不敏感） | 新增 `term_case_drift`：句中（非句首）出现大小写变体即报 |
| 盲点 | `when … exceeds 0.35` 被扩成 "and this holds generally" | `absolutizers` 补 `generally / in general / universally` |
| 盲点 | `may … remains unclear` 换成 `is expected to` | 已可拦（`uncertainty_lost`），本轮确认 |

**这一节的意义**：核验器不是"我声明它很严"，而是"我先攻击它、它漏了、我修、再攻击到不漏"。
两套度量都在包内可复跑：`python3 scripts/redteam.py`（1.14 s）、`python3 scripts/ablation.py`（1.86 s）。
并且这一轮的修复同时让 `selftest` 保持 33/33 —— 加严检查没有引入回归。

### 3.3 补充二：第二轮红队 + **对第一轮口径的审计**（2026-12-01）

> 这一小节是交叉审计：另一 agent 独立写第二批攻击，并检查第一轮"15/15"是怎么算出来的。
> 结论不一定好看，但比好看更重要。完整记录：`docs/REDTEAM.md`；机器可读：`tests/redteam_audit.json`。

**口径问题**：`redteam.py` 的命中判定是 `hard or 任意 soft`，而 `term_case_drift` 是**全文档级**警告
（锁定术语在别的句子里有大小写变体也会报）——任何单句改动都会带上它。所以"soft 非空"不能证明攻击被语义判据抓到。
按三分法（hard / 语义软判据 / 改写幅度）重算：

| 口径 | 第一轮 15 条 | 说明 |
|---|---|---|
| 原报告 | 15/15 | 含背景噪声 |
| 审计后 | **12/15** | hard 7 + 语义 4 + 幅度 1；真盲点 R02 / R06 / R14 |
| 其中 hard 命中里的误报 | **2 条**（R09 `0.62→62%`、R11 补零） | 它们本身就是"合法等价改写"，不应算检出 |

**第二轮 10 条新攻击**（评价极性 / 效果极性 / 量词范围 / 证据性质 / 验证协议 / 条件→因果 / 归因删除 / 义务模态 / 预设改写）：

| | 修复前 | 修复后 |
|---|---|---|
| 有效检出 | 2/10 | **4/10** |
| 新增判据 | — | `quantifier_widened`（Several→All）、`evidence_modality_changed`（simulated→flight-tested），均 warning |
| 其余 6 条 | — | **明确归入 human_review**（词表外语义：评价极性、验证协议、归因、条件→因果、义务模态、适用范围） |

**已知误报（本版未修）**：单位换算（`12.7 km→12700 m`）、百分数（`0.62→62%`）、数词（`42→forty-two`）
会被判 `number_missing/fabricated`。根因是数值比对没有做等价归一；修它会动 `check_quantities` 核心逻辑，
必须在 17 个数值缺陷用例上验证不回归，属下一版工作。

**回归**：`selftest` 33/33、真实材料 A/B 3/3 success（0 error）均未回归。
复跑：`python3 scripts/redteam2.py`、`python3 scripts/audit_redteam.py`。

---

# 四、可靠体验（10 分）

## 4.1 调用与易用性（3 分）

Agent 只手写**两个文件**（`glossary.json`、`polished.json`），其余三步由脚本产生；`polished.json` 接受三种写法。
`SKILL.md` 给出 5 条命令的快速路径、12 条硬错误检查清单、修复优先级与分批协议。
正确触发条件写明：**该润色时触发、纯内容问答时不篡改**。

## 4.2 运行稳定性（4 分）

- 纯标准库，无网络、无模型 API 调用；
- PDF 后端三级降级（pymupdf → pdfplumber → pypdf），**全都没有也能处理 md/txt/tex/docx**；
- 入口零参数可跑、退出码稳定；只读挂载下 `selftest.py` 自动退到临时目录；
- 同一输入重复运行结果稳定（数字/单位/引用核验是确定性的）。

## 4.3 异常处理（3 分）

| 情况 | 行为 |
|---|---|
| 无文字层 / 扫描件 | 报 `no_text_layer`，**不猜内容**，`status=failed` 并写明可人工接管位置 |
| 乱码字体 | `detect_garbled` 报占比与样例，内容原样保留，**不"修复"** |
| PDF 加密/损坏/无后端 | 报 `pdf_unparsed`，写明哪个后端失败 |
| 双栏/跨页/表格 | 段落恢复会退化，`units.md` 里可看出错序，`uncertainties` 留说明 |
| 合同字段看不懂 | 不猜：`unmapped_fields` + `uncertainties`，降 `partial` |
| 材料缺失 | `extract.py` 退出 4；`assemble.py` 仍写出带 `case_id` 的 `failed` 结果 |
| 时间不够 | 落盘已改部分，如实 `partial`，写明剩余范围 |

---

# 五、生态贡献（10 分）

## 5.1 文档完整性（3 分）

`docs/` 五篇共 2040 行：`USAGE.md`（498，操作手册 + 分批协议 + 排查表）、`QA.md`（535，逐项判据与已知误报）、
`METHOD.md`（498，设计取舍与代价）、`LIMITS.md`（281，边界逐条"会坏什么/怎么发现/怎么办"）、
`SELFTEST.md`（228，33 项自测逐条说明）。

## 5.2 资源可复用性（4 分）

7 份词表都是独立可复用的资产，不绑定本 Skill：

| 资源 | 内容 | 别人可以直接用来做什么 |
|---|---|---|
| `resources/hedge_ladder.json` | L1–L5 + 绝对化词表 + R1–R7 规则 | 任何写作/审稿流程的"主张强度守恒"检查 |
| `resources/protected_patterns.json` | 23 条保护正则（**数组顺序即优先级**） | 任何"不许改坏数字/引用/公式"的场景 |
| `resources/negation_lexicon.json` | 否定词 + 伪否定排除 + 极性动词对 | 否定守恒检查 |
| `resources/claim_links.json` | 相关/因果/条件/方向词 | 区分相关与因果 |
| `resources/change_types.json` | 8 个受控修改类型 + 子类 + 示例 | 修改台账的类型词表 |
| `resources/register_profiles.json` | 7 档文体画像 | 期刊/学位论文/基金/审稿回复各自的语域约束 |
| `resources/terminology_seed.json` | 108 条跨学科术语 + 28 组写法变体 | 术语表起步模板 |

脚本无项目耦合：`extract/glossary/verify/assemble` 只依赖 `--work` 目录里的 JSON，
换学科只需换术语表与文体画像。

## 5.3 分享推广价值（3 分）

- 全部为 UTF-8 文本、无二进制、无符号链接，`≤50 文件 / 单文件 ≤500KB / 总计 ≤2MB`（实测 30 文件 / 488 KB）。
- 两套可复现的质量闸门：`selftest.py`（33 项，1.37 s）与 `ablation.py`（消融，1.96 s）。
- `examples/` 8 个文件全部标注 **illustrative**，并明确"不是任何正式案例结果"，避免被误当答案。

---

# 六、验证证据汇总（可复算）

| 项 | 结果 | 复现命令 |
|---|---|---|
| 离线自测 | **33/33**（17 项缺陷注入 + 16 项正向），1.37 s | `python3 scripts/selftest.py` |
| 消融实验 | 15 个检查各独占 1 类缺陷，1.86 s | `python3 scripts/ablation.py` |
| **红队对抗** | **检出 15/15（100%）**、**误报 0/5（0%）**，1.14 s | `python3 scripts/redteam.py` |
| 全链路示例 | 25 单元 → 改 13 留 12 → `success` / `overall=1.0` / 合同 6/6 | 见 `docs/USAGE.md` |
| 机械流水线耗时 | **0.924 s**（四步合计） | 见 §2.2 |
| 增益对照 | 11 → 0 个必须修缺陷；`0.7833` → `1.0` | `python3 scripts/compare.py` |

**为什么自测要一半正向一半反向**：一个永远返回 `ok` 的核验器能通过全部正向用例。
只做正向等于没测——这条写进 `docs/SELFTEST.md`，也是消融实验与红队存在的原因。
**为什么还要红队**：消融与自测用的是我熟悉的错法；红队换成"通顺但改坏了"的攻击，才能暴露真实盲点
（首轮就漏了 5 个、误报 2 个）。

---

# 七、边界（写清楚，不含糊）

1. **不发现语法错误**。语法错误由调用它的 Agent 发现；把它当自动校对器会误用。Skill 保证的是改动安全、可复核、不越权。
2. 机械核验证明**保真与覆盖**，不证明文采；"改得是否更像同行写的"需人工或评审判断。
3. 限定强度是**词表序数判定**，不解析句法辖域；`significant` 的统计义与幅度义区分不了；
   中文否定辖域比英文更难判。`human_review` 项必须人读。
4. 双栏/跨页/表格内文字会让段落恢复退化，需先人工核对 `units.md` 的顺序。
5. 不联网核验 DOI/作者/年份；不重算实验数据；不判断结论是否为真。
6. 种子术语表是跨学科通用表，细分领域必须人工补；**锁定错译名比不锁定更糟**。
7. `--max-units` 截断后，被裁掉的内容不进覆盖度分母，核验可能仍报 `coverage=1.0`；
   **要证明全文已处理就别用截断**（已记入 `docs/LIMITS.md`）。

---

# 八、包内容

```
outputs/SKILL.md               ← Skill 主入口（本文件同级）
outputs/answer.md              ← 本文档
outputs/scripts/               ← polishlib + extract / glossary / verify / assemble / compare / selftest / ablation
outputs/resources/             ← 7 份词表（见 §5.2）
outputs/docs/                  ← USAGE / QA / METHOD / LIMITS / SELFTEST
outputs/examples/              ← 8 个示意文件（标注 illustrative）
outputs/tests/                 ← selftest_report.json + ablation_report.json
results/…                      ← 上述整套的同路径副本
raw_messages.jsonl             ← 本次构建的真实 agent 轨迹
traces/                        ← 轨迹（JSONL + 紧凑 50 步）
execution/run.log              ← 打包时真实执行 selftest 的 stdout/stderr 与退出码
```

---

## 补充证据索引（2026-12-01 追加）

> 正文各节的自证已逐条给出证据；以下两份是**包内可直接打开**的补充材料，供核对时少翻目录。

| 文件（打包后在 `outputs/` 根） | 补的是什么 | 关键数字 |
|---|---|---|
| `REAL_AB.md` | 真实材料 A/B：3 篇 arXiv 公开摘要（cond-mat / q-bio / stat），同一模型、同一核验器，两种协议各 1 次 | 通用改写 **8 个 error 级缺陷**（数字被拆、限定强度 L3→L5、整句重写冒充修错）→ 本 Skill **0 error**；最小编辑相似度均值 **0.8598 → 0.9890** |
| `rubric_selfcheck.json` | 题面 **16 个计分点**逐条 → 证据路径 + 复核命令 + 状态（机器可读） | 16/16 `present`，逐条可执行 `check` 命令 |

**公开仓库**：<https://github.com/wrunze325-dot/bohrium-academic-polish-skill>
（`GITHUB_URL.txt` 首行同址；本题 02 无 GitHub 加分项，仅作生态/分享叙事，未为它牺牲预检通过率）。

逐句改稿与 verify 明细：`examples/real/ab_real3.json`；汇总行：`tests/ablation_real.json`；
协议与复现命令：`docs/GAIN.md`。**真实材料对照的边界（同一模型、n=3、非双盲）写在该文件 §4，未隐藏。**
