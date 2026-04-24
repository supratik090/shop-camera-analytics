import os
import time

import cv2
import numpy as np
import requests


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "mainSsd.properties")
WINDOW_NAME = "Zone Setup"


def load_properties(path):
    props = {}
    with open(path, "r", encoding="utf-8") as config_file:
        for raw_line in config_file:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            props[key.strip()] = value.strip()
    return props


def update_properties_file(path, updates):
    with open(path, "r", encoding="utf-8") as config_file:
        lines = config_file.readlines()

    updated_keys = set()
    output_lines = []

    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            output_lines.append(line)
            continue

        key, _ = stripped.split("=", 1)
        key = key.strip()

        if key in updates:
            output_lines.append(f"{key}={updates[key]}\n")
            updated_keys.add(key)
        else:
            output_lines.append(line)

    missing_keys = [key for key in updates if key not in updated_keys]
    if missing_keys and output_lines and output_lines[-1].strip():
        output_lines.append("\n")

    for key in missing_keys:
        output_lines.append(f"{key}={updates[key]}\n")

    with open(path, "w", encoding="utf-8") as config_file:
        config_file.writelines(output_lines)


def mjpeg_first_frame(url, timeout_seconds=15):
    response = requests.get(url, stream=True, timeout=10)
    response.raise_for_status()

    bytes_data = b""
    start_time = time.time()

    try:
        for chunk in response.iter_content(chunk_size=1024):
            if time.time() - start_time > timeout_seconds:
                raise RuntimeError("Timed out while reading MJPEG frame")

            if not chunk:
                continue

            bytes_data += chunk
            start_index = bytes_data.find(b"\xff\xd8")
            end_index = bytes_data.find(b"\xff\xd9")

            if start_index == -1 or end_index == -1 or end_index <= start_index:
                continue

            jpg = bytes_data[start_index:end_index + 2]
            bytes_data = bytes_data[end_index + 2:]

            frame = cv2.imdecode(np.frombuffer(jpg, dtype=np.uint8), cv2.IMREAD_COLOR)
            if frame is not None:
                return frame
    finally:
        response.close()

    raise RuntimeError("Could not decode a valid MJPEG frame")


def rtsp_first_frame(url, timeout_seconds=15):
    capture = cv2.VideoCapture(url)
    if not capture.isOpened():
        capture.release()
        raise RuntimeError("Could not open RTSP stream")

    deadline = time.time() + timeout_seconds
    try:
        while time.time() < deadline:
            ret, frame = capture.read()
            if ret and frame is not None:
                return frame
        raise RuntimeError("Timed out while reading RTSP frame")
    finally:
        capture.release()


def get_first_frame(stream_url):
    normalized = stream_url.strip().lower()
    if normalized.startswith(("rtsp://", "rtsps://")):
        return rtsp_first_frame(stream_url)
    return mjpeg_first_frame(stream_url)


def normalize_rect(start_point, end_point):
    x1, y1 = start_point
    x2, y2 = end_point
    return (
        min(x1, x2),
        min(y1, y2),
        max(x1, x2),
        max(y1, y2),
    )


