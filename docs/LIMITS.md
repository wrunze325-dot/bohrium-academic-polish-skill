# LIMITS.md — 已知限制登记册

本文件登记这个 Skill（`academic-language-polish` v1.0.0）**做不到**、**会误判**、**只能部分做到**的地方。
每一条按同一个格式写：**什么会坏 → 怎么发现 → 怎么办**。这里不写"能力介绍"，只写边界；
判断某个 finding 是否可信时，逐 code 的细节查 `docs/QA.md`。

文中"实测"指同一 checkout 在作者本机（Windows，Python 3.11.9）跑出来的结果，探针输入是临时构造的
小样本，不是任何正式案例。指标口径见 `docs/QA.md` §3。

---

## 1. 机械判定的覆盖边界

### 1.1 机器能查什么

`scripts/verify.py` 只做"原文 vs 改文"的可判定比对，检查族如下（实现都在 `verify.py` 的 `check_*` 函数里）：

| 检查族 | 判据（finding code） | 级别 |
|---|---|---|
| 数值与单位 | `number_missing` / `number_fabricated`（含单位、百分比、`p` 值、`±`、范围） | error |
| 文献引用 | `citation_missing` / `citation_added` | error |
| 交叉引用 | `xref_missing` / `xref_added`（`Fig./Table/Eq./Sec.` 的编号） | error |
| 公式片段 | `formula_missing` / `formula_added` | error / warning |
| 限定强度 | `uncertainty_lost` / `hedge_removed` / `claim_strengthened` / `claim_weakened` / `hedge_marker_lost` / `absolutizer_added` | blocking～warning |
| 否定与极性 | `negation_lost` / `negation_added` / `negation_scope_reduced` / `polarity_flip_suspected` | error / warning / human_review |
| 相关·因果·条件·方向 | `correlation_to_causation` / `causation_downgraded` / `conditional_removed` / `direction_flip_suspected` | error / warning / human_review |
| 术语写法 | `term_variant_present` / `term_missing`（只对 `glossary.json` 里 `locked` 的行） | error |
| 修改记录 | `bad_type` / `type_missing` / `reason_missing` / `type_mismatch` / `original_mismatch` | error / warning |
| 改写幅度 | `rewrite_not_edit`（相似度 <0.30）/ `major_rewrite`（<0.60）/ `length_out_of_range`（长度比 0.45–1.90 外） | error / warning |
| 覆盖度 | `coverage_missing` / `polished_unknown_pid` / `polished_duplicate_pid` / `no_edits_made` | blocking / error / warning |

这些检查的共同点：判据是**两段文本里可枚举的 token 与词表事件**。能用正则数出来的，才在这里；
数不出来的，一个都不在这里。

### 1.2 机器不能查什么

以下事项**没有任何机械判据**，`status=success` 不代表它们成立：

- **文采、流畅度、是否更地道**：没有语料库比对。`minimal_edit_mean_similarity` 与
  `mean_length_ratio` 只是"改动量"信号，不是质量分；`verify.py` 的 `limits` 明写这一点。
- **学术正确性**：结论是否过强、因果是否有实验设计支持、统计是否成立，全不判。
- **"这句话该不该改"**：`resources/change_types.json` 是修改类型分类，不是必要性判据。
- **译法是否最优**：跨语言场景只做 token 守恒，不判断"哪种译法更好"。
- **逻辑与论证结构**：段落顺序、论证链、章节衔接是否合理，不判。
- **是否像同行写的**：没有文体语料库，`resources/register_profiles.json` 只定义了"该文体不许出现什么"。
- **图内文字**：不做图像理解；图里的字不在正文或图注里就不构成证据，也不臆造。
- **原文本身就错的句子**：改文照抄同样的错误，全部检查仍会通过（下一节有实测）。

### 1.3 由此得到的正确读法

`status=success` + `overall=1.0` 的全部含义是：**覆盖到的必修单元都写了、受保护 token 与词表事件守恒、
修改记录齐全**。它不意味着"这段英文没有问题"。

