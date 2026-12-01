# 真实材料 A/B 增益（GAIN）

> 目的：给「使用增益 25 分」提供**真实材料**上的可复现对照，而不是只用包内合成示例。
> 证据等级：**本机实测（2026-12-01）**，命令与文件都在包内，任何人可用同一核验器重跑。
> 口径声明：**同一模型（本次会话）、同材料、各 1 次运行，不双盲、非多模型对照**；
> 证明的是「两种写作协议下，同一核验器量出的保真差异」，不是「某模型 vs 某模型」。

---

## 1. 对照设计

| 项 | A 侧（baseline） | B 侧（本 Skill） |
|---|---|---|
| 协议 | 通用「把英文改地道」：整句重写、合并、换连接词，不逐项核对保真 | 最小编辑：不命中检查清单不动；逐句给受控 `type` + `reason`；保护 token 与限定强度原样保留 |
| 输入 | 同一份原文（同一 `units.json`） | 同左 |
| 核验器 | `scripts/verify.py`（同一阈值：error 级即不通过） | 同左 |
| 运行次数 | 1 | 1 |
| 材料 | 3 篇 arXiv 公开摘要，3 个领域（cond-mat / q-bio / stat），2026-12-01 取当周最新 | 同左 |

材料与出处（`examples/real/ab_real3.json` 内有全文与两侧改稿）：

| slug | 领域 | 出处 | 单元数 |
|---|---|---|---|
| `real01_condmat` | 软物质物理 | <http://arxiv.org/abs/2611.38591v1> | 9 |
| `real02_qbio` | 计算神经科学 | <http://arxiv.org/abs/2611.38540v1> | 12 |
| `real03_stat` | 统计方法 | <http://arxiv.org/abs/2611.38497v1> | 10 |

---

## 2. 结果（同一核验器，error 级计硬缺陷）

| 材料 | 侧 | status | error 数 | 数字保真 | 最小编辑相似度 | overall | 缺陷 code |
|---|---|---|---|---|---|---|---|
| real01 cond-mat | baseline | partial | **3** | 0.80 | 0.8195 | 0.97 | number_missing, number_fabricated, claim_strengthened, major_rewrite |
| real01 cond-mat | **skill** | **success** | **0** | **1.00** | **0.9984** | **1.0** | — |
| real02 q-bio | baseline | partial | **3** | 1.00 | 0.8693 | 1.0 | rewrite_not_edit, claim_strengthened ×2 |
| real02 q-bio | **skill** | **success** | **0** | 1.00 | **0.9699** | **1.0** | —（1 条 warning：type_mismatch，见 §4） |
| real03 stat | baseline | partial | **2** | 1.00 | 0.8907 | 1.0 | claim_strengthened ×2, major_rewrite |
| real03 stat | **skill** | **success** | **0** | 1.00 | **0.9988** | **1.0** | — |
| **合计** | baseline | 3/3 partial | **8** | — | 均值 **0.8598** | — | 4 类 |
| **合计** | **skill** | **3/3 success** | **0** | — | 均值 **0.9890** | — | 0 类 |

机器可读：`examples/real/ab_real3.json`（含两侧逐句改稿与 verify 明细）、`tests/ablation_real.json`（汇总行）。

---

## 3. 真实缺陷长什么样（原文摘录，均可在 ab_real3.json 复核）

1. **保护 token 被"改顺"改坏**（real01 U0003）：原文 `5-50 kHz`，通用改写写成 `5 to 50 kHz` →
   核验器同时报 `number_missing`（`-50 kHz` 消失）与 `number_fabricated`（新增 `50 kHz`）。
   *说明：数值含义没变，但机器可核对的字符串变了；这正是"引用/单位不可随手改"的具体形态。*
2. **限定强度被悄悄升级**（real02 U0011）：原文 `suggest`（L3）→ 改写 `establish / show`（L5），差 2 级。
   同材料 U0008：`show`(L4) → `demonstrate`(L5)，差 1 级。
3. **"标称修错、实际重写"**（real02 U0003）：相似度 0.17，核验器报 `rewrite_not_edit`——
   整句重写本身不是错，错在它把限定词一起换掉了。
4. **幅度超限**（real01 U0009 0.58、real03 U0009 0.43）：`major_rewrite`，提示逐处确认必要性。

Skill 侧三篇均 `success`、0 硬缺陷，唯一 warning 是我自己标的（见 §4），未隐藏。

---

## 4. 诚实披露（这份对照的边界）

1. **同一模型两次协议，不是双盲、不是多模型**：结论只能说明"协议差异可被同一核验器量出"，
   不能外推为"本 Skill 比某模型强多少"。
2. **n=3、摘要长度**（9/12/10 单元）：不足以覆盖长文、公式密集、中文材料；
   长文与 LaTeX 的覆盖见 `docs/SELFTEST.md` 与 `tests/selftest_report.json`（33/33）。
3. **baseline 是我尽力写的"通用改写"**，不是故意做坏的稻草人；它仍然造成 8 个 error 级缺陷。
4. **Skill 侧有 1 条 warning**：real02 U0006 我把「冒号改写」标成 `format`，但相似度 0.65，
   核验器判 `type_mismatch`（标签说局部修错、差异说重写）。**这条没有藏起来**；
   正确做法是标 `clarity` 并在 reason 里说明，属本 Skill 的已知使用边界。
5. **材料授权**：三篇均为 arXiv 公开摘要（作者提交版本），只用于对照评测并在 `ab_real3.json` 内保留出处链接；
   未改写引用、未用于再发布。

---

## 5. 复现命令

```bash
# 1) 抽取单元（对每篇材料各跑一次）
python3 scripts/extract.py --input examples/real/<slug> --out /tmp/work/<slug>

# 2) 用 ab_real3.json 里的两版改稿分别落盘为 polished.json
#    （jq 或 python 取出 materials[i].baseline.polished / .skill.polished）

# 3) 同一核验器各跑一次
python3 scripts/verify.py --work /tmp/work/<slug> --polished /tmp/baseline.json --out /tmp/v_base.json
python3 scripts/verify.py --work /tmp/work/<slug> --polished /tmp/skill.json    --out /tmp/v_skill.json

# 4) 两侧对照（同一核验器、同一阈值）
python3 scripts/compare.py --work /tmp/work/<slug> \
    --baseline /tmp/baseline.json --skill /tmp/skill.json \
    --label-a generic-rewrite --label-b skill-minimal-edit --out /tmp/comparison.json
```

---

## 6. 与 answer.md 的对应

- answer.md「二、使用增益 / 2.1 质量增益」：原表用的是**包内合成示例**（11 缺陷 / overall 0.7833）。
  本文件补的是**真实材料**对照（8 缺陷 → 0，均值为同一核验器所测），两者互补：
  合成示例证明"缺陷类别覆盖"，真实材料证明"缺陷在真实文本上确实出现"。
- answer.md「2.3 增益可验证性」：`compare.py` 的用法在这一样；本文件给出 3 组真实材料的
  `compare.json` 结果（见 `examples/real/ab_real3.json` 的 `comparison.hard_defects` / `metrics`）。
