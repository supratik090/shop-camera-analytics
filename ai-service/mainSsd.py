import requests
import cv2
import numpy as np
from deep_sort_realtime.deepsort_tracker import DeepSort
from datetime import datetime
import logging
import time
import os
from flask import Flask, Response
import threading

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "mainSsd.properties")


def load_properties(path):
    props = {}
    with open(path, "r", encoding="utf-8") as config_file:
        for raw_line in config_file:
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            key, value = line.split("=", 1)
            props[key.strip()] = value.strip()
    return props


def get_int(props, key):
    return int(props[key])


def get_float(props, key):
    return float(props[key])


def get_bool(props, key):
    return props[key].strip().lower() == "true"


CONFIG = load_properties(CONFIG_PATH)



# ================= FLASK STREAM =================
app = Flask(__name__)

latest_frame = None   # shared frame between loop & web

def generate():
    global latest_frame

    while True:
        if latest_frame is None:
            continue

        ret, jpeg = cv2.imencode('.jpg', latest_frame)
        if not ret:
            continue

        frame_bytes = jpeg.tobytes()

        yield (b'--frame\r\n'
               b'Content-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n')


@app.route('/video')
def video_feed():
    return Response(generate(),
                    mimetype='multipart/x-mixed-replace; boundary=frame')


# ================= PERFORMANCE =================
frame_count = 0
SKIP_FRAMES = get_int(CONFIG, "SKIP_FRAMES")

# ================= STORAGE =================
CAPTURE_DIR = os.path.join(BASE_DIR, CONFIG["CAPTURE_DIR"])
os.makedirs(CAPTURE_DIR, exist_ok=True)
IS_CAPTURE_ENABLED = get_bool(CONFIG, "IS_CAPTURE_ENABLED")

# ================= LOGGER =================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger("AI-SERVICE")

# ================= CONFIG =================
STREAM_URL = CONFIG["STREAM_URL"]
FRAME_WIDTH = get_int(CONFIG, "FRAME_WIDTH")
FRAME_HEIGHT = get_int(CONFIG, "FRAME_HEIGHT")

# -------- STAFF ZONE --------
IS_STAFF_DETECTION_ENABLED = get_bool(CONFIG, "IS_STAFF_DETECTION_ENABLED")
STAFF_ZONE_START_X = get_int(CONFIG, "STAFF_ZONE_START_X")
STAFF_ZONE_END_X = get_int(CONFIG, "STAFF_ZONE_END_X")
STAFF_ZONE_START_Y = get_int(CONFIG, "STAFF_ZONE_START_Y")
STAFF_ZONE_END_Y = get_int(CONFIG, "STAFF_ZONE_END_Y")
STAFF_MIN_FRAMES = get_int(CONFIG, "STAFF_MIN_FRAMES")

# -------- ENTRY ZONE --------
ENTRY_ZONE_START_X = get_int(CONFIG, "ENTRY_ZONE_START_X")
ENTRY_ZONE_END_X = get_int(CONFIG, "ENTRY_ZONE_END_X")
ENTRY_ZONE_START_Y = get_int(CONFIG, "ENTRY_ZONE_START_Y")
ENTRY_ZONE_END_Y = get_int(CONFIG, "ENTRY_ZONE_END_Y")

ENTRY_TIME_SEC = get_int(CONFIG, "ENTRY_TIME_SEC")
EXIT_TIME_SEC = get_int(CONFIG, "EXIT_TIME_SEC")
MAX_DISAPPEAR_TIME = get_int(CONFIG, "MAX_DISAPPEAR_TIME")

# -------- REASSOCIATION --------
REASSOCIATE_DISTANCE = get_int(CONFIG, "REASSOCIATE_DISTANCE")
LOST_BUFFER_TIME = get_int(CONFIG, "LOST_BUFFER_TIME")

