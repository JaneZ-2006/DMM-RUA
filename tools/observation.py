import time

from .runtime import read, save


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
