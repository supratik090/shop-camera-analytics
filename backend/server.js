const express = require("express");
const mongoose = require("mongoose");
const http = require("http");
const { Server } = require("socket.io");
const cors = require("cors");
require("dotenv").config();
const Session = require("./models/Session");
const SessionPath = require("./models/SessionPath");
const Counter = require("./models/Counter");

const app = express();
app.use(cors());
app.use(express.json());

mongoose.connect(process.env.MONGO_URI, {
  useNewUrlParser: true,
  useUnifiedTopology: true,
})
.then(() => console.log("MongoDB connected"))
.catch(err => console.error(err));


const server = http.createServer(app);
const io = new Server(server, { cors: { origin: "*" } });
const DEFAULT_FRAME_WIDTH = 960;
const DEFAULT_FRAME_HEIGHT = 540;

function getDateRange(dateParam) {
  const baseDate = dateParam ? new Date(`${dateParam}T00:00:00`) : new Date();
  const start = new Date(baseDate);
  start.setHours(0, 0, 0, 0);

  const end = new Date(baseDate);
  end.setHours(23, 59, 59, 999);

  return { start, end };
}

async function getNextSequence(name) {
  const counter = await Counter.findByIdAndUpdate(
    name,
    { $inc: { seq: 1 } },
    { new: true, upsert: true }
  );

  return counter.seq;
}

app.get("/person-id", async (_req, res) => {
  try {
    const personId = await getNextSequence("personId");
    res.json({ personId });
  } catch (error) {
    console.error("Failed to allocate person id", error);
    res.status(500).json({ error: "Failed to allocate person id" });
  }
});

app.post("/session", async (req, res) => {
  const { personId, entryTime, exitTime, cameraId, image, path = [] } = req.body;

  const duration = (new Date(exitTime) - new Date(entryTime)) / 1000;

  try {
    const session = await Session.create({
      personId,
      entryTime,
      exitTime,
      duration,
      cameraId,
      image,
      pathPointCount: path.length
    });

    if (path.length > 0) {
      await SessionPath.insertMany(
        path.map((point) => ({
          sessionId: session._id,
          personId,
          cameraId,
          ts: point.ts,
          x: point.x,
          y: point.y
        }))
      );
    }

    console.log("Session saving as :" + session);
    io.emit("new-session", session);
    res.sendStatus(200);
  } catch (error) {
    console.error("Failed to save session", error);
    res.status(500).json({ error: "Failed to save session" });
  }
});

app.get("/sessions", async (req, res) => {
  const { start, end } = getDateRange(req.query.date);

  try {
    const sessions = await Session.find({
      entryTime: {
        $gte: start,
        $lte: end
      }
    }).sort({ entryTime: -1 });

    res.json(sessions);
  } catch (error) {
    console.error("Failed to fetch sessions", error);
    res.status(500).json({ error: "Failed to fetch sessions" });
  }
});

app.get("/sessions/:sessionId/path", async (req, res) => {
  const { sessionId } = req.params;

  try {
    const points = await SessionPath.find({ sessionId })
      .sort({ ts: 1 })
      .lean();

    res.json({
      sessionId,
      points: points.map((point) => ({
        x: point.x,
        y: point.y,
        ts: point.ts,
        personId: point.personId
      }))
    });
  } catch (error) {
    console.error("Failed to fetch session path", error);
    res.status(500).json({ error: "Failed to fetch session path" });
  }
});

app.get("/analytics/hourly-visitors", async (req, res) => {
  const { start, end } = getDateRange(req.query.date);
  const cameraId = req.query.cameraId;
  const match = {
    entryTime: {
      $gte: start,
      $lte: end
    }
  };

  if (cameraId) {
    match.cameraId = cameraId;
  }

  try {
    const results = await Session.aggregate([
      { $match: match },
      {
        $group: {
          _id: {
            $hour: "$entryTime"
          },
          visitors: { $sum: 1 }
        }
      },
      { $sort: { _id: 1 } }
    ]);

    const hours = Array.from({ length: 24 }, (_, hour) => {
      const found = results.find((item) => item._id === hour);
      return {
        hour,
        label: `${String(hour).padStart(2, "0")}:00`,
        visitors: found ? found.visitors : 0
      };
    });

    res.json({
      cameraId: cameraId || null,
      date: req.query.date || null,
      totalVisitors: hours.reduce((sum, item) => sum + item.visitors, 0),
      hours
    });
  } catch (error) {
    console.error("Failed to fetch hourly visitors", error);
    res.status(500).json({ error: "Failed to fetch hourly visitors" });
  }
});

