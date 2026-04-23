const express = require("express");
const mongoose = require("mongoose");
const http = require("http");
const { Server } = require("socket.io");
const cors = require("cors");
require("dotenv").config();
const Session = require("./models/Session");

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

app.post("/session", async (req, res) => {
  const { personId, entryTime, exitTime, cameraId,image } = req.body;

  const duration = (new Date(exitTime) - new Date(entryTime)) / 1000;

  const session = await Session.create({
    personId,
    entryTime,
    exitTime,
    duration,
    cameraId,
    image
  });
  console.log("Session saving as :"+ session)
  io.emit("new-session", session);
  res.sendStatus(200);
});

app.get("/sessions", async (req, res) => {
  const start = new Date();
  start.setHours(0, 0, 0, 0);

  const end = new Date();
  end.setHours(23, 59, 59, 999);

  const sessions = await Session.find({
    entryTime: {
      $gte: start,
      $lte: end
    }
  }).sort({ entryTime: -1 });

  res.json(sessions);
});

server.listen(5010, () => console.log("Backend running on 5010"));
