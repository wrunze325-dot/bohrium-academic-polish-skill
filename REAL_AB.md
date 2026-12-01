# 真实材料 A/B 补充证据（REAL_AB）

> 本文件是 `answer.md` 的**补充证据页**，不替代答案。答案在 `answer.md`；
> 本页补的是 answer.md「2.1 质量增益 / 2.3 增益可验证性」原先缺失的一环：**真实材料**上的对照。
> 证据等级：本机实测 2026-12-01；命令、改稿、核验明细都在包内，可复跑。

## 1. 一句话结论

同一模型、同一核验器、3 篇 arXiv 真实摘要（3 个领域）：
**通用"改顺畅"协议产生 8 个 error 级硬缺陷（数字被拆、限定强度被升级、整句重写冒充修错）；
本 Skill 最小编辑协议 0 个 error 级缺陷**，最小编辑相似度均值 0.8598 → 0.9890。

## 2. 结果表（同一核验器 `scripts/verify.py`）

| 材料（领域） | 单元 | 通用改写 | 本 Skill |
|---|---|---|---|
| cond-mat 软物质（arXiv:2611.38591） | 9 | partial，**3 error**：number_missing / number_fabricated / claim_strengthened / major_rewrite；数字保真 0.80 | **success，0 error**；数字保真 1.00；相似度 0.9984 |
| q-bio 神经科学（arXiv:2611.38540） | 12 | partial，**3 error**：rewrite_not_edit / claim_strengthened ×2 | **success，0 error**（1 warning 见 §4）；相似度 0.9699 |
| stat 统计方法（arXiv:2611.38497） | 10 | partial，**2 error**：claim_strengthened ×2 / major_rewrite | **success，0 error**；相似度 0.9988 |
| 合计 | 31 | **8 个 error**（4 类） | **0 个 error**；相似度均值 0.8598 → **0.9890** |

逐句改稿、两侧 verify 明细与 comparison 指标：`examples/real/ab_real3.json`；
汇总行：`tests/ablation_real.json`；协议说明与复现命令：`docs/GAIN.md`。

## 3. 三个真实缺陷（可逐字复核）

1. `5-50 kHz` 被"改顺"成 `5 to 50 kHz` → `number_missing`（`-50 kHz` 消失）+ `number_fabricated`（新增 `50 kHz`）。
   数值含义没变，但**可核对的字符串变了**——引用、单位、范围不允许这样动。
2. `suggest`(L3) 被改成 `establish / show`(L5)，差 2 级；同材料另一处 `show`(L4)→`demonstrate`(L5)。
   这是润色最危险的一类改动：它改变了"这项研究证明了什么"。
3. 一句相似度 0.17 的整句重写被标成"修错"（`rewrite_not_edit`）——重写本身不算错，
   错在它把限定词一起换掉了。

## 4. 如实披露

- **同一模型两次协议运行，不双盲、非多模型对照**；n=3、摘要长度（31 单元）。结论只到
  「协议差异可被同一核验器量出」这一层，不宣称"本 Skill 比某模型强 X 分"。
- baseline 是**尽力写的通用改写**，不是稻草人；它仍产生 8 个 error 级缺陷。
- Skill 侧有 **1 条 warning 未隐藏**：q-bio 材料 U0006 我把冒号改写标成 `format`，相似度 0.65 被判
  `type_mismatch`（标签说局部修错、差异说重写）。正确做法是标 `clarity`，这是已知使用边界。
- 材料为 arXiv 公开摘要（作者提交版本），仅用于对照并在 `ab_real3.json` 内保留出处；未改写引用。

## 5. 与其余自测的关系（别重复计数）

| 证据 | 覆盖什么 | 数字 |
|---|---|---|
| `tests/selftest_report.json` | 17 类缺陷注入 + 16 项正向，**合成**样本 | 33/33，1.34 s |
| `tests/redteam_report.json` | 红队攻击（读起来通顺但语义被改坏）15 条 + 5 条对照 | 15/15 拦截，0 误报 |
| `tests/ablation_report.json` | 逐项屏蔽核验 code，看哪些缺陷会漏检 | 17/17 基线全命中 |
| `tests/ablation_real.json` + 本页 | **真实材料** A/B | 8 error → **0 error**；0.8598 → 0.9890 |