`overall` 是 `verify.py` 里 8 项指标的加权和（权重见 `docs/QA.md` §3），是内部复核信号；
它既不是概率，也不是平台评分，不同稿件之间不可比。

---

## 2. 关键上限：本 Skill 不发现语法错误

这是最容易被误读的一条，单独成节：**语法错误是调用本 Skill 的 Agent 发现的，不是本 Skill 发现的。**
Skill 的职责是让每一处改动*安全、可复核、不越权*——保住数字、单位、引用、限定强度、否定与术语写法，
并把改动逐条记账。把它当自动校对器会直接误用。

**实现证据**：`scripts/*.py` 里没有语法分析器、没有语言模型、没有拼写检查。
`change_types.json` 里的 `grammar` 只是调用方**自报**的标签；`verify.py` 对 `grammar` 的检查只有三件事：
类型在受控表里、改了必须给理由、标成 `grammar/usage/format` 时相似度不得低于 0.75（否则 `type_mismatch`）。
它核对的是"记录与改动是否一致"，不是"改得对不对"。

**实测（反直觉但必须知道）**：在合成示例的正确改稿上，把
`The controller was tuned on a data set of 42 transfers...` 改成
`The controller is tuned on a data set of 42 transfers...`（Methods 时态错误），
`type=grammar`、`reason=时态改为现在时`。`verify.py` 返回
`status=success`，`blocking=0 / error=0 / warning=0 / human_review=0`，`overall=1.0`，零 finding。
**一个错误的"语法修正"可以拿满分通过。**

**零改动也能通过**：自测用例 P05（逐字不改、全部 `no-change`）只产生 `no_edits_made` 的 warning，
`blocking=0 error=0`。所以 `status=success` 不能读成"已校对"，只能读成"没有可机械判定的破坏"。

**怎么发现**：只能靠人读。看 `verify_report.md` 的"改动 N 句，未改 M 句"：
若 `changed=0` 而稿件里明明有主谓不一致、冠词缺失、逗号粘连，那就是漏改，不是"原文没问题"。
`changes.md` 里每条改动的 `reason` 也要人看——理由可以写得像模像样而改动是错的。

**怎么办**：调用方先用 `units.md` 逐句走 `SKILL.md` §4.3 的编辑清单（主谓一致、时态、冠词、逗号粘连、
悬垂修饰、搭配、术语、缩写首现、语域、标点），再跑 `verify.py`。
把"我发现的语法错误"与"verify 报的保真问题"当两条独立防线；后者永远替代不了前者。

**连带上限**：因为不判语法，本 Skill 也无法阻止"为消除 finding 把英文改坏"（`docs/QA.md` §7.8）。
`number_missing` 可以在改回病句后消失。交付前必须人读 `changes.md`，不能只看计数。

---

## 3. 词表方法的固有误差

整套判定是"正则/子串词表 + 序数等级"，不解析句法。误报和漏报都是设计内的，不是 bug 清单漏项。
逐条的误报排查见 `docs/QA.md` §8。

### 3.1 限定强度是序数词表，不解析辖域

`resources/hedge_ladder.json` 把主张强度分 5 级（L1 显式不确定 → L5 强断言）。
`verify.py` 比较的是**句内最强等级**与**各级标记是否整体消失**，它不回答"这个 may 管的是哪个从句"。

具体误报形态（均在本机实测过）：

1. **月份 `May`**：词表条目 `may` 关闭大小写敏感，`Samples were collected in May 2020.` 被判 `hedge_level=2`。
   若润色把日期改写为 `in spring 2020`，会报 `hedge_removed`（error）——原文根本没有情态限定。
2. **图注里的 `show`**：`Figure 3 shows the error distribution.` 被判 L4（`show` 在"强报告"级）。
   图注动词改写成 `presents` / `illustrates` 会报 `hedge_removed`（L4→0，error，实测）。
   图注里的 `show` 是"呈现"，不是主张强度标记。
3. **`significant` 统计义 vs 幅度义**：`statistically significant (p = 0.03)` 与
   `significantly higher` 都命中 L4，词表里只有一个 `significant`。检查器分不清"统计显著"与"幅度显著"，
   也不看 `p` 值。
