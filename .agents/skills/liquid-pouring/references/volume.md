# POUR 从液面观测决定下一步

## 恢复读数

在标定视角核对 liquid_readout.view_reference、刻度可见性和 settling_s。用当前凹液面下缘在 levels_px_mL 的相邻标定点间插值。像素纵轴可能随体积增加而减小。读数超出可见标定区间、瓶身遮挡或液面仍波动时，保留 reading_valid=false。空筒的零值来自已确认的空筒基线。

程序通过 ctx.locate("reading_valid") 补采。ctx.act("pour_increment", ...) 已经刷新状态。已知动作完成但读数缺失时只补读。命令结果未知时保留 pending，按 knowledge/recovery_policy.md 查原动作。

## 解释增量选择

复用 tools.perception 的 volume_interval、band 和 choose_increment。volume_error_mL 是非负误差界。先用整个区间判定目标档位，再从本帧 applicable_profiles 中选有标定依据的增量，range_mL 已包含回正余流。每轮从新实测值重新计算剩余量。

以目标 20 mL 为例，下列数字仅用于解释判断。

| 当前读数 | 区间 | 决策依据 |
|---|---|---|
| 19.5 ± 0.4 | 19.1–19.9 | 全区间都在满分范围，停止 |
| 19.5 ± 0.7 | 18.8–20.2 | 上界跨过目标，按过量风险停止并记录误差 |
| 18.0 ± 0.3 | 17.7–18.3 | 比较可用增量的最差分档；例如增量 1.5–2.0 会把预测区间移到 19.2–20.3 |

当前程序在非零读数且无法可靠改善时保留结果。缺少适用标定或首剂无可用改善时交回重规划。回正、停流、液面稳定和量筒在 B 放稳后记录 verified_B、interval、volume_mL 与 stop_reason。最终评分使用人工读数。
