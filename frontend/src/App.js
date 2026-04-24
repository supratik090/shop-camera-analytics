import React, { useEffect, useRef, useState } from "react";
import io from "socket.io-client";
import axios from "axios";

const socket = io("http://localhost:5010");
const FEED_WIDTH = 500;
const FEED_HEIGHT = 281;
const SOURCE_FRAME_WIDTH = 960;
const SOURCE_FRAME_HEIGHT = 540;
const CAMERA_ID = "CAM_1";
const ENTRY_ZONE = {
  startX: 88,
  endX: 923,
  startY: 363,
  endY: 534
};

function formatDateInputValue(date) {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function isSameCalendarDate(isoValue, selectedDate) {
  return formatDateInputValue(new Date(isoValue)) === selectedDate;
}

function drawOverlay(
  canvas,
  heatmap,
  movementPaths,
  showHeatmap,
  showMovementPaths,
  showCheckpoints,
  journeyState
) {
  if (!canvas) {
    return;
  }

  const context = canvas.getContext("2d");
  context.clearRect(0, 0, canvas.width, canvas.height);

  if (showHeatmap && heatmap && heatmap.points && heatmap.points.length > 0) {
    const maxValue = heatmap.maxValue || 1;

    heatmap.points.forEach((point) => {
      const x = (point.x / heatmap.frameWidth) * canvas.width;
      const y = (point.y / heatmap.frameHeight) * canvas.height;
      const intensity = point.value / maxValue;
      const radius = 18 + intensity * 34;

      const gradient = context.createRadialGradient(x, y, 0, x, y, radius);
      gradient.addColorStop(0, `rgba(255, 0, 0, ${0.14 + intensity * 0.40})`);
      gradient.addColorStop(0.45, `rgba(255, 165, 0, ${0.10 + intensity * 0.25})`);
      gradient.addColorStop(1, "rgba(255, 255, 0, 0)");

      context.fillStyle = gradient;
      context.beginPath();
      context.arc(x, y, radius, 0, Math.PI * 2);
      context.fill();
    });
  }

  if ((showMovementPaths || showCheckpoints) && movementPaths && movementPaths.paths) {
    movementPaths.paths.forEach((path, index) => {
      if (!path.points || path.points.length === 0) {
        return;
      }

      const hue = (index * 67) % 360;
      if (showMovementPaths && path.points.length >= 2) {
        context.strokeStyle = `hsla(${hue}, 85%, 60%, 0.95)`;
        context.lineWidth = 2;
        context.beginPath();

        path.points.forEach((point, pointIndex) => {
          const x = (point.x / SOURCE_FRAME_WIDTH) * canvas.width;
          const y = (point.y / SOURCE_FRAME_HEIGHT) * canvas.height;

          if (pointIndex === 0) {
            context.moveTo(x, y);
          } else {
            context.lineTo(x, y);
          }
        });

        context.stroke();
      }

      if (showCheckpoints) {
        context.fillStyle = `hsla(${hue}, 90%, 65%, 0.95)`;
        path.points.forEach((point) => {
          const x = (point.x / SOURCE_FRAME_WIDTH) * canvas.width;
          const y = (point.y / SOURCE_FRAME_HEIGHT) * canvas.height;
          context.beginPath();
          context.arc(x, y, 3, 0, Math.PI * 2);
          context.fill();
        });
      }

      const firstPoint = path.points[0];
      const startX = (firstPoint.x / SOURCE_FRAME_WIDTH) * canvas.width;
      const startY = (firstPoint.y / SOURCE_FRAME_HEIGHT) * canvas.height;

      context.fillStyle = `hsla(${hue}, 85%, 60%, 0.95)`;
      context.beginPath();
      context.arc(startX, startY, 4, 0, Math.PI * 2);
      context.fill();
    });
  }

  if (journeyState && journeyState.points && journeyState.points.length > 0) {
    const visiblePoints = journeyState.points.slice(0, journeyState.visibleCount);

    if (visiblePoints.length > 0) {
      context.strokeStyle = "rgba(0, 255, 255, 0.95)";
      context.lineWidth = 3;
      context.beginPath();

      visiblePoints.forEach((point, index) => {
        const x = (point.x / SOURCE_FRAME_WIDTH) * canvas.width;
        const y = (point.y / SOURCE_FRAME_HEIGHT) * canvas.height;

        if (index === 0) {
          context.moveTo(x, y);
        } else {
          context.lineTo(x, y);
        }
      });

      context.stroke();

      const headPoint = visiblePoints[visiblePoints.length - 1];
      const headX = (headPoint.x / SOURCE_FRAME_WIDTH) * canvas.width;
      const headY = (headPoint.y / SOURCE_FRAME_HEIGHT) * canvas.height;

      context.fillStyle = "rgba(0, 255, 255, 1)";
      context.beginPath();
      context.arc(headX, headY, 6, 0, Math.PI * 2);
      context.fill();

      context.fillStyle = "rgba(0, 0, 0, 0.75)";
      context.fillRect(12, canvas.height - 42, 220, 28);
      context.fillStyle = "#ffffff";
      context.font = "14px sans-serif";
      context.fillText(
        `Journey ID ${journeyState.personId} (${visiblePoints.length}/${journeyState.points.length})`,
        20,
        canvas.height - 22
      );
    }
  }
}

function HourlyVisitorsChart({ data }) {
  const hours = data?.hours || [];
  const maxVisitors = Math.max(1, ...hours.map((item) => item.visitors));

  return (
    <div style={{ marginTop: 24 }}>
      <h2 style={{ marginBottom: 8 }}>Visitors Per Hour</h2>
      <div style={{ marginBottom: 8 }}>
        Total visitors: <strong>{data?.totalVisitors ?? 0}</strong>
      </div>
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(24, minmax(20px, 1fr))",
          gap: 6,
          alignItems: "end",
          height: 180,
          padding: "12px 12px 8px",
          border: "1px solid #d0d7de",
          background: "#fafbfc"
        }}
      >
        {hours.map((item) => (
          <div
            key={item.hour}
            title={`${item.label} - ${item.visitors} visitors`}
            style={{
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              justifyContent: "end",
              height: "100%"
            }}
          >
            <div style={{ fontSize: 11, marginBottom: 4 }}>{item.visitors}</div>
            <div
              style={{
                width: "100%",
                minHeight: item.visitors > 0 ? 6 : 2,
                height: `${(item.visitors / maxVisitors) * 120}px`,
                background: item.visitors > 0 ? "#1f7a8c" : "#d9e2ec",
                borderRadius: 4
              }}
            />
            <div style={{ fontSize: 10, marginTop: 6 }}>{String(item.hour).padStart(2, "0")}</div>
          </div>
        ))}
      </div>
    </div>
  );
}

