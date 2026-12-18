---
name: robot-manipulation
description: 规划 X1 Pro 末端、夹爪动作或转换坐标。
---

读 knowledge/coordinate_system.md。用 get_ee_pose(rt, arm) 获取起点，区分 ee 和 tcp，按 arm 系构造相对或绝对目标。检查夹持反馈与物体随动，滑动后废弃抓取变换。

按 knowledge/action_space.md 在 workspace/generated_scripts/ 组合 Python 工具。运动经本地独立校验，按 knowledge/success_criteria.md 评估反馈。
