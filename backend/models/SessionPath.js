const mongoose = require("mongoose");

const SessionPathSchema = new mongoose.Schema({
  sessionId: {
    type: mongoose.Schema.Types.ObjectId,
    ref: "Session",
    required: true,
    index: true
  },
  personId: {
    type: Number,
    required: true,
    index: true
  },
  cameraId: {
    type: String,
    required: true,
    index: true
  },
  ts: {
    type: Date,
    required: true,
    index: true
  },
  x: {
    type: Number,
    required: true
  },
  y: {
    type: Number,
    required: true
  }
});

module.exports = mongoose.model("SessionPath", SessionPathSchema);