function HourlyDurationChart({ data }) {
  const hours = data?.hours || [];
  const maxDuration = Math.max(
    1,
    ...hours.flatMap((item) => item.sessions.map((session) => session.durationSec))
  );

  return (
    <div style={{ marginTop: 24 }}>
      <h2 style={{ marginBottom: 8 }}>Per-Person Duration Per Hour</h2>
      <div style={{ marginBottom: 8 }}>
        Total duration: <strong>{data?.totalDurationSec ?? 0}s</strong>
      </div>
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(24, minmax(20px, 1fr))",
          gap: 6,
          alignItems: "end",
          height: 180,
          padding: "12px 12px 8px",
          border: "1px solid #d0d7de",
          background: "#fcfaf6"
        }}
      >
        {hours.map((item) => (
          <div
            key={item.hour}
            title={`${item.label} - ${item.sessions.length} sessions`}
            style={{
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              justifyContent: "end",
              height: "100%"
            }}
          >
            <div style={{ fontSize: 11, marginBottom: 4 }}>{item.sessions.length}</div>
            <div
              style={{
                width: "100%",
                minHeight: 2,
                height: 120,
                display: "flex",
                alignItems: "end",
                justifyContent: "center",
                gap: 2
              }}
            >
              {item.sessions.length === 0 ? (
                <div
                  style={{
                    width: "100%",
                    height: 2,
                    background: "#eadfce",
                    borderRadius: 4
                  }}
                />
              ) : (
                item.sessions.map((session, index) => (
                  <div
                    key={`${item.hour}-${session.personId}-${index}`}
                    title={`ID ${session.personId} - ${session.durationSec}s`}
                    style={{
                      width: Math.max(4, Math.floor(18 / item.sessions.length)),
                      minHeight: 6,
                      height: `${(session.durationSec / maxDuration) * 120}px`,
                      background: "#c97b2a",
                      borderRadius: 3
                    }}
                  />
                ))
              )}
            </div>
            <div style={{ fontSize: 10, marginTop: 6 }}>{String(item.hour).padStart(2, "0")}</div>
          </div>
        ))}
      </div>
    </div>
  );
}

