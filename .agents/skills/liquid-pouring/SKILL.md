---
name: liquid-pouring
description: 规划 ALIGN 瓶口补偿和 POUR 定量倒液，处理液面读数、误差区间、增量选择与停流交接。
---

- ALIGN 需要计算出液唇点补偿时，读 knowledge/coordinate_system.md 的倒液几何。用 tools.geometry.ee_position 逐姿态补偿，核对回正通道。
- POUR 液面不可读、读数跨档或需要选择下一增量时，读 [液面与增量决策](references/volume.md)。

按 knowledge/action_space.md 和 knowledge/stage_contracts.md 在 programs/generated/ 编写 run(ctx)。运动经本地独立校验，按 knowledge/success_criteria.md 评估反馈。
