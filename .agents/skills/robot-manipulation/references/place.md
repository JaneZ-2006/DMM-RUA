# PLACE 把瓶子送回原始标记

在 programs/generated/place.py 中，从 ctx.previous["A_PICK"]["artifacts"]["origin"] 取接触前的托盘局部位姿。底盘回到 A 并停稳后，用 ctx.locate("tray_A") 获取当前 T_arm_tray_A。

后端应按列向量约定求解目标。以下等式用于检查量纲、乘法顺序和基准点。

```text
T_arm_bottle_goal = T_arm_tray_A_now · T_tray_A_bottle_start
T_arm_ee_goal = T_arm_bottle_goal · inverse(T_ee_bottle_now)
```

place 接受 tray 和 origin 两个原始变换。传入预先相乘的结果会让后端重复转换。持瓶关系变化时先恢复可靠的 T_ee_bottle_now。原位被占用或被遮挡时，分别报告占用和观测不足，避免混淆。

用 slot_free 核实原位空闲。支撑、释放和退让由 place 的本地控制器完成。返回后将 at_origin、bottle_stable、gripper_clear 与 bottle_held 一起解释。若已松爪但目标被遮挡，只恢复目标观测；若瓶体仍与夹爪接触，按恢复流程处理。禁止用重复放置来获取缺失证据。
