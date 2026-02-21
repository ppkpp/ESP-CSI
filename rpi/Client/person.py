import websocket
import json
import numpy as np
from collections import deque
import tensorflow as tf

# --- CONFIGURATION ---
NODE_WS_URL = "ws://localhost:3001"
WINDOW_SIZE = 50
PRED_HISTORY = 7
CONFIDENCE_THRESHOLD = 0.80  # Threshold for human detection

# --- LOAD MODEL ---
model = tf.keras.models.load_model("csi_rnn_model.keras")

# --- STATE ---
csi_window = deque(maxlen=WINDOW_SIZE)
prediction_history = deque(maxlen=PRED_HISTORY)
labels = ["WALKING", "SITTING"]

# --- HELPER FUNCTIONS ---
def extract_amplitude(raw_csi):
    """
    Convert raw I/Q CSI values into normalized amplitude
    """
    raw = np.array(raw_csi, dtype=np.uint8).view(np.int8).astype(np.float32)
    amp = []
    for i in range(0, len(raw), 2):
        real = raw[i]
        imag = raw[i + 1]
        amp.append(np.sqrt(real**2 + imag**2))
    amp = np.array(amp)
    amp = (amp - np.mean(amp)) / (np.std(amp) + 1e-6)
    return amp

def process_csi(raw_csi):
    """
    Process a CSI frame: update window, predict activity,
    apply majority voting, and determine human presence.
    """
    amp = extract_amplitude(raw_csi)
    csi_window.append(amp)

    if len(csi_window) < WINDOW_SIZE:
        return "CALIBRATING", 0.0, False

    # Prepare input for model
    input_data = np.array(csi_window).reshape(1, WINDOW_SIZE, 192)
    prediction = model.predict(input_data, verbose=0)
    class_idx = np.argmax(prediction[0])
    confidence = prediction[0][class_idx]

    # Majority voting
    prediction_history.append(class_idx)
    final_class = max(set(prediction_history), key=prediction_history.count)
    final_conf = prediction[0][final_class]

    human_detected = final_conf >= CONFIDENCE_THRESHOLD
    activity_label = labels[final_class] if human_detected else "NO_HUMAN"

    return activity_label, float(final_conf), human_detected

# --- WEBSOCKET CALLBACKS ---
def on_message(ws, message):
    try:
        data = json.loads(message)
        print(len(data["csi"]))
        if "csi" in data:
            activity, confidence, human_detected = process_csi(data["csi"])

            # Print for debugging
            print(f"[HUMAN: {human_detected}] {activity} ({confidence:.2f})")

            # Send result back to Node.js server
            ws.send(json.dumps({
                "type": "ML_RESULT",
                "status": activity,
                "confidence": confidence,
                "humanDetected": human_detected
            }))
    except Exception as e:
        print("Error processing message:", e)

def on_open(ws):
    print("✅ Connected to Node.js WebSocket server.")

def on_close(ws):
    print("⚠️ Disconnected from WebSocket server.")

def on_error(ws, error):
    print("❌ WebSocket error:", error)

# --- MAIN ---
if __name__ == "__main__":
    ws = websocket.WebSocketApp(
        NODE_WS_URL,
        on_message=on_message,
        on_open=on_open,
        on_close=on_close,
        on_error=on_error
    )
    ws.run_forever()
