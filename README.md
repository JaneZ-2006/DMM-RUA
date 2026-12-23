# DMM-RUA · 单臂抓瓶与桌面放瓶

在仓库根目录运行。离线模拟使用 Linux、Python 3.9+ 和标准库，不连接设备，也不调用 GPT。

| 命令 | 起点 | 终点 |
|---|---|---|
| `python3 -m pick` | 空爪零位 | 持瓶零位 |
| `python3 -m place` | 持瓶零位 | 瓶子在桌面放稳，空爪归零 |
| `python3 -m place --with-pick` | 空爪零位 | 连续抓放，空爪归零 |

默认使用右臂。可选 `--arm left` 或 `--arm right`，试次 `--trial 1/2/3` 依次选择蓝、红、绿瓶。单独放瓶使用模拟的持瓶初始状态。要让放瓶阶段接收本次抓取结果，使用 `--with-pick`。

## 小步闭环规划

每轮读取末端位姿和最新目标 → 规划一小步 → 独立校验 → 执行 → 用新反馈修正下一步。由[本地规划器](tools/incremental.py)重复这个过程，无需训练或在线调用模型。开爪、闭爪各按流程执行一次。

抓瓶时，`pregrasp` 和 `grasp` 都按实测夹爪末端到最新闭爪目标的直线距离调整步长。默认模拟中，距离在 10 厘米以上时每步最多走 25 毫米，进入 10 厘米后按剩余距离的四分之一缩小，最后 2 厘米内每步最多走 5 毫米。剩余距离不足一步时只走到目标。试提、放瓶和归零沿用各自的步长规则。实际运动速度由控制器决定。

运行 `python3 -m pick` 可查看接近步长。`25.00×9` 表示连续 9 步各规划移动 25 毫米。

```sh
python3 -m place --with-pick --step-m 0.01
```

上例把模拟中所有阶段的单步平移上限设为 1 厘米，默认 2.5 厘米。旋转与归零关节角分别限幅。步长过小可能耗尽阶段预算。

- 接近时持续追踪同一工作臂、瓶子和桌面目标，允许在标定范围内修正位姿。试提、退离以闭爪、松爪后的实测位置为基准，避免每步重复增加偏移。
- 目标丢失、偏移超限、反馈与指令不符或提前接触时停止。已执行过动作的阶段保留 `pending`，按[恢复流程](knowledge/recovery_policy.md)核实原动作。
- 该算法沿当前目标方向生成下一个子目标。避障、可达性判断、带载直立约束和实际插值仍由独立校验器和设备控制器负责。

## 修改流程

|  | 动作顺序 | 路径计算 | 手臂接口 | 执行与反馈 |
|---|---|---|---|---|
| 抓瓶 | [pick_and_home](pick/pipeline.py) | [抓瓶规划](pick/planner.py) | [PickArm](pick/arm.py) | [grasp](programs/generated/grasp.py) |
| 放瓶 | [place_and_home](place/pipeline.py) | [放瓶规划](place/planner.py) | [PlaceArm](place/arm.py) | [table_place](programs/generated/table_place.py) |

抓瓶时，试提确认无滑动才持瓶回程。放瓶时，确认桌面支撑才松爪，放稳并脱离后才空爪归零。两段都按同一侧手臂的[标定零位](tools/manipulation.py)验证关节反馈。关键判断标有 `# 安全检查`。

## 记录与回放

```sh
python3 -m place --with-pick --arm left --trial 2 --record /tmp/arm-demo
python3 -m evaluation.replay_evaluation --workflow pick-place --replay /tmp/arm-demo --run-id RUN_ID
python3 -m unittest discover -s tests -v
```

`--record` 指向新目录。用第一条命令输出的 run_id 替换 RUN_ID。单独抓瓶和单独放瓶的记录分别用 `--workflow pick` 和 `--workflow place`。目录中的 `runtime/*_path.json` 是初始参考位姿，`runtime/history.jsonl` 记录每步实际使用的起点、目标、子目标与反馈，`experience/` 保存每次尝试。回放需要新版逐步记录，旧版单次移动日志缺少中间观测。

## 真机接入

当前缺少设备侧控制器、独立运动校验器、实测标定和已登记的真机程序。请参考[设备连接说明](requirements.md#35-局域网与-ssh-登录)与[现场验证记录](knowledge/validated_motions.md)。

- [RealBackend](backends/real.py) 对接设备控制器。设备提供 bind、heartbeat、stop、state、get_ee_pose 和 execute，负责实时保护、断联停止和退出会话前的持物交接。定位和夹持观测由 state 返回。
- [会话](runtime/session.py) 用 `workflow="pick"`、`"place"` 或 `"pick-place"` 选择流程，默认单独抓瓶。传 trial 启动新任务，省略时恢复相同流程、模式和标定的活动任务。通过 [run_task](runtime/stage_executor.py) 执行。
- 每个动作须通过独立运动校验并核对动作 ID。实测参数填写在 [calibration.json](knowledge/calibration.json)。现场程序按标定版本登记在 [programs/validated/](programs/validated/)。

[阶段契约](knowledge/stage_contracts.md) · [动作表](knowledge/action_space.md) · [完成判据](knowledge/success_criteria.md) · [异常恢复](knowledge/recovery_policy.md)
