import requests
import cv2
import numpy as np
from ultralytics import YOLO
from deep_sort_realtime.deepsort_tracker import DeepSort
from datetime import datetime
import logging
import time

import os


frame_count = 0
SKIP_FRAMES = 3   # 👈 process every 2nd frame

CAPTURE_DIR = "captures"
os.makedirs(CAPTURE_DIR, exist_ok=True)

# ================= LOGGER =================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger("AI-SERVICE")

# ================= CONFIG =================
STREAM_URL = "http://185.194.123.84:8001/mjpg/video.mjpg"
FRAME_WIDTH = 960


# -------- STAFF ZONE --------
STAFF_ZONE_Y_MAX = 300      # 👈 above entry zone
STAFF_MIN_FRAMES = 40       # ~1–2 sec depending on FPS

# -------- ZONE (RECTANGLE) --------
ENTRY_ZONE_START_X = 150
ENTRY_ZONE_END_X = 960
ENTRY_ZONE_START_Y = 350
ENTRY_ZONE_END_Y = 540

ENTRY_TIME_SEC = 3
EXIT_TIME_SEC = 1
MAX_DISAPPEAR_TIME = 5

# -------- REASSOCIATION --------
REASSOCIATE_DISTANCE = 60
LOST_BUFFER_TIME = 5

# -------- API --------
SESSION_API_URL = "http://localhost:5010/session"
CAMERA_ID = "CAM_1"

# ================= MODEL =================
model = YOLO("yolov8s.pt")

# ================= TRACKER =================
tracker = DeepSort(max_age=50, n_init=2, max_cosine_distance=0.4)

# ================= STATE =================
people = {}
lost_people = {}

IN_COUNT = 0
OUT_COUNT = 0

# ================= HELPERS =================

def save_snapshot(frame, person_id):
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

def send_session(person_id, entry_time, exit_time, image_path=None):
    logger.info(f"✅ send_session invoked for ID={person_id}")
    try:
        payload = {
            "personId": str(person_id),
            "entryTime": entry_time,
            "exitTime": exit_time,
            "cameraId": CAMERA_ID,
            "image": image_path   # 👈 NEW FIELD
        }
        logger.info(f"✅ send_session invoked for ID={person_id} with payload {payload}")
        res = requests.post(SESSION_API_URL, json=payload, timeout=2)

        if res.status_code == 200:
            logger.info(f"✅ Session saved for ID={person_id}")
        else:
            logger.warning(f"⚠️ API failed {res.status_code}")

    except Exception as e:
        logger.error(f"❌ API error: {e}")

# ================= MJPEG STREAM =================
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
        bytes_data += chunk
        a = bytes_data.find(b'\xff\xd8')
        b = bytes_data.find(b'\xff\xd9')

        if a != -1 and b != -1:
            jpg = bytes_data[a:b+2]
            bytes_data = bytes_data[b+2:]
            frame = cv2.imdecode(np.frombuffer(jpg, dtype=np.uint8), cv2.IMREAD_COLOR)
            if frame is not None:
                yield frame

