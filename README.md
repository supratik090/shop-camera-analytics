# AI Shop Analytics

## Purpose

AI Shop Analytics is a three-service retail monitoring project:

- `ai-service` connects to an MJPEG camera stream, detects and tracks people, applies entry/exit rules, and publishes session events.
- `backend` stores session data in MongoDB and broadcasts new sessions over Socket.IO.
- `frontend` shows the live session list and the AI video feed in the browser.

The full flow is:

1. The AI service watches the camera stream.
2. When a shopper stays in the entry zone long enough and later exits, the AI service sends a session to the backend.
3. The backend saves that session and pushes it to connected clients.
4. The frontend renders the latest sessions and the live `/video` stream.

## Project Structure

```text
ai-shop-analytics/
├── ai-service/
├── backend/
├── frontend/
└── README.md
```

## Prerequisites

- Python 3 installed
- Node.js and npm installed
- MongoDB running and reachable from the backend

## How To Start

Open three terminals from the project root and start each service separately.

### 1. Start the backend

The backend expects a `MONGO_URI` value in `backend/.env`.

```bash
cd backend
npm install
node server.js
```

The backend starts on `http://localhost:5010`.

### 2. Start the AI service

```bash
cd ai-service
pip3 install -r requirements.txt
python3 mainSsd.py
```

The AI stream server starts on `http://localhost:7060/video`.

### Optional: draw zones visually

If you want to configure the staff zone and entry zone by drawing boxes on top of the video instead of typing coordinates manually:

```bash
cd ai-service
python3 configure_zones.py
```

The script opens one frame from the configured `STREAM_URL`, lets the user draw the `staff` and `entry` rectangles with the mouse, and writes the resulting values back into [ai-service/mainSsd.properties](/Users/supratikde/Desktop/DEV/ai-shop-analytics/ai-service/mainSsd.properties).

### 3. Start the frontend

```bash
cd frontend
npm install
npm start
```

The frontend starts with the React development server, usually on `http://localhost:3000`.

## Service Wiring

- `frontend` reads session data from `http://localhost:5010/sessions`
- `frontend` listens for live updates from `http://localhost:5010`
- `frontend` renders the AI stream from `http://localhost:7060/video`
- `ai-service` posts completed sessions to `http://localhost:5010/session`

## AI Service Properties Walkthrough

The AI service reads its configuration from [ai-service/mainSsd.properties](/Users/supratikde/Desktop/DEV/ai-shop-analytics/ai-service/mainSsd.properties).

### Flask stream server

- `FLASK_HOST`
  Host/interface used by the embedded Flask server that exposes the MJPEG output.
- `FLASK_PORT`
  Port used by the Flask `/video` endpoint.

### Performance and storage

- `SKIP_FRAMES`
  Processes every Nth frame. Higher values reduce CPU usage but may lower tracking accuracy.
- `CAPTURE_DIR`
  Folder where shopper snapshots are stored when capture is enabled.
- `IS_CAPTURE_ENABLED`
  Controls snapshot saving. Use `true` to save images on exit events, or `false` to skip image capture entirely.

### Stream

- `STREAM_URL`
  Source camera URL consumed by the AI service. Use your existing HTTP MJPEG URL or provide an `rtsp://` or `rtsps://` feed and the service will switch to OpenCV RTSP capture automatically.
- `FRAME_WIDTH`
  Width used when resizing the incoming frame before detection and drawing.
- `FRAME_HEIGHT`
  Height used when resizing the incoming frame before detection and drawing.

### Staff zone

- `IS_STAFF_DETECTION_ENABLED`
  Turns staff filtering on or off. Use `true` to exclude people who stay in the configured staff zone, or `false` to disable staff detection entirely.
- `STAFF_ZONE_START_X`
  Left X boundary of the staff zone rectangle.
- `STAFF_ZONE_END_X`
  Right X boundary of the staff zone rectangle.
- `STAFF_ZONE_START_Y`
  Top Y boundary of the staff zone rectangle.
- `STAFF_ZONE_END_Y`
  Bottom Y boundary of the staff zone rectangle.
- `STAFF_MIN_FRAMES`
  Number of consecutive frames a tracked person must remain in the staff zone before being marked as staff and ignored by shopper logic.

These four staff-zone coordinates define a full rectangle, so the staff zone can overlap the entry zone when needed. When staff detection is enabled, the staff-zone rule is evaluated independently and takes precedence once a person is classified as staff.

### Entry zone

- `ENTRY_ZONE_START_X`
  Left X boundary of the entry zone.
- `ENTRY_ZONE_END_X`
  Right X boundary of the entry zone.
- `ENTRY_ZONE_START_Y`
  Top Y boundary of the entry zone.
- `ENTRY_ZONE_END_Y`
  Bottom Y boundary of the entry zone.

These four values define the rectangle used to determine when a shopper is considered inside the monitored entry area.

### Timing

- `ENTRY_TIME_SEC`
  Minimum time a person must remain in the entry zone before the service marks an entry.
- `EXIT_TIME_SEC`
  Time a person must remain outside the entry zone after leaving it before the service confirms an exit.
- `MAX_DISAPPEAR_TIME`
  Maximum time a tracked person can go unseen before the cleanup logic treats them as lost.
- `REASSOCIATE_DISTANCE`
  Maximum centroid distance allowed when reconnecting a newly seen track to a recently lost person.
- `LOST_BUFFER_TIME`
  How long a lost person remains eligible for re-identification.

### API

- `SESSION_API_URL`
  Backend endpoint that receives completed shopper sessions.
- `CAMERA_ID`
  Camera identifier included with each saved session.

### MobileNet SSD

- `PROTOTXT`
  Path to the MobileNet SSD deploy prototxt file, relative to `ai-service/`.
- `MODEL_WEIGHTS`
  Path to the MobileNet SSD Caffe weights file, relative to `ai-service/`.
- `PERSON_CLASS_ID`
  MobileNet SSD class id used for person detection.
- `CONF_THRESHOLD`
  Minimum detection confidence required before a person candidate is kept.

### Tracker

- `TRACKER_MAX_AGE`
  Maximum age allowed for a DeepSORT track before it is dropped.
- `TRACKER_N_INIT`
  Number of detections required before a new track becomes confirmed.
- `TRACKER_MAX_COSINE_DISTANCE`
  Appearance-distance threshold used by DeepSORT during association.

## Backend Configuration

The backend uses `backend/.env` and expects:

- `MONGO_URI`
  MongoDB connection string used by the Express service.

## Notes

- If the frontend loads but shows no sessions, first confirm MongoDB is reachable and the backend is running on port `5010`.
- If the video does not appear, confirm the AI service is running and `FLASK_PORT` matches the frontend image URL.
- If no sessions are being created, check `STREAM_URL`, entry-zone coordinates, and timing properties in `ai-service/mainSsd.properties`. For RTSP feeds, also verify the stream is reachable from the machine running `ai-service`.
