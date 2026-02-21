import websocket
import json
import numpy as np
import os
import csv
import time
import threading

# --- CONFIGURATION ---
NODE_WS_URL = "ws://localhost:3001"
SAVE_FOLDER = "model_data"
RECORD_DURATION = 600  # 2 minutes in seconds
PRE_START_DELAY = 10   # 10 seconds wait

if not os.path.exists(SAVE_FOLDER):
    os.makedirs(SAVE_FOLDER)

# Global variables
is_recording = False
current_label = ""
data_buffer = []

def save_to_csv(label, samples):
    filename = os.path.join(SAVE_FOLDER, f"{label}_{int(time.time())}.csv")
    with open(filename, 'w', newline='') as f:
        writer = csv.writer(f)
        writer.writerows(samples)
    print(f"\n✅ SUCCESS: Saved {len(samples)} samples to {filename}")

def on_message(ws, message):
    global is_recording, data_buffer
    try:
        data = json.loads(message)
        if "csi" in data and is_recording:
            # Standard CSI casting
            csi_raw = np.array(data["csi"], dtype=np.uint8).view(np.int8).astype(np.float64)
            data_buffer.append(csi_raw.tolist())
    except Exception as e:
        print(f"Error: {e}")

def on_open(ws):
    print("✅ Connected to Node.js Server")

def run_timer(label):
    global is_recording, data_buffer
    
    # 1. Countdown Phase
    print(f"\n⏳ Preparing to record {label.upper()}...")
    for i in range(PRE_START_DELAY, 0, -1):
        print(f"   Starting in {i} seconds...", end="\r")
        time.sleep(1)
    
    # 2. Recording Phase
    print(f"\n🔴 RECORDING STARTED: {label.upper()} for {RECORD_DURATION}s")
    data_buffer = []
    is_recording = True
    
    start_time = time.time()
    while time.time() - start_time < RECORD_DURATION:
        remaining = int(RECORD_DURATION - (time.time() - start_time))
        print(f"   Time remaining: {remaining}s | Samples: {len(data_buffer)}", end="\r")
        time.sleep(1)
    
    # 3. Completion Phase
    is_recording = False
    save_to_csv(label, data_buffer)
    print("-------------------------------------------")
    print("Choose next action: 'w' (walking), 's' (sitting), or 'exit'")

def start_ws():
    ws = websocket.WebSocketApp(NODE_WS_URL, on_message=on_message, on_open=on_open)
    ws_thread = threading.Thread(target=ws.run_forever)
    ws_thread.daemon = True
    ws_thread.start()

    print("--- AUTOMATED CSI COLLECTOR ---")
    print("1. Type 'w' for WALKING (2 mins)")
    print("2. Type 's' for SITTING (2 mins)")
    print("3. Type 'exit' to quit")
    
    while True:
        cmd = input().lower()
        if cmd == 'w':
            run_timer('walking')
        elif cmd == 's':
            run_timer('sitting')
        elif cmd == 'exit':
            break

if __name__ == "__main__":
    start_ws()