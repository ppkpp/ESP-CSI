const express = require("express");
const { WebSocketServer } = require("ws");
const path = require("path");

const HTTP_PORT = 3000;
const WS_PORT = 3001;

// ===== MOTION SETTINGS =====
const HISTORY_SIZE = 20;      // number of frames to smooth
const MOTION_THRESHOLD = 25;  // adjust sensitivity (higher = less sensitive)

const app = express();

// Latest data for dashboard
let latestData = {
    rssi: 0,
    csi: [],
    amplitude: [],
    phase: [],
    humanDetected: false,
    variance: "0.00",
    mlStatus: "INITIALIZING...",
    mlConfidence: 0
};

// CSI amplitude history
let ampHistory = [];

app.use(express.static(path.join(__dirname, "public")));

app.get("/data", (req, res) => res.json(latestData));

app.listen(HTTP_PORT, "0.0.0.0", () => {
    console.log(`🚀 Dashboard running at http://localhost:${HTTP_PORT}`);
    console.log(`📡 WebSocket listening on port ${WS_PORT}`);
});

// ===== WebSocket Server =====
const wss = new WebSocketServer({ port: WS_PORT, host: "0.0.0.0" });

wss.on("connection", (ws) => {
    console.log(`[${new Date().toLocaleTimeString()}] Device Connected`);

    ws.on("message", (data) => {
        try {
            const parsed = JSON.parse(data.toString());

            // 1️⃣ Handle ML results (optional)
            if (parsed.type === "ML_RESULT") {
                latestData.mlStatus = parsed.status;
                latestData.mlConfidence = (parsed.confidence * 100).toFixed(1);
                return;
            }

            // 2️⃣ Handle CSI frames
            const currentCsi = parsed.csi;
            if (!currentCsi || currentCsi.length === 0) return;

            // Calculate amplitude and phase
            let amplitude = [];
            let phase = [];
            for (let i = 0; i < currentCsi.length; i += 2) {
                const real = currentCsi[i];
                const imag = currentCsi[i + 1];
                amplitude.push(Math.sqrt(real * real + imag * imag));
                phase.push(Math.atan2(imag, real));
            }

            // Push average amplitude to history
            const avgAmp = amplitude.reduce((a, b) => a + b, 0) / amplitude.length;
            ampHistory.push(avgAmp);
            if (ampHistory.length > HISTORY_SIZE) ampHistory.shift();

            // Calculate variance
            let variance = 0;
            if (ampHistory.length > 1) {
                const mean = ampHistory.reduce((a, b) => a + b, 0) / ampHistory.length;
                variance = ampHistory.reduce((a, b) => a + Math.pow(b - mean, 2), 0) / ampHistory.length;
            }

            const humanDetected = variance > MOTION_THRESHOLD;

            // Update latestData for dashboard
            latestData = {
                rssi: parsed.rssi,
                csi: currentCsi,
                amplitude,
                phase,
                humanDetected,
                variance: variance.toFixed(2),
                mlStatus: latestData.mlStatus,
                mlConfidence: latestData.mlConfidence
            };

            // Forward raw data to other clients (optional)
            wss.clients.forEach(client => {
                if (client !== ws && client.readyState === 1) {
                    client.send(JSON.stringify({
                        csi: currentCsi,
                        rssi: parsed.rssi,
                        humanDetected
                    }));
                }
            });

        } catch (e) {
            console.error("❌ Error processing message", e);
        }
    });

    ws.on("close", () => {
        console.log("🔌 Device Disconnected");
    });
});
