---
name: robot-observation
description: 采集 X1 Pro RGB-D、腕图、iPhone OctoStream 外部画面与状态，处理观测时效和 ALIGN 阶段透明量筒口定位。
---

从 tools.observation 调用 observe_head(rt) 或 observe_wrist(rt, arm)。用 latest(rt, camera, pose) 对照当前位姿和 TTL。核对采集时刻外参、深度尺度与配准。透明筒口结合托盘几何复核。失效时按 knowledge/recovery_policy.md 合并刷新。

需要查看外部场景或量筒刻度时，按 README.md 的 iPhone 外部相机说明运行 python -m tools.observation，或调用 observe_phone(rt)。用返回的 rgb 路径查看本次图像。received_at 仅表示收帧时间，手机缺少同步位姿和深度。

ALIGN 遇到筒口缺深度、多视角冲突或底盘移动后需重新定位时，读 [筒口定位](references/rim.md)。

按 knowledge/action_space.md 和 knowledge/stage_contracts.md 在 programs/generated/ 编写 run(ctx)。运动经本地独立校验，按 knowledge/success_criteria.md 评估反馈。