4. **裸 `appear/appears` 被有意排除**：L2 只收 `appears to` / `appear to` / `appeared to`。
   `The data appear consistent.` 记为 L0，删掉 `appear` 不报——这是为了避免 `no regime appear`
   （意为 occur）产生假阳性而做的取舍，代价是漏掉这一类真实限定。
5. **排除表只有 4 条**：`may be due to` / `could be attributed to` / `as may be expected` / `可以认为`。
   其余情态习语照常计数；`may not` 同时命中 `may` 与否定标记；`can`、`would` 不在等级表里，完全不计。

**怎么办**：把 `claim_strengthened` / `claim_weakened` / `hedge_marker_lost` 当**信号**而不是判决；
在 `reason` 或 `uncertainties` 里写清"这是图注动词改写，不涉及主张强度"，登记为已知误报。
不要为了消 warning 把"presents"改回"shows"。

### 3.2 中文断句与繁体/异体字的偏差

- **中文按 `。！？；` 切句**：分号也切。实测 `方法见 3.2 节；结果见 4.1 节。` 被切成两个单元
  （`方法见 3.2 节；` 与 `结果见 4.1 节。`）。分号连接的两个分句本来是一句，拆开后跨分句的
  否定/限定辖域失去同句上下文，覆盖度分母也变大。省略号 `……` 不在句末集合里，不单独切。
- **英文 `et al.` 后的新句不切**：实测 `As reported by Smith et al. The next section summarizes.`
  仍是 1 个单元（`al.` 在缩写表里）。两句被当一个单元比较，改动其中一句可能连带压低相似度。
- **词表只有简体字**：实测 `顯著差異` 的 `hedge_level=0`、`證據有限` 为 0、`無顯著差異` 的否定标记为空。
  后果有两个方向：一是**漏报**——繁体稿里作者的不确定性与限定可能整体不被识别，`uncertainty_lost` 不会触发；
  二是把繁体转成简体这一合法操作会制造 finding：原文 `無` 不计否定、改文 `无` 计入，报 `negation_added`
  （warning）；而 `尚不清楚` 这类两体同形的词不受影响。繁体稿要么先统一字符集再跑、并把词表未覆盖的
  繁体限定人工登记，要么把对应 finding 按误报处理。
- **中文单字否定按子串匹配**：`resources/negation_lexicon.json` 的中文表含单字 `不 / 未 / 无 / 非`，
  按子串命中。实测 `未来研究` 命中 `未`、`非常重要` 命中 `非`、`不断提升` 命中 `不`。
  后果：把 `未来研究` 润色成 `后续研究` 会报 `negation_lost`（error）；`不得不` 计 2 个否定；
  而 `不都显著` → `都不显著` 这种**真正反转辖域**的改动，标记数相同，反而不报（漏报）。

**怎么办**：中文稿必须人读 `verify_report.md` 的否定/限定项；单字否定误报写进 `uncertainties`；
需要区分辖域时看 `negation_scope_reduced` / `polarity_flip_suspected`（human_review），它们本来就是
"转人工"而不是自动判决。

### 3.3 相似度阈值对短句更敏感

`similarity()` 用 `difflib.SequenceMatcher`（字符级）。实测一句 11 个字符的中文
`结果表明两者显著相关。` → `结果显示两者明显相关。` 相似度 0.7273。短句里换两三个字就能逼近
`major_rewrite` 的 0.60；更短的句子做合法润色可能掉到 `rewrite_not_edit`（<0.30）。
长句（尤其是拆句）相反：改动量看着大，相似度仍可能不低。阈值是"改动量信号"，不是"改动是否合法"。

**怎么办**：触发 `rewrite_not_edit` / `major_rewrite` 时，先用 `polishlib.diff_pairs` 的差异看具体改了哪几处，
再决定是否回退；不要因为阈值就放弃一处必要的长句拆分。

---

## 4. 版面与材料

