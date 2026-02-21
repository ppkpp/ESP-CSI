const express = require("express");
const { WebSocketServer } = require("ws");
const path = require("path");

const HTTP_PORT = 3000;
const WS_PORT = 3001;

const app = express();

let latestData = {
  rssi: 0,
  csi: [],
  amplitude: [],
  phase: [],
  humanDetected: false,
  variance: "0.00",
  // NEW FIELDS
  mlStatus: "INITIALIZING...",
  mlConfidence: 0
};

let lastCsi = null;

app.use(express.static(path.join(__dirname, "public")));
app.get("/data", (req, res) => res.json(latestData));

app.listen(HTTP_PORT, "0.0.0.0", () => {
  console.log(`🚀 Dashboard: http://localhost:${HTTP_PORT}`);
  console.log(`📡 WebSocket listening on port ${WS_PORT}`);
});

const wss = new WebSocketServer({ port: WS_PORT, host: "0.0.0.0" });

wss.on("connection", (ws) => {
  console.log(`[${new Date().toLocaleTimeString()}] Device Connected`);

  ws.on("message", (data) => {
    try {
      const parsed = JSON.parse(data.toString());

      // 1. HANDLE PYTHON ML RESULTS
      if (parsed.type === "ML_RESULT") {
        latestData.mlStatus = parsed.status;
        latestData.mlConfidence = (parsed.confidence * 100).toFixed(1);
        return;
      }

      // 2. HANDLE RAW ESP32 DATA
      const currentCsi = parsed.csi;
      if (currentCsi && currentCsi.length > 0) {
        // Calculate basic info for the dashboard immediately
        let amp = [];
        let ph = [];
        for (let i = 0; i < currentCsi.length; i += 2) {
          let real = currentCsi[i],
            imag = currentCsi[i + 1];
          amp.push(Math.sqrt(real * real + imag * imag));
          ph.push(Math.atan2(imag, real));
        }

        latestData = {
          rssi: parsed.rssi,
          csi: currentCsi,
          amplitude: amp,
          phase: ph,
          humanDetected: latestData.variance > 3.5, // Updated by Python
          variance: latestData.variance, // Updated by Python
          personEstimate: latestData.personEstimate, // Updated by Python
        };

        // 3. SEND RAW DATA TO PYTHON
        // Broadcast raw data so the Python Client receives it
        wss.clients.forEach((client) => {
          if (client !== ws && client.readyState === 1) {
            client.send(JSON.stringify({ csi: currentCsi, rssi: parsed.rssi }));
          }
        });
      }
    } catch (e) {
      console.error("Error processing message");
    }
  });

  ws.on("close", () => {
    lastCsi = null;
  });
});
