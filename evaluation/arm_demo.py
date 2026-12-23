"""抓取和桌面放置共用的离线命令行入口。"""
import argparse
from itertools import groupby
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory

from backends.simulation import Simulation
from evaluation.replay_evaluation import evaluate, prepare, simulated_calibration
from tools.runtime import TARGETS


def format_steps(values):
    steps = [(value, len(list(group))) for value, group in groupby(values)]
    return " → ".join(f"{value}×{n}" if n > 1 else value for value, n in steps)


def run_demo(operation):
    placing = operation == "place"
    name = "桌面放瓶" if placing else "取瓶"
    parser = argparse.ArgumentParser(description=f"离线模拟{name}归零，不连接设备。")
    if placing:
        parser.add_argument("--with-pick", action="store_true", help="先抓瓶归零，再放到桌面")
    parser.add_argument("--trial", type=int, choices=TARGETS, default=1, help="1 蓝瓶，2 红瓶，3 绿瓶")
    parser.add_argument("--arm", choices=("left", "right"), default="right")
    parser.add_argument("--record", type=Path, help="将路径、反馈和归档保存在新目录")
    parser.add_argument("--step-m", type=float, default=0.025, help="模拟单步最大平移，单位 m")
    args = parser.parse_args()
    if not isfinite(args.step_m) or args.step_m <= 0:
        parser.error("--step-m 必须为有限正数")
    with TemporaryDirectory() as directory:
        root = args.record or Path(directory)
        if args.record:
            root.mkdir()
        prepare(root, simulated_calibration(args.trial, step_m=args.step_m))
        workflow = "pick-place" if placing and args.with_pick else operation
        report = evaluate(root, Simulation(args.arm), args.trial, workflow=workflow)
    print("模拟动作", format_steps(report["actions"]))
    if report["approach_steps_m"]:
        print("接近步长（毫米）", format_steps(f"{d * 1000:.2f}" for d in report["approach_steps_m"]))
    if args.record:
        print("记录目录", args.record)
        print("run_id", report["run_id"])
    if report["status"] != "SUCCESS":
        raise SystemExit(report["reason"])
    if placing:
        print(f"模拟完成，{report['color']} 瓶已放稳，{report['arm']} 臂空爪归零。")
    else:
        print(f"模拟完成，{report['arm']} 臂持 {report['color']} 瓶归零。")
