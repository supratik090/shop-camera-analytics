import React, { useEffect, useState } from "react";
import io from "socket.io-client";
import axios from "axios";

const socket = io("http://localhost:5010");

function App() {
  const [sessions, setSessions] = useState([]);

  useEffect(() => {
    axios.get("http://localhost:5010/sessions")
      .then(res => setSessions(res.data));

    socket.on("new-session", (session) => {
      setSessions(prev => [session, ...prev]);
    });
  }, []);

  return (
    <div style={{ padding: 20 }}>
      <h1>Shop Analytics</h1>

      <table border="1" cellPadding="10">
        <thead>
          <tr>
            <th>ID</th>
            <th>Entry</th>
            <th>Exit</th>
            <th>Duration</th>
          </tr>
        </thead>
        <tbody>
          {sessions.map((s, i) => (
            <tr key={i}>
              <td>{s.personId}</td>
              <td>{new Date(s.entryTime).toLocaleTimeString()}</td>
              <td>{new Date(s.exitTime).toLocaleTimeString()}</td>
              <td>{s.duration}s</td>
            </tr>
          ))}
        </tbody>
      </table>
<img
  src="http://localhost:7060/video"
  width="500"
  alt="AI Stream"
/>
    </div>
  );
}

export default App;