# -------- API --------
SESSION_API_URL = CONFIG["SESSION_API_URL"]
PERSON_ID_API_URL = CONFIG["PERSON_ID_API_URL"]
CAMERA_ID = CONFIG["CAMERA_ID"]
PATH_SAMPLE_INTERVAL_SEC = get_int(CONFIG, "PATH_SAMPLE_INTERVAL_SEC")

# ================= MOBILENET SSD =================
prototxt = os.path.join(BASE_DIR, CONFIG["PROTOTXT"])
model_weights = os.path.join(BASE_DIR, CONFIG["MODEL_WEIGHTS"])

net = cv2.dnn.readNetFromCaffe(prototxt, model_weights)
net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
net.setPreferableTarget(cv2.dnn.DNN_TARGET_CPU)

PERSON_CLASS_ID = get_int(CONFIG, "PERSON_CLASS_ID")
CONF_THRESHOLD = get_float(CONFIG, "CONF_THRESHOLD")

# ================= TRACKER =================
tracker = DeepSort(
    max_age=get_int(CONFIG, "TRACKER_MAX_AGE"),
    n_init=get_int(CONFIG, "TRACKER_N_INIT"),
    max_cosine_distance=get_float(CONFIG, "TRACKER_MAX_COSINE_DISTANCE")
)

# ================= STATE =================
people = {}
lost_people = {}

IN_COUNT = 0
OUT_COUNT = 0

# ================= HELPERS =================
def save_snapshot(frame, person_id):
    if not IS_CAPTURE_ENABLED:
        return None

    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    filename = f"{CAPTURE_DIR}/person_{person_id}_{timestamp}.jpg"

    try:
        cv2.imwrite(filename, frame)
        logger.info(f"📸 Image saved: {filename}")
        return filename
    except Exception as e:
        logger.error(f"❌ Image save failed: {e}")
        return None

def now():
    return datetime.utcnow().isoformat()

def is_same_person(cx1, cy1, cx2, cy2):
    dist = ((cx1 - cx2)**2 + (cy1 - cy2)**2) ** 0.5
    return dist < REASSOCIATE_DISTANCE

def get_next_person_id():
    try:
        res = requests.get(PERSON_ID_API_URL, timeout=2)
        if res.status_code != 200:
            logger.warning(f"⚠️ Person ID allocation failed {res.status_code}")
            return None
        return int(res.json()["personId"])
    except Exception as e:
        logger.error(f"❌ Person ID API error: {e}")
        return None


def sample_path_point(person, current_time):
    if not person["entry_done"]:
        return

    last_sample_time = person.get("last_path_sample_time")
    if last_sample_time is not None and current_time - last_sample_time < PATH_SAMPLE_INTERVAL_SEC:
        return

    person["path_points"].append({
        "ts": now(),
        "x": person["cx"],
        "y": person["cy"]
    })
    person["last_path_sample_time"] = current_time


def send_session(person_id, entry_time, exit_time, image_path=None, path_points=None):
    try:
        payload = {
            "personId": person_id,
            "entryTime": entry_time,
            "exitTime": exit_time,
            "cameraId": CAMERA_ID,
            "image": image_path,
            "path": path_points or []
        }
        res = requests.post(SESSION_API_URL, json=payload, timeout=5)

        if res.status_code == 200:
            logger.info(f"✅ Session saved for ID={person_id}")
        else:
            logger.warning(f"⚠️ API failed {res.status_code}")

    except Exception as e:
        logger.error(f"❌ API error: {e}")


def move_person_to_lost(person_id, person, current_time, reason, pending_exit_time=None):
    lost_people[person_id] = {
        **person,
        "lost_time": current_time,
        "cx": person["cx"],
        "cy": person["cy"],
        "pending_exit_time": pending_exit_time,
        "lost_reason": reason
    }
    logger.info(f"🕒 Hold lost ID={person_id} reason={reason}")