| 情形 | 实际行为（实测 / 代码） | 怎么发现 | 怎么办 |
|---|---|---|---|
| 扫描件、无文字层 | 全 PDF 可提取字符 <40 时记 `no_text_layer`；实测一页纯图形 PDF：`extract.py` 退出码 5、`reason=no_text`、不写 `units.json`；`assemble.py` 仍写 `status=failed` 且带 `case_id`。**不猜内容** | 输出里出现 `no_text_layer`；`extract_report.json.status=failed` | 换可复制文字的源文件；或人工录入后再润色。不要拿图注去"还原"正文 |
| 加密 / 损坏 PDF、坏 docx | 实测把非 zip 文件命名为 `.docx` → `docx_unparsed`、退出码 5；把非 PDF 命名为 `.pdf` → `pdf_unparsed`、退出码 5。后端按 `pymupdf → pdfplumber → pypdf` 降级，缺的包直接跳过 | `extract_report.json` 的 `warnings[].kind` | 解密/修复后重跑；不要拿空结果冒充成功 |
| 双栏 / 跨栏 | 段落恢复只是"上一行没有句末标点就合并"，没有版面分析。实测左右两栏的行尾都不带句号时，左栏末行与右栏首行被并成**一个单元**（`Left column ... gutter is reached right column line one begins ...`），无任何 warning | 在 `units.md` 里看到一段同时包含两栏文字、语序在栏间跳；`locator` 只有一个 `¶` | 先用 `pdftotext -layout` 或逐栏复制成 `.txt` 再 `extract.py`；或把跨栏单元整句 `no-change` 并在 `uncertainties` 写明。**不要逐句改跨栏单元** |
| 表格单元格 | docx 按 `</w:p>` 断段，每格一段。实测一个 2×2 表产生 `Gain bound` / `Error (km)` / `0.62` / `12.5` 四个 `required` 的 body 单元，单格 `0.62` 也被当句子；PDF 表格行同样会被合并成段落 | `units.md` 里出现只有数字的"句子"、表头文字成单元 | 表内单元保持 `no-change` 并登记 `uncertainties`；或输入前删表。表格重排会触发 `number_missing` + `number_fabricated` |
| docx 只读 `word/document.xml` | 页眉/页脚/脚注/尾注/批注（`header*.xml` / `footnotes.xml` / `comments.xml`）不读；**修订痕迹会重复**：实测 `<w:del><w:delText>` 与 `<w:ins>` 的文字都被抽出并拼接成 `Old text was removedwas replaced here.`，且无 warning | `units.md` 里出现重复词、删改两版并存、句子断裂 | 先在 Word 里接受/拒绝全部修订，导出干净 docx 再跑；脚注内容需要润色时手工转成正文临时文件 |
| 公式环境未闭合 | `latex_env` 要求 `\begin{X}...\end{X}` 配对；未闭合时不成为 formula token，`latex_inline_math` 也要求 `$` 配对。实测未闭合 `\begin{equation}` 的 `.tex`：环境与后续正文合并成 1 个 body 单元，`protected` 里只有 `12.5 mN`、`^2`、`3.5`、`1`、`7.2%` 这些零散 token，没有整块公式 | `units.md` 的 body 里出现 `\begin` / `\end` / 落单的 `$`；formula 单元数为 0 而源文件有公式 | 先修源文件的配对；或该单元整句 `no-change` 并登记。否则公式可能被改而 `formula_missing` 不报 |
| 编码混乱的文本 | `read_text_any` 依次尝试 `utf-8-sig → utf-8 → gb18030 → big5 → cp1252 → latin-1(replace)`，所以**任何二进制 `.txt` 都不会解析失败**，可能得到乱码单元；BOM 能正确读取 | `units.md` 前几行的可读性；`units.json` 的 `materials[].encoding` | 确认编码或转成 UTF-8 后重跑；乱码时不要"猜着改" |
| 乱码字体（缺 ToUnicode） | `extract.py` 只产生四类材料 warning：`material_unreadable` / `pdf_unparsed` / `no_text_layer` / `docx_unparsed`。**没有专门的乱码检测**：PDF 后端若返回"能解码但不可读"的字符串，不会报 `garbled_text`（`SKILL.md` §8 把它写成期望行为，实现层没有这一步） | 只能人读 `units.md`；字符是私有区码位或随机符号时即命中 | 换干净源文件；不要把乱码"修复"成看似合理的内容 |

