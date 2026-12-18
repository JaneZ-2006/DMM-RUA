---
name: robot-observation
description: 采集 X1 Pro 头部 RGB-D、腕部图像或核对观测时效。
---

从 tools.observation 调用 observe_head(rt) 或 observe_wrist(rt, arm)。用 latest(rt, camera, pose) 对照当前位姿和 TTL。核对采集时刻外参、深度尺度与配准。透明筒口结合托盘几何复核。失效时按 knowledge/recovery_policy.md 合并刷新。

按 knowledge/action_space.md 在 workspace/generated_scripts/ 组合 Python 工具。运动经本地独立校验，按 knowledge/success_criteria.md 评估反馈。