def finalize_expired_lost_people(current_time):
    global OUT_COUNT

    for lost_id in list(lost_people.keys()):
        person = lost_people[lost_id]

        if current_time - person["lost_time"] <= LOST_BUFFER_TIME:
            continue

        pending_exit_time = person.get("pending_exit_time")

        if person["entry_done"] and not person["exit_done"] and pending_exit_time:
            person["exit_done"] = True
            OUT_COUNT += 1

            logger.info(
                f"🚶 EXIT Finalized | ID={lost_id} | "
                f"reason={person.get('lost_reason', 'unknown')} | OUT={OUT_COUNT}"
            )

            send_session(
                lost_id,
                person["entry_time"],
                pending_exit_time,
                None,
                person.get("path_points", [])
            )

        del lost_people[lost_id]

def mjpeg_stream(url):
    logger.info("Connecting to MJPEG stream...")
    try:
        stream = requests.get(url, stream=True, timeout=10)
        logger.info("✅ MJPEG stream connected")
    except Exception as e:
        logger.error(f"❌ Stream failed: {e}")
        return

    bytes_data = b""

    for chunk in stream.iter_content(chunk_size=1024):
        if not chunk:
            continue

        bytes_data += chunk

        a = bytes_data.find(b'\xff\xd8')  # start
        b = bytes_data.find(b'\xff\xd9')  # end

        if a != -1 and b != -1 and b > a:
            jpg = bytes_data[a:b+2]
            bytes_data = bytes_data[b+2:]   # keep remaining

            if len(jpg) < 100:   # 🔥 skip corrupted tiny frames
                continue

            try:
                frame = cv2.imdecode(
                    np.frombuffer(jpg, dtype=np.uint8),
                    cv2.IMREAD_COLOR
                )

                if frame is None:
                    continue

                yield frame

            except Exception as e:
                logger.warning(f"⚠️ Decode skipped: {e}")
                continue


def rtsp_stream(url):
    logger.info("Connecting to RTSP stream...")
    capture = cv2.VideoCapture(url)

    if not capture.isOpened():
        logger.error("❌ RTSP stream failed to open")
        return

    logger.info("✅ RTSP stream connected")

    try:
        while True:
            ret, frame = capture.read()
            if not ret or frame is None:
                logger.warning("⚠️ RTSP frame read failed")
                break

            yield frame
    finally:
        capture.release()


def open_stream(url):
    normalized_url = url.strip().lower()

    if normalized_url.startswith(("rtsp://", "rtsps://")):
        return rtsp_stream(url)

    return mjpeg_stream(url)


# ================= START FLASK SERVER =================
threading.Thread(
    target=lambda: app.run(
        host=CONFIG["FLASK_HOST"],
        port=get_int(CONFIG, "FLASK_PORT"),
        debug=False,
        use_reloader=False
    ),
    daemon=True
).start()