# ================= MAIN LOOP =================
while True:
    try:
        for frame in mjpeg_stream(STREAM_URL):

            frame_count += 1

            # 👇 skip frames
            if frame_count % SKIP_FRAMES != 0:
                continue
            frame = cv2.resize(frame, (FRAME_WIDTH, 540))
            current_time = time.time()

            # ================= YOLO =================
            results = model.predict(frame, classes=[0], conf=0.4, iou=0.5,verbose=False)

            detections = []
            if results[0].boxes is not None:
                boxes = results[0].boxes.xyxy.cpu().numpy()
                scores = results[0].boxes.conf.cpu().numpy()

                for box, score in zip(boxes, scores):
                    x1, y1, x2, y2 = box
                    detections.append(([x1, y1, x2 - x1, y2 - y1], score, "person"))

            # ================= TRACKING =================
            tracks = tracker.update_tracks(detections, frame=frame)

            for track in tracks:
                if not track.is_confirmed():
                    continue

                track_id = track.track_id
                l, t, w, h = map(int, track.to_ltrb())

                cx = int(l + w / 2)
                cy = int(t + h * 0.15)   # ✅ HEAD position

                # ===== INIT / REASSOCIATE =====
                if track_id not in people:

                    matched_id = None

                    for old_id in list(lost_people.keys()):
                        old = lost_people[old_id]

                        if current_time - old["lost_time"] > LOST_BUFFER_TIME:
                            del lost_people[old_id]
                            continue

                        if is_same_person(cx, cy, old["cx"], old["cy"]):
                            matched_id = old_id
                            break

                    if matched_id:
                        people[track_id] = lost_people[matched_id]
                        del lost_people[matched_id]
                        logger.info(f"🔁 Re-ID {track_id} -> {matched_id}")
                    else:
                        people[track_id] = {
                            "first_seen": current_time,
                            "last_seen": current_time,
                            "in_zone": False,
                            "entry_done": False,
                            "exit_done": False,
                            "entry_time": None,
                            "exit_mark_time": None,
                            "cx": cx,
                            "cy": cy,
                            "is_staff": False,
                            "staff_frames": 0
                        }
                        logger.info(f"👤 New ID={track_id}")

                person = people[track_id]

                # update
                person["last_seen"] = current_time
                person["cx"] = cx
                person["cy"] = cy

                # ================= STAFF DETECTION =================
                if cy < STAFF_ZONE_Y_MAX:

                    person["staff_frames"] += 1

                    if person["staff_frames"] > STAFF_MIN_FRAMES:
                        if not person["is_staff"]:
                            person["is_staff"] = True
                            logger.info(f"🧑‍💼 STAFF detected ID={track_id}")

                else:
                    # reset if they leave top area
                    person["staff_frames"] = 0

                if person["is_staff"]:
                    # draw but skip all logic
                    cv2.rectangle(frame, (l,t), (l+w,t+h), (255,255,0), 2)
                    cv2.putText(frame, "STAFF", (l, t-10),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255,255,0), 2)
                    continue

                # ================= ZONE =================
                in_zone = (
                    ENTRY_ZONE_START_X <= cx <= ENTRY_ZONE_END_X and
                    ENTRY_ZONE_START_Y <= cy <= ENTRY_ZONE_END_Y
                )

                # ===== INSIDE =====
                if in_zone:
                    if not person["in_zone"]:
                        person["first_seen"] = current_time
                        person["in_zone"] = True

                    duration = current_time - person["first_seen"]

                    if duration >= ENTRY_TIME_SEC and not person["entry_done"]:
                        person["entry_done"] = True
                        person["entry_time"] = now()

                        IN_COUNT += 1
                        logger.info(f"🚪 ENTRY | ID={track_id} | IN={IN_COUNT}")

                    person["exit_mark_time"] = None

                # ===== OUTSIDE =====
                else:
                    if person["in_zone"]:
                        person["in_zone"] = False
                        person["exit_mark_time"] = current_time

                    if person["exit_mark_time"]:
                        if current_time - person["exit_mark_time"] >= EXIT_TIME_SEC:

                            if person["entry_done"] and not person["exit_done"]:
                                person["exit_done"] = True
                                OUT_COUNT += 1

                                exit_time = now()

                                logger.info(f"🚶 EXIT Actual | ID={track_id} | OUT={OUT_COUNT}")

                                image_path = save_snapshot(frame, track_id)

                                send_session(
                                    track_id,
                                    person["entry_time"],
                                    exit_time,
                                    image_path
                                )


                            del people[track_id]
                            continue

                # ================= DRAW =================
                color = (0,255,0) if in_zone else (0,0,255)
                cv2.rectangle(frame, (l,t), (l+w,t+h), color, 2)
                cv2.circle(frame, (cx, cy), 4, (255,0,255), -1)

            # ================= CLEANUP =================
            for tid in list(people.keys()):
                if current_time - people[tid]["last_seen"] > MAX_DISAPPEAR_TIME:

                    person = people[tid]

                    if person["entry_done"] and not person["exit_done"]:
                        OUT_COUNT += 1
                        exit_time = now()

                        logger.info(f"🚶 EXIT (lost) | ID={tid} | OUT={OUT_COUNT}")

                    lost_people[tid] = {
                        **person,
                        "lost_time": current_time,
                        "cx": person["cx"],
                        "cy": person["cy"]
                    }

                    del people[tid]

            # ================= DRAW ZONE =================
            cv2.rectangle(
                frame,
                (ENTRY_ZONE_START_X, ENTRY_ZONE_START_Y),
                (ENTRY_ZONE_END_X, ENTRY_ZONE_END_Y),
                (255,255,0),
                2
            )

            # STAFF ZONE LINE
            cv2.line(frame, (0, STAFF_ZONE_Y_MAX), (FRAME_WIDTH, STAFF_ZONE_Y_MAX),
                     (255, 0, 0), 2)

            cv2.putText(frame, "STAFF ZONE", (10, STAFF_ZONE_Y_MAX - 10),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255,0,0), 2)

            # ================= COUNTERS =================
            inside = IN_COUNT - OUT_COUNT

            cv2.putText(frame, f"IN: {IN_COUNT}", (20,40),
                        cv2.FONT_HERSHEY_SIMPLEX, 1, (0,255,0), 2)

            cv2.putText(frame, f"OUT: {OUT_COUNT}", (20,80),
                        cv2.FONT_HERSHEY_SIMPLEX, 1, (0,0,255), 2)

            cv2.putText(frame, f"INSIDE: {inside}", (20,120),
                        cv2.FONT_HERSHEY_SIMPLEX, 1, (255,255,0), 2)

            # ================= DISPLAY =================
            cv2.imshow("Retail Analytics AI", frame)

            if cv2.waitKey(1) & 0xFF == 27:
                break

        break

    except Exception as e:
        logger.error(f"Stream error: {e}")
        time.sleep(2)

cv2.destroyAllWindows()