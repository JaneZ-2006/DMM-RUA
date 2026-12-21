# A_PICK 从候选到稳定持瓶

编写 programs/generated/grasp.py 的 run(ctx) 时，让后端提供当前帧的候选和测量，程序负责选择和交接。

## 选择候选

取 ctx.locate("grasp_candidates")。按 target_color 和 feasible 筛选，保留同一候选的 id、arm、origin。origin 表示接触前的 T_tray_A_bottle，包含朝向。空列表已触发 locate 的单次补采。

- 同色候选对应同一物体的不同接近方向时，可依据后端已有的路径净空、持瓶运输和倒液可达性排序。只有基础字段时沿用后端顺序。
- 多个物体颜色相同且身份不明时，根据当前托盘标记和可用的另一视角消歧。换帧后重新取候选。无法唯一定位时返回 REPLAN_REQUIRED 并指出缺少哪一项观测。
- 邻瓶遮挡时区分“看不清瓶身”和“没有夹爪通道”。补观测只能解决前者。后者需要新的可行候选。不要自行放宽净空或假定后端支持换抓。

## 解读执行反馈

grasp 包含接近、闭爪、试提和运输姿态。使用 ctx.act 返回后自动更新的 ctx.state。grip_verified、bottle_held、transport_ready 成立后，直接交接 origin 和 arm。

诊断试提时，将瓶身特征点和指垫中心的前后观测变换到同一参考系。纯平移时比较两者位移之差；有旋转时用末端相对变换预测特征点新位置。只有在特征可见且误差已标定时，残差才有判别力。夹爪有接触但瓶子没随动时，保留本轮反馈，按 knowledge/recovery_policy.md 处理。已有持物或动作结果未知时禁止重发抓取。
