"""Wake the USB cameras. After a replug they can deliver black frames until auto-exposure is set explicitly."""
import pathlib, time
import cv2


def wake(path, frames=25):
    """Open the camera, set auto exposure, read a few frames, return the mean brightness of the last one."""
    cap = cv2.VideoCapture(str(pathlib.Path(path).resolve()), cv2.CAP_V4L2)
    cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, 3)
    mean = -1.0
    for _ in range(frames):
        ok, f = cap.read()
        if ok:
            mean = float(f.mean())
        time.sleep(0.02)
    cap.release()
    return mean


def wake_all(paths):
    return {p.split("/")[-1]: wake(p) for p in paths}
