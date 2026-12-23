"""抓取和桌面放置共用的离线命令行入口。"""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from backends.simulation import Simulation
from evaluation.replay_evaluation import evaluate, prepare, simulated_calibration
from tools.runtime import TARGETS


def run_demo(operation):
    placing = operation == "place"
    name = "桌面放瓶" if placing else "取瓶"
    parser = argparse.ArgumentParser(description=f"离线模拟{name}归零，不连接设备。")
    if placing:
        parser.add_argument("--with-pick", action="store_true", help="先抓瓶归零，再放到桌面")
    parser.add_argument("--trial", type=int, choices=TARGETS, default=1, help="1 蓝瓶，2 红瓶，3 绿瓶")
    parser.add_argument("--arm", choices=("left", "right"), default="right")
    parser.add_argument("--record", type=Path, help="将路径、反馈和归档保存在新目录")
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        root = args.record or Path(directory)
        if args.record:
            root.mkdir()
        prepare(root, simulated_calibration(args.trial))
        workflow = "pick-place" if placing and args.with_pick else operation
        report = evaluate(root, Simulation(args.arm), args.trial, workflow=workflow)
    print("模拟动作", " → ".join(report["actions"]))
    if args.record:
        print("记录目录", args.record)
        print("run_id", report["run_id"])
    if report["status"] != "SUCCESS":
        raise SystemExit(report["reason"])
    if placing:
        print(f"模拟完成，{report['color']} 瓶已放稳，{report['arm']} 臂空爪归零。")
    else:
        print(f"模拟完成，{report['arm']} 臂持 {report['color']} 瓶归零。")
