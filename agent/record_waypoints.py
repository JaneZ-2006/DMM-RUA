"""从量子一号 Pro 读取并保存 A、B 停车位姿。"""

import argparse
import json
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", required=True, help="SDK 地址，格式为 IP:端口")
    parser.add_argument("--map", dest="map_name", required=True, help="当前定位用的地图名")
    parser.add_argument("--point", choices=("A", "B"), help="只采指定点，默认依次采 A、B")
    parser.add_argument(
        "--output", type=Path,
        default=Path(__file__).resolve().parents[1] / "docs" / "quanta-waypoints.json",
        help="点位 JSON 文件",
    )
    args = parser.parse_args()

    if args.output.exists():
        record = json.loads(args.output.read_text(encoding="utf-8"))
        if record["map_name"] != args.map_name:
            parser.error(f"{args.output} 属于地图 {record['map_name']}，请用 --output 指定新文件")
    else:
        record = {
            "robot": args.server,
            "map_name": args.map_name,
            "frame_id": "map",
            "waypoints": {},
        }

    import grpc
    from x2robot.sdk import ChassisControllerStub

    with grpc.insecure_channel(args.server) as channel:
        chassis = ChassisControllerStub(channel)
        for point in (args.point,) if args.point else ("A", "B"):
            input(f"请把机器人停到 {point} 点，确认车头朝向并停稳后按回车 ")
            try:
                pose = chassis.get_global_position(timeout=3.0)
            except grpc.RpcError as error:
                parser.exit(1, f"读取 {point} 点失败，请确认地图定位正在运行。SDK 返回 {error.details()}\n")

            record["waypoints"][point] = {
                "x": pose.x,
                "y": pose.y,
                "yaw": pose.yaw,
                "captured_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            }
            with NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=args.output.parent, delete=False,
            ) as temporary:
                json.dump(record, temporary, ensure_ascii=False, indent=2)
                temporary.write("\n")
            Path(temporary.name).replace(args.output)
            print(f"已保存 {point} 点 ({pose.x:.4f} m, {pose.y:.4f} m, {pose.yaw:.4f} rad) → {args.output}")


if __name__ == "__main__":
    main()