---

## 5. 语言与学科

### 5.1 中文否定的辖域比英文更难判

词表只数标记，不判辖域。中文的否定常常落在短语内部，且同一个字可以是否定也可以只是构词成分
（见 §3.2）。像 `不都显著`（not all significant）与 `都不显著`（none significant）这样的真实语义反转，
标记数一样，检查器完全沉默。`only` / `unless` / `除非…否则` 的作用范围同样不判。
三个 `human_review` code（`negation_scope_reduced`、`polarity_flip_suspected`、`direction_flip_suspected`）
以及所有 `claim_strengthened` 都必须人读。

### 5.2 中英混排

单元语言按"是否含 CJK 字符"判；文档级只有 minority/majority > 0.2 才算 `bilingual`（否则取多数）。
中英混排句里的中文限定/否定与英文限定/否定分别计数，可能只命中一侧。
术语计数上，英文按词边界、中文按**子串**：锁 `相关` 会把 `相关性`、`相关分析` 一并计入，
出现次数不可精确解释。中英各半的段落两种词表都可能漏。

### 5.3 `terminology_seed.json` 是跨学科种子表，不是权威

种子表当前 108 条术语，覆盖 ml / systems / stats / epi / clinical / bio / chem / general / publishing 等领域，
是"预填"不是"裁定"。细分领域必须人工补；种子自己也标注了多处学科冲突——
`bias`（偏倚 / 偏差）、`yield`（产率 / 收率）、`hypothesis`（假设 / 假说）、
`performance`（表现 / 性能）。**锁定错译名比不锁定更糟**：`verify.py` 会对每一处正确写法报
`term_variant_present` / `term_missing`，调用方为了消 finding 会把本来对的词改成错的，而且全篇统一地错。

**怎么办**：只保留源文真正用到、且人工确认过的 10–40 行；不确定就删行；
人名、机构名、仪器型号、软件名保留原文，不译也不锁；源文没用的种子行不要锁（会制造假阳性）。

### 5.4 文体与学科判断

未声明文体时按 `journal` 处理并置 `register_detected=false`，写进 `uncertainties`。
文体判错会让 `register_*`（口语 / 宣传 / 主观 / 第一人称）误报或漏报：同一句在学位论文里成立、
在审稿回复里就是引用。`referee-response` 约定引语逐字保留（含其中的错误），不能为过检查而"润色"引语。
学科正确性不在本 Skill 范围内，术语表也不能替代领域知识。

---

## 6. 预算相关（900 秒 / 64 次请求）

预算与分批协议见 `SKILL.md` §7。脚本本身很便宜：本机实测示例样例跑完
`extract → verify → assemble`（含 3 次 Python 进程启动、25 个单元）共 0.785 s；
时间几乎全花在改稿调用上。

**长文只能覆盖部分章节**。每批建议 8–12 个 `required` 单元，64 次请求还要扣除 verify 与修复轮，
200+ 单元的长稿不可能逐句全改。正确做法是先把已改部分落盘、如实标 `partial`，再逐批扩大范围。

**`partial` 是诚实结果，不是失败**。实测：示例 25 个必修单元只写 10 个改文（其余留空）→
`verify.status=failed`（blocking `coverage_missing`，`coverage_rate=0.4`），
`assemble.py` 输出 `result.status=partial`、`case_status=partial`，`status_reason` 列出缺失的 pid。
注意此时 `result.status=partial` 与 `verification.status=failed` 同时存在：前者是交付状态，后者是核验状态，
两个都不是 `success`。

**`--max-units` / `--max-pages` 的用途与陷阱**：

- 用途：页面很多时先跑通全链路、尽快拿到一份可交付文件；只看方法/结果几节时限制范围。
- 陷阱：截断发生在任何下游脚本之前，**未进入 `units.json` 的部分不在覆盖度分母里**。
  实测示例加 `--max-units 10`、全部 `no-change` 后，`result.status=success`、`case_status=complete`、
  `coverage_rate=1.0`、`overall=1.0`，零 warning，后 15 个单元凭空消失。
  也就是说 `SKILL.md` §7.5 的"超出范围会显示未改、`status` 自动 `partial`"只在不截断、留空改文时成立；
  一旦用 `--max-units` 截断，`success` 只覆盖"分配到的单元"。
