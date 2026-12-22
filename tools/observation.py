import time

from .runtime import read, save

PHONE_STREAMS = {
    "tailscale": "rtsp://100.104.31.114:554/stream",
    "lan": "rtsp://10.180.240.61:554/stream",
}


def check_frame(rt, frame, pose):
    ttl = rt.calibration["controller"]["observation_ttl_s"]
    if not ttl or not 0 <= time.time() - frame["timestamp"] <= ttl:
        raise ValueError("expired frame or missing TTL")
    if not pose or frame["pose"] != pose or frame["run_id"] != rt.task["run_id"]:
        raise ValueError("missing pose or changed context")
    if frame["calibration_id"] != rt.calibration["calibration_id"]:
        raise ValueError("changed calibration")
    return frame


def latest(rt, camera, pose):
    frames = read(rt.directory / "observations/metadata.json")
    return check_frame(rt, frames[camera], pose)


def capture(rt, action, camera):
    def acquire(action_id):
        folder = rt.directory / "observations"
        sample = rt.backend.capture(camera)
        frame = dict(camera=camera, timestamp=sample["timestamp"], pose=sample["pose"],
                     run_id=rt.task["run_id"], calibration_id=rt.calibration["calibration_id"])
        check_frame(rt, frame, frame["pose"])
        formats = {"rgb": "jpg"}
        if camera == "head":
            formats["depth"] = "npy"
        for key, suffix in formats.items():
            data = sample[key]
            if not data:
                raise ValueError(f"empty {key}")
            path = folder / f"{camera}_{action_id}.{suffix}"
            path.write_bytes(data)
            frame[key] = str(path)
        index = folder / "metadata.json"
        frames = read(index) if index.exists() else {}
        frames[camera] = frame
        save(index, frames)
        return frame

    return rt.call(action, {"camera": camera}, acquire)


def observe_head(rt):
    return capture(rt, "observe_head", "head")


def observe_wrist(rt, arm):
    return capture(rt, "observe_wrist", arm + "_wrist")


def observe_phone(rt, network="tailscale"):
    """Capture one external RGB frame. Reception time is not an exposure timestamp."""
    def acquire(action_id):
        import cv2

        stream = cv2.VideoCapture(
            PHONE_STREAMS[network], cv2.CAP_FFMPEG,
            [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000, cv2.CAP_PROP_READ_TIMEOUT_MSEC, 5000],
        )
        try:
            ok, pixels = stream.read()
            received_at = time.time()
        finally:
            stream.release()
        if not ok:
            raise RuntimeError(f"OctoStream frame unavailable via {network}")

        folder = rt.directory / "observations/phone"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{action_id}.jpg"
        if not cv2.imwrite(str(path), pixels):
            raise OSError(f"could not save {path}")
        height, width = pixels.shape[:2]
        frame = dict(camera="phone", network=network, received_at=received_at,
                     run_id=rt.task["run_id"], width=width, height=height, rgb=str(path))
        save(folder / "metadata.json", frame)
        return frame

    return rt.call("observe_phone", {"network": network}, acquire)


if __name__ == "__main__":
    import argparse
    import json

    from .runtime import Runtime

    parser = argparse.ArgumentParser(description="Capture an OctoStream phone frame")
    parser.add_argument("--network", choices=PHONE_STREAMS, default="tailscale")
    args = parser.parse_args()
    print(json.dumps(observe_phone(Runtime(), args.network)))