function App() {
  const [sessions, setSessions] = useState([]);
  const [heatmap, setHeatmap] = useState(null);
  const [movementPaths, setMovementPaths] = useState({ paths: [] });
  const [hourlyVisitors, setHourlyVisitors] = useState({ hours: [], totalVisitors: 0 });
  const [hourlyDuration, setHourlyDuration] = useState({ hours: [], totalDurationSec: 0 });
  const [selectedDate, setSelectedDate] = useState(() => formatDateInputValue(new Date()));
  const [showHeatmap, setShowHeatmap] = useState(true);
  const [showMovementPaths, setShowMovementPaths] = useState(true);
  const [showCheckpoints, setShowCheckpoints] = useState(false);
  const [showSessions, setShowSessions] = useState(false);
  const [journeyState, setJourneyState] = useState(null);
  const canvasRef = useRef(null);
  const journeyAnimationRef = useRef(null);

  useEffect(() => {
    const isToday = selectedDate === formatDateInputValue(new Date());

    axios.get("http://localhost:5010/sessions", {
      params: {
        date: selectedDate
      }
    }).then(res => setSessions(res.data));

    axios.get("http://localhost:5010/analytics/hourly-visitors", {
      params: {
        date: selectedDate,
        cameraId: CAMERA_ID
      }
    }).then((res) => setHourlyVisitors(res.data));

    axios.get("http://localhost:5010/analytics/hourly-duration", {
      params: {
        date: selectedDate,
        cameraId: CAMERA_ID
      }
    }).then((res) => setHourlyDuration(res.data));

    const handleNewSession = (session) => {
      if (!isToday) {
        return;
      }
      if (!isSameCalendarDate(session.entryTime, selectedDate)) {
        return;
      }
      setSessions(prev => [session, ...prev]);
    };

    socket.on("new-session", handleNewSession);

    return () => {
      socket.off("new-session", handleNewSession);
    };
  }, [selectedDate]);

  useEffect(() => {
    const fetchHeatmap = () => {
      axios.get("http://localhost:5010/heatmap", {
        params: {
          cameraId: CAMERA_ID,
          frameWidth: SOURCE_FRAME_WIDTH,
          frameHeight: SOURCE_FRAME_HEIGHT,
          date: selectedDate
        }
      }).then((res) => setHeatmap(res.data));

      axios.get("http://localhost:5010/movement-paths", {
        params: {
          cameraId: CAMERA_ID,
          date: selectedDate,
          zoneStartX: ENTRY_ZONE.startX,
          zoneEndX: ENTRY_ZONE.endX,
          zoneStartY: ENTRY_ZONE.startY,
          zoneEndY: ENTRY_ZONE.endY
        }
      }).then((res) => setMovementPaths(res.data));

      axios.get("http://localhost:5010/analytics/hourly-visitors", {
        params: {
          date: selectedDate,
          cameraId: CAMERA_ID
        }
      }).then((res) => setHourlyVisitors(res.data));

      axios.get("http://localhost:5010/analytics/hourly-duration", {
        params: {
          date: selectedDate,
          cameraId: CAMERA_ID
        }
      }).then((res) => setHourlyDuration(res.data));
    };

    fetchHeatmap();
    const isToday = selectedDate === formatDateInputValue(new Date());
    if (!isToday) {
      return undefined;
    }

    const intervalId = window.setInterval(fetchHeatmap, 10000);

    return () => {
      window.clearInterval(intervalId);
    };
  }, [selectedDate]);

  useEffect(() => {
    drawOverlay(
      canvasRef.current,
      heatmap,
      movementPaths,
      showHeatmap,
      showMovementPaths,
      showCheckpoints,
      journeyState
    );
  }, [heatmap, movementPaths, showHeatmap, showMovementPaths, showCheckpoints, journeyState]);

  useEffect(() => {
    return () => {
      if (journeyAnimationRef.current) {
        window.clearInterval(journeyAnimationRef.current);
      }
    };
  }, []);

  const playJourney = async (session) => {
    try {
      const response = await axios.get(`http://localhost:5010/sessions/${session._id}/path`);
      const points = response.data.points || [];

      if (journeyAnimationRef.current) {
        window.clearInterval(journeyAnimationRef.current);
      }

      if (points.length === 0) {
        setJourneyState({
          personId: session.personId,
          points: [],
          visibleCount: 0
        });
        return;
      }

      setJourneyState({
        personId: session.personId,
        points,
        visibleCount: 1
      });

      let visibleCount = 1;
      journeyAnimationRef.current = window.setInterval(() => {
        visibleCount += 1;
        if (visibleCount > points.length) {
          window.clearInterval(journeyAnimationRef.current);
          journeyAnimationRef.current = null;
          return;
        }

        setJourneyState({
          personId: session.personId,
          points,
          visibleCount
        });
      }, 180);
    } catch (error) {
      console.error("Failed to load journey", error);
    }
  };

  const clearJourney = () => {
    if (journeyAnimationRef.current) {
      window.clearInterval(journeyAnimationRef.current);
      journeyAnimationRef.current = null;
    }
    setJourneyState(null);
  };

  return (
    <div style={{ padding: 20 }}>
      <h1>Shop Analytics</h1>

      <div style={{ marginBottom: 16, display: "flex", gap: 12, alignItems: "center" }}>
        <label>
          Date:
          <input
            type="date"
            value={selectedDate}
            onChange={(event) => setSelectedDate(event.target.value)}
            style={{ marginLeft: 8 }}
          />
        </label>
        <label>
          <input
            type="checkbox"
            checked={showHeatmap}
            onChange={(event) => setShowHeatmap(event.target.checked)}
            style={{ marginRight: 6 }}
          />
          Show heatmap overlay
        </label>
        <label>
          <input
            type="checkbox"
            checked={showMovementPaths}
            onChange={(event) => setShowMovementPaths(event.target.checked)}
            style={{ marginRight: 6 }}
          />
          Show entry-zone movement
        </label>
        <label>
          <input
            type="checkbox"
            checked={showCheckpoints}
            onChange={(event) => setShowCheckpoints(event.target.checked)}
            style={{ marginRight: 6 }}
          />
          Show checkpoints
        </label>
      </div>

      <div
        style={{
          position: "relative",
          width: FEED_WIDTH,
          height: FEED_HEIGHT,
          marginTop: 20
        }}
      >
        <img
          src="http://localhost:7060/video"
          width={FEED_WIDTH}
          height={FEED_HEIGHT}
          alt="AI Stream"
          style={{ display: "block" }}
        />

        <canvas
          ref={canvasRef}
          width={FEED_WIDTH}
          height={FEED_HEIGHT}
          style={{
            position: "absolute",
            inset: 0,
            pointerEvents: "none"
          }}
        />
      </div>

      <div style={{ marginTop: 20 }}>
        <button
          type="button"
          onClick={() => setShowSessions((prev) => !prev)}
          style={{
            padding: "8px 12px",
            border: "1px solid #d0d7de",
            background: "#f6f8fa",
            cursor: "pointer"
          }}
        >
          {showSessions ? "Hide Sessions" : "Show Sessions"}
        </button>
        {journeyState && (
          <button
            type="button"
            onClick={clearJourney}
            style={{
              marginLeft: 12,
              padding: "8px 12px",
              border: "1px solid #d0d7de",
              background: "#fff5f5",
              cursor: "pointer"
            }}
          >
            Clear Journey
          </button>
        )}

        {showSessions && (
          <table border="1" cellPadding="10" style={{ marginTop: 12 }}>
            <thead>
              <tr>
                <th>ID</th>
                <th>Entry</th>
                <th>Exit</th>
                <th>Duration</th>
                <th>Path Points</th>
                <th>Journey</th>
              </tr>
            </thead>
            <tbody>
              {sessions.map((s, i) => (
                <tr key={i}>
                  <td>{s.personId}</td>
                  <td>{new Date(s.entryTime).toLocaleTimeString()}</td>
                  <td>{new Date(s.exitTime).toLocaleTimeString()}</td>
                  <td>{s.duration}s</td>
                  <td>{s.pathPointCount ?? 0}</td>
                  <td>
                    <button
                      type="button"
                      onClick={() => playJourney(s)}
                      disabled={!s.pathPointCount}
                      style={{
                        padding: "4px 8px",
                        cursor: s.pathPointCount ? "pointer" : "not-allowed"
                      }}
                    >
                      Show Journey
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <HourlyVisitorsChart data={hourlyVisitors} />
      <HourlyDurationChart data={hourlyDuration} />
    </div>
  );
}

export default App;