- 怎么办：截断只用于探路；交付前在 `uncertainties` 手写覆盖范围（如"仅润色 p.1–3，共 10 单元"），
  或干脆不截断、让 `partial` 与 `coverage_rate` 自己说话。不要把截断后的 `success` 当成整篇完成。

**预算分配**：优先标题/摘要/正文，其次图注，最后脚注与参考；每批落盘后立刻跑一次 `verify.py`，
不要攒到最后一次性核验——修复轮的预算通常比第一轮改稿更容易被低估。

---

## 7. 契约相关

`assemble.py` 按 `case.json` 的 `output_contract` 组装结果，映射规则是**精确名 → 别名 → 整词模糊**。
映射结果逐字段写在 `result.json.output_contract.fields[]` 里（含 `mapped_to` 与 `how`）。

**映射不上时不填假内容，这是有意设计**：字段进 `unmapped_fields`、`filled=false`、`satisfied=false`；
若此时 `status` 本来是 `success`，会被降成 `partial` 与 `case_status=partial`，`status_reason` 追加说明。
实测：在合同里加一个 `研究亮点` 字段 → `unmapped_fields=["研究亮点"]`、`satisfied=false`、
`status=partial`，而 `polished_text` 等已映射字段照常填写。

由此带来的三个边界：

1. **模糊映射可能语义错位**：实测字段 `status_note` 被 `how=fuzzy` 映射到 `status` 并填入 `status` 的值。
   映射成功不等于字段语义对得上；要人工核对 `fields[].how` 与填入内容。
2. **可选字段也会拉低 `case_status`**：实现里 `unmapped` 不区分 `required` 真假（`required` 只被记录），
   一个声明为 `required=false`、但映射不上的字段同样使 `satisfied=false` 并触发 `partial`。
   如果确实不需要某字段，从合同里删掉，而不是指望它被忽略。
3. **没有内容可填时是粗粒度失败**：解析失败时 `fields=[]`、`satisfied=false`，不区分"字段映射不上"与
   "根本没有产物可填"。读结果时要同时看 `status` 与 `status_reason`。

---

## 8. 不做的事

- **不联网核验**：脚本只用标准库，不发网络请求；不查 DOI 是否存在、引用是否对应真实文献、作者与年份是否正确。
  这些 token 只做"原样保留"检查。
- **不重算实验数据**：不重算统计、不做单位换算。`norm_number` 只统一格式（千分位、小数逗号、`×10^` 写法、
  `um→μm` 等同义单位），且**不折叠大小写**——`mM`（毫摩尔）与 `mm`（毫米）是不同量。
- **不判断结论是否为真**：结论是否过强、因果是否有证据、统计是否成立，都不判；
  `correlation_to_causation` 只比对词表，不判断这里到底有没有因果证据。
- **不判断修改是否必要**：`change_types.json` 是分类，不是必要性判据；"该不该改"由人决定。
- **不代替人工终审**：`human_review` 项、blocking 背后的科学判断、术语取舍、引语处理都必须人读；
  本 Skill 的输出是"可复核的改稿与台账"，不是"通过审稿"的证明。
- **不生成研究内容、不做整篇翻译**：不新增数据、不新增引用、不新增主张；需要翻译时先完成翻译再进入润色流程，
  并在 `reason` 里区分两类操作。
- **不提供任何平台评分**：`overall` 是内部加权信号；自测报告与示例结果都是本机产物，
  不构成平台成绩或基准分数。

---

一句话总结：把本 Skill 当**改动保险丝 + 复核台账**，不要当**自动改稿机**。
它能拦住"润色把数据、引用、限定、否定、术语改坏"这一类事故；它拦不住语法错误、学术错误和糟糕的文笔，
那三件事仍然只能由调用它的 Agent 与人来负责。
