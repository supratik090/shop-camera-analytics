const mongoose = require("mongoose");

const SessionSchema = new mongoose.Schema({
  personId: Number,
  entryTime: Date,
  exitTime: Date,
  duration: Number,
  cameraId: String,
  image: String,
  pathPointCount: {
    type: Number,
    default: 0
  }
});

module.exports = mongoose.model("Session", SessionSchema);
