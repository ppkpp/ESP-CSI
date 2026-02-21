import numpy as np
import os
import glob
import csv
import tensorflow as tf
from tensorflow.keras.models import Sequential
from tensorflow.keras.layers import LSTM, Dense, Dropout
from sklearn.model_selection import train_test_split

DATA_PATH = "model_data"
WINDOW_SIZE = 50
MODEL_NAME = "csi_rnn_model.keras"

def extract_amplitude(row):
    # Convert 384 I/Q → 192 amplitude
    amp = []
    for i in range(0, len(row), 2):
        real = float(row[i])
        imag = float(row[i+1])
        amp.append(np.sqrt(real**2 + imag**2))
    return amp

def load_data():
    sequences = []
    labels = []

    label_map = {"walking": 0, "sitting": 1}
    files = glob.glob(os.path.join(DATA_PATH, "*.csv"))

    for file in files:
        label_str = os.path.basename(file).split('_')[0]
        if label_str not in label_map:
            continue

        print(f"📖 Processing {file}")
        label_id = label_map[label_str]
        rows = []
        bad_count = 0

        with open(file, 'r') as f:
            reader = csv.reader(f)
            for row in reader:
                if not row or len(row) != 384:  # Skip corrupted frames
                    bad_count += 1
                    continue

                try:
                    amp = []
                    for i in range(0, len(row), 2):
                        real = float(row[i])
                        imag = float(row[i+1])
                        amp.append(np.sqrt(real**2 + imag**2))

                    if len(amp) != 192:
                        bad_count += 1
                        continue

                    amp = np.array(amp)
                    amp = (amp - np.mean(amp)) / (np.std(amp) + 1e-6)

                    rows.append(amp)
                except:
                    bad_count += 1
                    continue

        print(f"Skipped {bad_count} bad frames in {file}")

        rows = np.array(rows)

        # Sliding window
        for i in range(0, len(rows) - WINDOW_SIZE, 10):
            window = rows[i:i+WINDOW_SIZE]
            sequences.append(window)
            labels.append(label_id)

    return np.array(sequences), np.array(labels)


X, y = load_data()

print("Dataset shape:", X.shape)

y = tf.keras.utils.to_categorical(y, num_classes=2)

X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.2, shuffle=True
)

model = Sequential([
    LSTM(64, input_shape=(WINDOW_SIZE, 192), return_sequences=True),
    Dropout(0.3),
    LSTM(32),
    Dropout(0.3),
    Dense(16, activation='relu'),
    Dense(2, activation='softmax')
])

model.compile(
    optimizer='adam',
    loss='categorical_crossentropy',
    metrics=['accuracy']
)

model.fit(
    X_train,
    y_train,
    epochs=40,
    batch_size=32,
    validation_data=(X_test, y_test)
)

model.save(MODEL_NAME)
print("🎉 Model saved successfully!")
