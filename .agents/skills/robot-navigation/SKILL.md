---
name: robot-navigation
description: 规划 X1 Pro 底盘站点移动与到站定位。
---

核对 stations 中地图和运输姿态，记录起点。用 navigate_to(rt, station) 请求移动，按 TO_B 或 RETURN_A 核对实测位姿与停稳证据。到站后重测局部目标。超时查原动作 ID。

按 knowledge/action_space.md 和 knowledge/stage_contracts.md 在 programs/generated/ 编写 run(ctx)。运动经本地独立校验，按 knowledge/success_criteria.md 评估反馈。
