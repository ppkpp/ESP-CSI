import websocket
import json
import numpy as np
from collections import deque
import tensorflow as tf

NODE_WS_URL = "ws://localhost:3001"
WINDOW_SIZE = 50
CONFIDENCE_THRESHOLD = 0.80

model = tf.keras.models.load_model("csi_rnn_model.keras")

csi_window = deque(maxlen=WINDOW_SIZE)
prediction_history = deque(maxlen=7)

labels = ["WALKING", "SITTING"]

def extract_amplitude(raw_csi):
    raw = np.array(raw_csi, dtype=np.uint8).view(np.int8).astype(np.float32)
    amp = []
    for i in range(0, len(raw), 2):
        real = raw[i]
        imag = raw[i+1]
        amp.append(np.sqrt(real**2 + imag**2))

    amp = np.array(amp)

    # Normalize same as training
    amp = (amp - np.mean(amp)) / (np.std(amp) + 1e-6)

    return amp

def process(raw_csi):
    amp = extract_amplitude(raw_csi)
    csi_window.append(amp)

    if len(csi_window) < WINDOW_SIZE:
        return "CALIBRATING", 0.0

    input_data = np.array(csi_window).reshape(1, WINDOW_SIZE, 192)

    prediction = model.predict(input_data, verbose=0)
    class_idx = np.argmax(prediction[0])
    confidence = prediction[0][class_idx]

    prediction_history.append(class_idx)

    # Majority voting
    final_class = max(set(prediction_history), key=prediction_history.count)
    final_conf = prediction[0][final_class]

    if final_conf > CONFIDENCE_THRESHOLD:
        return labels[final_class], float(final_conf)
    else:
        return "UNCERTAIN", float(final_conf)

def on_message(ws, message):
    data = json.loads(message)

    if "csi" in data:
        label, conf = process(data["csi"])
        print(label)
        ws.send(json.dumps({
            "type": "ML_RESULT",
            "status": label,
            "confidence": conf
        }))

ws = websocket.WebSocketApp(NODE_WS_URL, on_message=on_message)
ws.run_forever()