# ================= MAIN LOOP =================
while True:
    try:
        for frame in open_stream(STREAM_URL):

            frame_count += 1
            if frame_count % SKIP_FRAMES != 0:
                continue

            frame = cv2.resize(frame, (FRAME_WIDTH, FRAME_HEIGHT))
            current_time = time.time()

            # ================= MOBILENET SSD =================
            blob = cv2.dnn.blobFromImage(frame, 0.007843, (300, 300), 127.5)
            net.setInput(blob)
            detections_raw = net.forward()

            detections = []
            (h, w) = frame.shape[:2]

            for i in range(detections_raw.shape[2]):
                confidence = detections_raw[0, 0, i, 2]

                if confidence > CONF_THRESHOLD:
                    class_id = int(detections_raw[0, 0, i, 1])

                    if class_id != PERSON_CLASS_ID:
                        continue

                    box = detections_raw[0, 0, i, 3:7] * np.array([w, h, w, h])
                    (x1, y1, x2, y2) = box.astype("int")

                    detections.append(([x1, y1, x2 - x1, y2 - y1], confidence, "person"))

            # ================= TRACKING =================
            tracks = tracker.update_tracks(detections, frame=frame)

            for track in tracks:
                if not track.is_confirmed():
                    continue

                track_id = track.track_id
                l, t, r, b = map(int, track.to_ltrb())

                cx = int((l + r) / 2)
                cy = int(t + (b - t) * 0.15)

                # ===== INIT =====
                if track_id not in people:

                    matched_id = None

                    for old_id in list(lost_people.keys()):
                        old = lost_people[old_id]

                        if current_time - old["lost_time"] > LOST_BUFFER_TIME:
                            continue

                        if is_same_person(cx, cy, old["cx"], old["cy"]):
                            matched_id = old_id
                            break

                    if matched_id:
                        people[track_id] = lost_people[matched_id]
                        people[track_id]["person_id"] = matched_id
                        people[track_id]["exit_mark_time"] = None
                        people[track_id]["pending_exit_time"] = None
                        people[track_id]["exit_done"] = False
                        del lost_people[matched_id]
                        logger.info(f"🔁 Re-ID track={track_id} -> person={matched_id}")
                    else:
                        person_id = get_next_person_id()
                        if person_id is None:
                            logger.warning("⚠️ Skipping new track because no person ID could be allocated")
                            continue

                        people[track_id] = {
                            "person_id": person_id,
                            "first_seen": current_time,
                            "last_seen": current_time,
                            "in_zone": False,
                            "entry_done": False,
                            "exit_done": False,
                            "entry_time": None,
                            "exit_mark_time": None,
                            "pending_exit_time": None,
                            "path_points": [],
                            "last_path_sample_time": None,
                            "cx": cx,
                            "cy": cy,
                            "is_staff": False,
                            "staff_frames": 0
                        }
                        logger.info(f"👤 New ID={person_id} track={track_id}")

                person = people[track_id]
                person_id = person["person_id"]

                person["last_seen"] = current_time
                person["cx"] = cx
                person["cy"] = cy

                # ================= STAFF =================
                in_staff_zone = (
                    STAFF_ZONE_START_X <= cx <= STAFF_ZONE_END_X and
                    STAFF_ZONE_START_Y <= cy <= STAFF_ZONE_END_Y
                )

                if IS_STAFF_DETECTION_ENABLED:
                    if in_staff_zone:
                        person["staff_frames"] += 1
                        if person["staff_frames"] > STAFF_MIN_FRAMES:
                            person["is_staff"] = True
                    else:
                        person["staff_frames"] = 0

                    if person["is_staff"]:
                        continue

                # ================= ZONE =================
                in_zone = (
                    ENTRY_ZONE_START_X <= cx <= ENTRY_ZONE_END_X and
                    ENTRY_ZONE_START_Y <= cy <= ENTRY_ZONE_END_Y
                )

                if in_zone:
                    if not person["in_zone"]:
                        person["first_seen"] = current_time
                        person["in_zone"] = True

                    duration = current_time - person["first_seen"]

                    if duration >= ENTRY_TIME_SEC and not person["entry_done"]:
                        person["entry_done"] = True
                        person["entry_time"] = now()
                        person["path_points"] = []
                        person["last_path_sample_time"] = None
                        IN_COUNT += 1
                        logger.info(f"🚪 ENTRY | ID={person_id} | IN={IN_COUNT}")

                    person["exit_mark_time"] = None

                else:
                    if person["in_zone"]:
                        person["in_zone"] = False
                        person["exit_mark_time"] = current_time

                    if person["exit_mark_time"]:
                        if current_time - person["exit_mark_time"] >= EXIT_TIME_SEC:

                            if person["entry_done"] and not person["exit_done"]:
                                person["pending_exit_time"] = now()
                                move_person_to_lost(
                                    person_id,
                                    person,
                                    current_time,
                                    "zone_exit",
                                    person["pending_exit_time"]
                                )

                            del people[track_id]
                            continue

                sample_path_point(person, current_time)

                # ================= DRAW =================
                color = (0,255,0) if in_zone else (0,0,255)
                cv2.rectangle(frame, (l, t), (r, b), color, 2)
                # ================= DRAW =================
                color = (0,255,0) if in_zone else (0,0,255)
                cv2.rectangle(frame, (l, t), (r, b), color, 2)

                # 🔴 BIG CENTER DOT (high visibility)
                cv2.circle(frame, (cx, cy), 8, (0, 0, 255), -1)   # solid red

                # ⚪ outer ring (for contrast)
                cv2.circle(frame, (cx, cy), 12, (255, 255, 255), 2)

                cv2.putText(
                    frame,
                    f"({cx},{cy})",
                    (cx + 10, cy - 10),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.5,
                    (0,255,255),
                    2
                )

                # 🏷️ LABEL
                label = f"ID {person_id}"

                if person["entry_done"] and not person["exit_done"]:
                    label += " IN"
                elif person["exit_done"]:
                    label += " OUT"

                cv2.putText(
                    frame,
                    label,
                    (l, t - 10),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.5,
                    (255,255,255),
                    2
                )

            # ================= CLEANUP =================
            for tid in list(people.keys()):
                if current_time - people[tid]["last_seen"] > MAX_DISAPPEAR_TIME:
                    person = people[tid]

                    if person["entry_done"] and not person["exit_done"]:
                        person["pending_exit_time"] = now()

                    move_person_to_lost(
                        person["person_id"],
                        person,
                        current_time,
                        "track_lost",
                        person.get("pending_exit_time")
                    )

                    del people[tid]

            finalize_expired_lost_people(current_time)

            # ================= DISPLAY =================

            # ================= DRAW ENTRY ZONE =================
            overlay = frame.copy()

            # Filled transparent zone
            cv2.rectangle(
                overlay,
                (ENTRY_ZONE_START_X, ENTRY_ZONE_START_Y),
                (ENTRY_ZONE_END_X, ENTRY_ZONE_END_Y),
                (0, 255, 255),
                -1
            )

            # transparency
            alpha = 0.25
            frame = cv2.addWeighted(overlay, alpha, frame, 1 - alpha, 0)

            # border
            cv2.rectangle(
                frame,
                (ENTRY_ZONE_START_X, ENTRY_ZONE_START_Y),
                (ENTRY_ZONE_END_X, ENTRY_ZONE_END_Y),
                (0, 255, 255),
                2
            )

            # label
            cv2.putText(
                frame,
                "ENTRY ZONE",
                (ENTRY_ZONE_START_X + 10, ENTRY_ZONE_START_Y - 10),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (0, 255, 255),
                2
            )

            # ================= STAFF ZONE =================
            if IS_STAFF_DETECTION_ENABLED:
                cv2.rectangle(
                    frame,
                    (STAFF_ZONE_START_X, STAFF_ZONE_START_Y),
                    (STAFF_ZONE_END_X, STAFF_ZONE_END_Y),
                    (255, 0, 0),
                    2
                )

                cv2.putText(
                    frame,
                    "STAFF ZONE",
                    (STAFF_ZONE_START_X + 10, max(20, STAFF_ZONE_START_Y - 10)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.5,
                    (255, 0, 0),
                    2
                )

            # ================= COUNTERS =================
            inside = IN_COUNT - OUT_COUNT

            # background panel
            cv2.rectangle(frame, (10, 10), (230, 140), (0, 0, 0), -1)

            cv2.putText(frame, f"IN: {IN_COUNT}", (20, 40),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0,255,0), 2)

            cv2.putText(frame, f"OUT: {OUT_COUNT}", (20, 80),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0,0,255), 2)

            cv2.putText(frame, f"INSIDE: {inside}", (20, 120),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255,255,0), 2)

# ================= UPDATE FRAME FOR FLASK =================
            latest_frame = frame.copy()
#             cv2.imshow("Retail Analytics AI", frame)
#
#             if cv2.waitKey(1) & 0xFF == 27:
#                 break

        break

    except Exception as e:
        logger.error(f"Stream error: {e}")
        time.sleep(2)

cv2.destroyAllWindows()