app.get("/analytics/hourly-duration", async (req, res) => {
  const { start, end } = getDateRange(req.query.date);
  const cameraId = req.query.cameraId;
  const match = {
    entryTime: {
      $gte: start,
      $lte: end
    }
  };

  if (cameraId) {
    match.cameraId = cameraId;
  }

  try {
    const sessions = await Session.find(match)
      .sort({ entryTime: 1 })
      .lean();

    const hours = Array.from({ length: 24 }, (_, hour) => ({
      hour,
      label: `${String(hour).padStart(2, "0")}:00`,
      sessions: []
    }));

    sessions.forEach((session) => {
      const hour = new Date(session.entryTime).getHours();
      hours[hour].sessions.push({
        personId: session.personId,
        durationSec: Number(session.duration.toFixed(1)),
        entryTime: session.entryTime,
        exitTime: session.exitTime
      });
    });

    res.json({
      cameraId: cameraId || null,
      date: req.query.date || null,
      totalDurationSec: Number(
        sessions.reduce((sum, item) => sum + item.duration, 0).toFixed(1)
      ),
      hours
    });
  } catch (error) {
    console.error("Failed to fetch hourly duration", error);
    res.status(500).json({ error: "Failed to fetch hourly duration" });
  }
});

app.get("/heatmap", async (req, res) => {
  const cameraId = req.query.cameraId;
  const frameWidth = Number(req.query.frameWidth) || DEFAULT_FRAME_WIDTH;
  const frameHeight = Number(req.query.frameHeight) || DEFAULT_FRAME_HEIGHT;
  const cellSize = Math.max(8, Number(req.query.cellSize) || 32);
  const { start, end } = getDateRange(req.query.date);
  const match = {
    ts: {
      $gte: start,
      $lte: end
    }
  };

  if (cameraId) {
    match.cameraId = cameraId;
  }

  try {
    const points = await SessionPath.aggregate([
      { $match: match },
      {
        $project: {
          bucketX: {
            $floor: {
              $divide: ["$x", cellSize]
            }
          },
          bucketY: {
            $floor: {
              $divide: ["$y", cellSize]
            }
          }
        }
      },
      {
        $group: {
          _id: {
            bucketX: "$bucketX",
            bucketY: "$bucketY"
          },
          value: { $sum: 1 }
        }
      },
      {
        $project: {
          _id: 0,
          x: {
            $add: [
              { $multiply: ["$_id.bucketX", cellSize] },
              Math.floor(cellSize / 2)
            ]
          },
          y: {
            $add: [
              { $multiply: ["$_id.bucketY", cellSize] },
              Math.floor(cellSize / 2)
            ]
          },
          value: 1
        }
      },
      { $sort: { value: -1 } }
    ]);

    const maxValue = points.reduce((max, point) => Math.max(max, point.value), 0);

    res.json({
      cameraId: cameraId || null,
      frameWidth,
      frameHeight,
      cellSize,
      date: req.query.date || null,
      maxValue,
      points
    });
  } catch (error) {
    console.error("Failed to build heatmap", error);
    res.status(500).json({ error: "Failed to build heatmap" });
  }
});

app.get("/movement-paths", async (req, res) => {
  const cameraId = req.query.cameraId;
  const { start, end } = getDateRange(req.query.date);
  const zoneStartX = Number(req.query.zoneStartX);
  const zoneEndX = Number(req.query.zoneEndX);
  const zoneStartY = Number(req.query.zoneStartY);
  const zoneEndY = Number(req.query.zoneEndY);

  const match = {
    ts: {
      $gte: start,
      $lte: end
    }
  };

  if (cameraId) {
    match.cameraId = cameraId;
  }

  if ([zoneStartX, zoneEndX, zoneStartY, zoneEndY].every(Number.isFinite)) {
    match.x = { $gte: zoneStartX, $lte: zoneEndX };
    match.y = { $gte: zoneStartY, $lte: zoneEndY };
  }

  try {
    const points = await SessionPath.find(match)
      .sort({ personId: 1, ts: 1 })
      .lean();

    const groupedPaths = [];
    let currentGroup = null;

    points.forEach((point) => {
      if (!currentGroup || currentGroup.personId !== point.personId) {
        currentGroup = {
          personId: point.personId,
          points: []
        };
        groupedPaths.push(currentGroup);
      }

      currentGroup.points.push({
        x: point.x,
        y: point.y,
        ts: point.ts
      });
    });

    res.json({
      cameraId: cameraId || null,
      date: req.query.date || null,
      paths: groupedPaths
    });
  } catch (error) {
    console.error("Failed to fetch movement paths", error);
    res.status(500).json({ error: "Failed to fetch movement paths" });
  }
});

server.listen(5010, () => console.log("Backend running on 5010"));
