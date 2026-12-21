---
name: liquid-pouring
description: 规划倒液瓶口补偿、液面读取与增量反馈。
---

用 tools.geometry.ee_position 对每个姿态补偿瓶口，检查回正通道。仅选匹配余液和夹持状态的 pour_profiles。回正停流并等待 settling_s，在标定视角以 levels_px_mL 插值凹液面下缘。按 knowledge/scene_description.md 比较误差区间和含余流的增量，按 VERIFY_B 留证。

按 knowledge/action_space.md 和 knowledge/stage_contracts.md 在 programs/generated/ 编写 run(ctx)。运动经本地独立校验，按 knowledge/success_criteria.md 评估反馈。
