# ALIGN 透明量筒口定位

阶段程序通过 ctx.locate("rim") 读取当前持瓶臂 arm 系下的筒口中心 xyz，单位 m。后端负责从观测生成该值。到达 B 后先确认底盘停稳，使用到站后采集的数据。

## 选择定位依据

- 轮廓可见且局部深度可靠时，在配准图上取筒口边缘的有效点，反投影后在三维中拟合口沿平面与圆心。筒口中心像素可能对应筒底或背景，取它的深度容易造成高度偏差。
- 深度穿透玻璃时，若托盘与筒口相对位置已标定且当前仍成立，可用当前 T_arm_tray_B 变换 cylinder.rim_in_tray_B_m。将结果投回图像核对可见口沿。筒身移动后旧托盘偏移失效。
- 已有多视角时，按各自曝光时刻的外参变换到共同参考系。头部或升降柱移动后更新外参。几何结果冲突时记录视角、参考系与误差来源，避免直接平均。

像素反投影和外参链见 knowledge/coordinate_system.md。定位依据不足时保持 rim 缺失，让 ctx.locate 完成一次补采。仍缺失时保留 REPLAN_REQUIRED。传感器失效按恢复流程停止。

## 交给对准程序

在 programs/generated/align.py 中将 rim 与 A_PICK 保存的 arm 传给 align。空筒基线、量筒直立与筒口位置是三个独立事实。对准后使用最新的 alignment_valid、return_path_clear 和 readout_visible。几何定位本身无法证明实际液流落点。