class ZoneSelector:
    def __init__(self, frame):
        self.base_frame = frame
        self.current_zone = "staff"
        self.drag_start = None
        self.drag_end = None
        self.is_drawing = False
        self.completed_zones = {}
        self.cancelled = False

    def handle_mouse(self, event, x, y, _flags, _param):
        if event == cv2.EVENT_LBUTTONDOWN:
            self.drag_start = (x, y)
            self.drag_end = (x, y)
            self.is_drawing = True
        elif event == cv2.EVENT_MOUSEMOVE and self.is_drawing:
            self.drag_end = (x, y)
        elif event == cv2.EVENT_LBUTTONUP and self.is_drawing:
            self.drag_end = (x, y)
            self.is_drawing = False

    def current_rect(self):
        if self.drag_start is None or self.drag_end is None:
            return None
        return normalize_rect(self.drag_start, self.drag_end)

    def confirm_current_zone(self):
        rect = self.current_rect()
        if rect is None:
            return False

        x1, y1, x2, y2 = rect
        if x1 == x2 or y1 == y2:
            return False

        self.completed_zones[self.current_zone] = rect
        self.drag_start = None
        self.drag_end = None
        self.is_drawing = False

        if self.current_zone == "staff":
            self.current_zone = "entry"
        else:
            self.current_zone = None
        return True

    def skip_staff_zone(self):
        if self.current_zone != "staff":
            return
        self.completed_zones["staff"] = None
        self.drag_start = None
        self.drag_end = None
        self.is_drawing = False
        self.current_zone = "entry"

    def reset_current_zone(self):
        self.drag_start = None
        self.drag_end = None
        if self.current_zone is not None:
            self.completed_zones.pop(self.current_zone, None)

    def draw(self):
        frame = self.base_frame.copy()

        entry_rect = self.completed_zones.get("entry")
        staff_rect = self.completed_zones.get("staff")

        if entry_rect:
            x1, y1, x2, y2 = entry_rect
            cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 255), 2)
            cv2.putText(
                frame,
                "ENTRY ZONE",
                (x1 + 10, max(20, y1 - 10)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (0, 255, 255),
                2
            )

        if staff_rect:
            x1, y1, x2, y2 = staff_rect
            cv2.rectangle(frame, (x1, y1), (x2, y2), (255, 0, 0), 2)
            cv2.putText(
                frame,
                "STAFF ZONE",
                (x1 + 10, max(20, y1 - 10)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (255, 0, 0),
                2
            )

        current_rect = self.current_rect()
        if self.current_zone and current_rect:
            x1, y1, x2, y2 = current_rect
            color = (255, 0, 0) if self.current_zone == "staff" else (0, 255, 255)
            label = "DRAW STAFF ZONE" if self.current_zone == "staff" else "DRAW ENTRY ZONE"
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
            cv2.putText(
                frame,
                label,
                (x1 + 10, max(20, y1 - 10)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                color,
                2
            )

        instructions = [
            "Drag with mouse to draw the current zone",
            "Press Enter/Space to confirm current zone",
            "Press r to reset current selection",
            "Press s to skip staff zone",
            "Press q or Esc to quit without saving",
        ]

        status = "Current: complete" if self.current_zone is None else f"Current: {self.current_zone.upper()}"

        panel_height = 155
        cv2.rectangle(frame, (10, 10), (700, panel_height), (0, 0, 0), -1)
        cv2.putText(frame, status, (20, 35), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)

        y = 60
        for line in instructions:
            cv2.putText(frame, line, (20, y), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (220, 220, 220), 1)
            y += 22

        return frame


def main():
    props = load_properties(CONFIG_PATH)
    stream_url = props["STREAM_URL"]
    frame_width = int(props["FRAME_WIDTH"])
    frame_height = int(props["FRAME_HEIGHT"])

    print("Opening stream and grabbing a frame...")
    frame = get_first_frame(stream_url)
    frame = cv2.resize(frame, (frame_width, frame_height))

    selector = ZoneSelector(frame)

    cv2.namedWindow(WINDOW_NAME)
    cv2.setMouseCallback(WINDOW_NAME, selector.handle_mouse)

    while True:
        cv2.imshow(WINDOW_NAME, selector.draw())
        key = cv2.waitKey(20) & 0xFF

        if key in (13, 32):
            selector.confirm_current_zone()
            if selector.current_zone is None:
                break
        elif key == ord("r"):
            selector.reset_current_zone()
        elif key == ord("s"):
            selector.skip_staff_zone()
        elif key in (27, ord("q")):
            selector.cancelled = True
            break

    cv2.destroyAllWindows()

    if selector.cancelled or "entry" not in selector.completed_zones:
        print("Zone setup cancelled. No changes were written.")
        return

    entry_rect = selector.completed_zones["entry"]
    staff_rect = selector.completed_zones.get("staff")

    updates = {
        "ENTRY_ZONE_START_X": str(entry_rect[0]),
        "ENTRY_ZONE_END_X": str(entry_rect[2]),
        "ENTRY_ZONE_START_Y": str(entry_rect[1]),
        "ENTRY_ZONE_END_Y": str(entry_rect[3]),
    }

    if staff_rect:
        updates.update({
            "IS_STAFF_DETECTION_ENABLED": "true",
            "STAFF_ZONE_START_X": str(staff_rect[0]),
            "STAFF_ZONE_END_X": str(staff_rect[2]),
            "STAFF_ZONE_START_Y": str(staff_rect[1]),
            "STAFF_ZONE_END_Y": str(staff_rect[3]),
        })
    else:
        updates["IS_STAFF_DETECTION_ENABLED"] = "false"

    update_properties_file(CONFIG_PATH, updates)

    print(f"Updated zone settings in {CONFIG_PATH}")
    print(f"Entry zone: {entry_rect}")
    if staff_rect:
        print(f"Staff zone: {staff_rect}")
    else:
        print("Staff zone: disabled")


if __name__ == "__main__":
    main()
