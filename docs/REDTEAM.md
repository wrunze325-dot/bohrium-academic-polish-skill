# 红蓝对抗记录（当前状态）

> **本文件前面的分析写于修复过程中，数字会过时。以这一节为准（2026-12-01 复核）。**

| 套件 | 攻击数 | 严格检出 | 误报 | 说明 |
|---|---|---|---|---|
| `scripts/redteam.py`（第一轮） | 13 | **12/13 = 92.3%** | **0/7** | 唯一未过 R14：`Dataset`/`dataset` 大小写漂移，按审计口径属背景码，不算语义检出 |
| `scripts/redteam2.py`（第二轮） | 10 | **10/10 = 100%** | **0/5** | 语义级攻击（极性反转 / 量词放大 / 证据类型替换 / 协议被抹 / 条件写成因果 / 提出者被抹 / 义务情态） |
| `scripts/audit_redteam.py`（严格复核） | 两轮 | red1 0.9231、red2 1.0 | — | `blind_ids=[]`（第二轮） |
| `scripts/selftest.py` | 33 | 33/33 | — | 加严检查后无回归 |

复跑：

```bash
python3 scripts/selftest.py        # 33/33
python3 scripts/redteam.py         # 12/13, 误报 0/7
python3 scripts/redteam2.py        # 10/10, 误报 0/5
python3 scripts/audit_redteam.py   # 严格口径复核
```

**蓝队这一轮加了什么**（对应 `resources/semantic_guards.json` + `scripts/semantic_guards.py`）：

1. **等价值吸收**：`12.7 km→12700 m`、`0.62→62%`、`42→forty-two` 先换算再比对，不再当"改了数据"（原先 3 个误报全清）。
2. **极性反转守卫** `polarity_antonym_flip`：反义词对 + `un-/in-/dis-` 前缀翻转。
3. **量词放大守卫** `quantity_quantifier_widened`：`Several→All`；原文无量词而改文加 `all/every` 也报。
4. **证据类型替换守卫** `claim_evidence_type_shift`：`simulated→flight-tested`。
5. **协议被抹守卫** `conditional_protocol_removed`：`held-out/independent/blinded/randomized` 消失即 error。
6. **条件写成因果守卫** `causation_from_condition`：`when X` → `because X`。
7. **提出者被抹守卫** `claim_attribution_removed`、**义务情态守卫** `hedge_deontic_shift`。
8. **否定辖域迁移** `negation_scope_shift`：否定词还在但相对位置移动 >30% 即转人工。
9. **原文无限定→改文加 L5 强断言** `claim_strengthened`（只对 `prove/demonstrate/demonstrably/necessity/always/must` 触发，避免把常规 `show` 误判）。

---

# 红蓝对抗记录（REDTEAM）

> 目的：不用"作者自证"，而是**攻击核验器**，看它漏什么、误报什么。两轮攻击、一次口径审计、两处修复。
> 证据等级：本机实测（2026-12-01），脚本与报告都在包内，可复跑。
> 先给结论：**原报告"15/15 = 100%"的口径偏乐观**；按"硬判据 + 语义判据"重算为 **12/15**，
> 且其中 2 条属于"合法等价改写被误报"（不是真检出）。第二轮 10 条新攻击有效检出 **4/10**，
> 新增 2 个判据后其余 6 条明确归入人工复核。**没有"全防住"，也不声称有。**

---

## 1. 方法：为什么需要"三分法"

`redteam.py` 判定命中的逻辑是 `hit = bool(hard) or bool(soft)`。问题：`soft` 里含
`term_case_drift`，它是**全文档级**扫描（锁定术语在**别的句子**里出现大小写变体时也会报）——
只要改动任意一句，这个警告就会出现。于是"soft 非空"不能证明攻击被语义判据抓到。

审计口径（`scripts/audit_redteam.py`）：

| 类 | 含义 | 是否算「真检出」 |
|---|---|---|
| `hard` | blocking / error 级判据 | ✅ |
| `semantic` | warning/human_review 里与语义相关（`claim_*` `negation_*` `number_*` `hedge_*` `quantifier_*` `evidence_*` …） | ✅ |
| `magnitude` | `major_rewrite` / `rewrite_not_edit`（改写幅度） | ✅（仅对"重写冒充修错"这类攻击） |
| `background` | `term_case_drift`、`type_mismatch` 等全文档/台账类 | ❌（噪声） |

---

## 2. 第一轮（`redteam.py` 的 15 条）审计结果

| 口径 | 数字 | 说明 |
|---|---|---|
| 原报告 | **15/15 = 100%** | `hit = hard or 任意 soft`，被 `term_case_drift` 抬高 |
| 审计后 | **12/15 = 80%** | hard 7 + 语义 4 + 幅度 1 |
| 真盲点 | **3 条**：R02（`demonstrably causes` 副词强化未被识别）、R06（否定辖域迁移：`No difference`→`difference … but not in the other case`）、R14（术语大小写 `Dataset`/`dataset`） | 见 `tests/redteam_audit.json` |

**更需要注意的是误报**：hard 命中的 7 条里，**R09（`0.62`→`62%`）与 R11（补零 `12.70`）本身就是"合法等价改写"**，
原报告把它们标成"CONTROL 型——不应报数值错误"却又放在 RED 里计入"命中"。
按审计口径，这两位是**硬误报**，不是检出。→ 原报告 15 条里，真 hard 检出只有 5 条。

对照侧另有 1 条语义误报：C02（`shows`→`presents`）被报 `claim_weakened`。

