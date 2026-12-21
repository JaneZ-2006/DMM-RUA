---
name: robot-manipulation
description: 规划 X1 Pro 末端、夹爪与坐标变换，处理 A_PICK 抓取候选、持瓶反馈和 PLACE 原位归还。
---

读 knowledge/coordinate_system.md。用 get_ee_pose(rt, arm) 获取起点，区分 ee 和 tcp，按 arm 系构造相对或绝对目标。检查夹持反馈与物体随动，滑动后废弃抓取变换。

- A_PICK 选瓶、候选冲突或试提反馈不一致时，读 [抓取决策](references/grasp.md)。
- PLACE 恢复初始瓶位、确认支撑和释放时，读 [归位几何](references/place.md)。

按 knowledge/action_space.md 和 knowledge/stage_contracts.md 在 programs/generated/ 编写 run(ctx)。运动经本地独立校验，按 knowledge/success_criteria.md 评估反馈。
