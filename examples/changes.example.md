# changes.md — 逐句修改说明

- case_id: `example-001`　状态：**success**
- 句子总数 25；改动 13，保留 12

> 每一行都是可复核的：原句逐字来自 units.json，改句逐字写回 polished_text，类型取自受控表，理由说明「为什么这处该改」。

| # | 定位 | 类型 | 原句 | 改句 | 理由 | 相似度 |
|---|---|---|---|---|---|---|
| 1 | `§Abstract ¶3 s.1` | grammar | Low-thrust transfers require long burn arcs, and fixed-gain controllers are known to loses accuracy near the eclipse boundary. | Low-thrust transfers require long burn arcs, and fixed-gain controllers are known to lose accuracy near the eclipse boundary. | be known to 后接动词原形，loses 改为 lose（主谓一致/动词形式） | 0.996 |
| 2 | `§Abstract ¶3 s.2` | grammar | We present a scheduling law that adjust the proportional gain as a function of thrust duty cycle. | We present a scheduling law that adjusts the proportional gain as a function of thrust duty cycle. | 关系从句主语 a scheduling law 为单数，adjust 改为 adjusts | 0.9949 |
| 3 | `§Abstract ¶3 s.3` | grammar | Across 42 simulated transfers the schedule reduce the terminal position error from 12.7 km to 3.4 km. | Across 42 simulated transfers the schedule reduces the terminal position error from 12.7 km to 3.4 km. | 主语 the schedule 单数，reduce 改为 reduces；数值与单位未动 | 0.9951 |
| 4 | `§Abstract ¶3 s.4` | grammar | These results proves that gain scheduling is necessary for reliable low-thrust orbit raising. | These results prove that gain scheduling is necessary for reliable low-thrust orbit raising. | These results 复数，proves 改为 prove。作者原句的 necessary（强断言）保持不变，未做任何弱化 | 0.9946 |
| 5 | `§1 Introduction ¶5 s.1` | grammar | Electric propulsion is attractive because it offer high specific impulse. | Electric propulsion is attractive because it offers high specific impulse. | 主语 it 单数，offer 改为 offers | 0.9932 |
| 6 | `§1 Introduction ¶5 s.2` | grammar | Prior work report terminal errors between 8 km and 25 km for fixed-gain controllers [12,13]. | Prior work reports terminal errors between 8 km and 25 km for fixed-gain controllers [12,13]. | Prior work 这里指文献集合，作单数，report 改为 reports；引用编号 [12,13] 原样保留 | 0.9946 |
| 7 | `§1 Introduction ¶5 s.3` | format | Several authors attribute this spread to duty-cycle variation, however the evidence is only correlated with eclipse duration (Figure 2). | Several authors attribute this spread to duty-cycle variation; however, the evidence is only correlated with eclipse duration (Figure 2). | 两个独立句用逗号连接（comma splice），改为分号并补 however 后的逗号；correlated 与 only 原样保留，未升级为因果 | 0.989 |
| 8 | `§2 Methods ¶7 s.1` | terminology | The controller was tuned on a data set of 42 transfers and validated on a held-out test set of 9 transfers. | The controller was tuned on a dataset of 42 transfers and validated on a held-out test set of 9 transfers. | 全文统一为 dataset（第 2 节下文写作 The dataset），消除 data set / dataset 混用；数值未动 | 0.9953 |
| 9 | `§2 Methods ¶7 s.4` | grammar | The dataset was split so that no orbital regime appear in both partitions. | The dataset was split so that no orbital regime appears in both partitions. | no orbital regime 视作单数主语，appear 改为 appears；否定词 no 保留 | 0.9933 |
| 10 | `§3 Results ¶9 s.1` | grammar | Terminal error fall from 12.7 km to 3.4 km (p < 0.01). | Terminal error falls from 12.7 km to 3.4 km (p < 0.01). | 主语 Terminal error 单数，fall 改为 falls；12.7 km、3.4 km、p < 0.01 原样保留 | 0.9908 |
| 11 | `§3 Results ¶9 s.2` | grammar | The improvement is largest when the eclipse fraction exceed 0.35. | The improvement is largest when the eclipse fraction exceeds 0.35. | 主语 the eclipse fraction 单数，exceed 改为 exceeds；数值 0.35 未动 | 0.9924 |
| 12 | `§3 Results ¶9 s.4` | grammar | Figure 3 show the error distribution. | Figure 3 shows the error distribution. | 主语 Figure 3 单数，show 改为 shows；图表编号未动 | 0.9867 |
| 13 | `§4 Discussion ¶11 s.2` | grammar | Because the gain depends on duty cycle, the method cause lower sensitivity to warm-up transients. | Because the gain depends on duty cycle, the method causes lower sensitivity to warm-up transients. | 主语 the method 单数，cause 改为 causes；因果表述属原文所有，未加强也未削弱 | 0.9949 |

## 未改动的句子（也留痕）

- `§Adaptive Gain Scheduling for Low-Thrust Orbit Raising ¶1 s.1` （no-change）# Adaptive Gain Scheduling for Low-Thrust Orbit Raising
- `§Abstract ¶2 s.1` （no-change）## Abstract
- `§1 Introduction ¶4 s.1` （no-change）## 1 Introduction
- `§1 Introduction ¶5 s.4` （no-change）We hypothesize that the dominant term is the thruster warm-up transient.
- `§2 Methods ¶6 s.1` （no-change）## 2 Methods
- `§2 Methods ¶7 s.2` （no-change）Thrust was modelled at 12.5 mN with a duty cycle of 0.62.
- `§2 Methods ¶7 s.3` （no-change）Gain updates occur every 30 s.
- `§3 Results ¶8 s.1` （no-change）## 3 Results
- `§3 Results ¶9 s.3` （no-change）No significant difference was observed between the two gain bounds.
- `§4 Discussion ¶10 s.1` （no-change）## 4 Discussion
- `§4 Discussion ¶11 s.1` （no-change）The schedule may generalise to higher thrust levels, but this remains unclear because only…
- `§4 Discussion ¶11 s.3` （no-change）Further work is needed to establish whether the same law holds for direct-to-orbit mission…