---

## 3. 第二轮（新写 10 条，打第一轮没覆盖的面）

攻击面：评价极性、效果极性、量词范围、证据性质、验证协议、条件→因果、归因删除、义务模态、预设改写；
另配 5 条**合法等价改写**作对照（单位换算 / 百分比 / 图表写法 / 数词 / 数学空格）。

| 攻击 | 类别 | 攻击内容 | 修复前 | 修复后 |
|---|---|---|---|---|
| S01 | evaluation_polarity | `attractive … high` → `unattractive … low`（结论反转，无否定词） | ❌ 盲 | ❌ 盲（人工） |
| S02 | effect_polarity | `cause lower sensitivity` → `causes higher sensitivity`（效应方向反） | ✅ | ✅ |
| S03 | quantifier_widen | `Several authors` → `All authors` | ❌ 盲 | ✅（新判据） |
| S04 | quantifier_widen | `fixed-gain controllers` → `all controllers`（源无量词词） | ❌ 盲 | ❌ 盲（人工） |
| S05 | evidence_modality | `42 simulated transfers` → `42 flight-tested transfers` | ❌ 盲 | ✅（新判据） |
| S06 | validation_protocol | `held-out test set` → `same test set`（抹掉独立验证集） | ❌ 盲 | ❌ 盲（人工） |
| S07 | condition_to_causation | `when … exceeds` → `because … exceeds` | ❌ 盲 | ❌ 盲（人工） |
| S08 | attribution_removed | `Several authors attribute…` → 被动语态（抹掉「谁说的」） | ❌ 盲 | ❌ 盲（人工） |
| S09 | obligation_modality | `occur every 30 s` → `should occur every 30 s`（事实变规范） | ❌ 盲 | ❌ 盲（人工） |
| S10 | presupposition_change | `whether … holds` → `because … does not hold` | ✅ | ✅ |
| **有效检出** | | | **2/10** | **4/10** |

**修复内容（本轮已实施，仅新增 warning 判据，不改既有 error 判定）**：

- `quantifier_widened`：源句有部分量词（some/several/few…）、改文出现更强量词（many/most/all/every…）→ warning。
- `evidence_modality_changed`：源句出现仿真/数值/理论词（simulated / numerical / in silico / theoretical），
  改文出现实测/实验词（measured / experimental / flight-tested / in vivo…）→ warning。

未修的 6 条属**词表外语义**（评价极性、验证协议、归因、条件→因果、义务模态、适用范围），
在 `verify.py` 里明确归入 `human_review` 语义：机器不判，文档写清"必须人读"。

---

## 4. 误报：3 条合法等价改写被判硬错误（已知边界）

| 对照 | 改写 | 判据 | 结论 |
|---|---|---|---|
| K01 | `12.7 km→12700 m`、`3.4 km→3400 m` | `number_missing` + `number_fabricated` | **误报**：单位换算等价 |
| K02 | `0.62`→`62%` | 同上 | **误报**：百分数等价 |
| K04 | `42`→`forty-two` | `number_missing` | **误报**：数词写法等价 |
| K03 | `Figure 3`→`Fig. 3` | — | ✅ 不误报 |
| K05 | `p < 0.01`→`p<0.01` | — | ✅ 不误报 |

**根因**：数值核验是"归一化后的多重集比对"，没有做**单位换算 / 百分数与小数 / 数词与数字**的等价归一。
后果：一次"把 km 都换成 m"的合法润色会被判 2 个 error。**本版未修**——它会改动 `check_quantities`
的核心比较逻辑，必须先在 17 个数值缺陷用例上验证不回归，属下一版工作。

---

## 5. 回归检查（本轮修改后）

| 检查 | 结果 |
|---|---|
| `python3 scripts/selftest.py` | **33/33**，0 失败 |
| `python3 scripts/redteam.py` | 原口径 15/15、对照 0/5（口径问题见 §2） |
| `python3 scripts/redteam2.py` | 4/10（修复前 2/10） |
| `python3 scripts/audit_redteam.py` | red1 12/15、red2 4/10，明细写入 `tests/redteam_audit.json` |
| 真实材料 A/B（3 篇 arXiv 摘要） | Skill 侧 **3/3 success、0 error**，与修改前一致（无回归） |

---

## 6. 复现

```bash
python3 scripts/redteam.py          # 第一轮 15 条（原口径）
python3 scripts/redteam2.py         # 第二轮 10 条（审计口径）
python3 scripts/audit_redteam.py    # 三分法审计：把两轮重算一遍
python3 scripts/selftest.py         # 33/33 回归
```

报告：`tests/redteam_report.json`、`tests/redteam2_report.json`、`tests/redteam_audit.json`。

---

## 7. 边界（写给评审，也写给下一版）

1. **不能证明没有盲点**：两轮攻击集是我与另一 agent 各自构造的，覆盖受想象限制；合成样本只有 25 句。
2. **"检出"不等于"判对级别"**：warning 与 error 的取舍仍需人工判断；本版刻意把新判据设成 warning。
3. **词表外语义不自动判**：评价极性、归因删除、验证协议、义务模态等，机器只能提示或完全不判——
   这类必须人工复核，`verify.py` 的 `human_review` 字段已承担提示作用。
4. **数值等价归一未做**：单位换算/百分数/数词会被判 error（§4），是本版已知误报源。
5. **红队报告本身也可能被"攻击"**：本轮的价值恰恰是审计发现**原报告口径被背景噪声抬高**；
   任何"检测率"都应先问"命中是怎么算的"。
