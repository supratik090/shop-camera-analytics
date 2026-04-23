const mongoose = require("mongoose");

const SessionSchema = new mongoose.Schema({
  personId: Number,
  entryTime: Date,
  exitTime: Date,
  duration: Number,
  cameraId: String,
  image: String
});

module.exports = mongoose.model("Session", SessionSchema);
