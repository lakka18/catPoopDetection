# Cat Poop Detection — Snapshot every 30s (no streaming) + PostgreSQL logging
# pip install ultralytics opencv-python requests numpy psycopg2-binary python-dotenv

import os
import time
import cv2
import numpy as np
import requests
from datetime import datetime
from ultralytics import YOLO
import psycopg2
from psycopg2.pool import SimpleConnectionPool
from typing import Optional

# ========= ESP32-CAM =========
ESP32_IP  = "192.168.103.43"
SNAP_URL  = f"http://{ESP32_IP}/capture"
CTRL_URL  = f"http://{ESP32_IP}/control"
DEVICE_ID = "S3-CAM-01"   # set a unique ID per camera if you have more than one

# ========= CAPTURE SCHEDULE (every 30s) =========
CAPTURE_INTERVAL_SEC = 5          # <— your requested interval

# ========= MODEL & RUNTIME =========
model = YOLO("best(2).onnx")
CONFIDENCE_THRESHOLD = 0.6
SAVE_DETECTIONS      = True        # save annotated frame only when detection triggers
ALERT_COOLDOWN       = 10          # seconds between alerts (mostly irrelevant at 30s, but kept)

# ========= STORAGE =========
DET_DIR    = "esp32_detections"
STORE_BLOB = False                 # True = also store annotated image bytes as BYTEA in DB
os.makedirs(DET_DIR, exist_ok=True)

# ========= Postgres =========
DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://espuser:esp-pass@localhost:5432/esp32cam")

pool: Optional[SimpleConnectionPool] = None

def pg_connect_pool():
    global pool
    if pool is None:
        pool = SimpleConnectionPool(
            minconn=1,
            maxconn=5,
            dsn=DATABASE_URL,
            connect_timeout=5
        )

def pg_insert_detection(ts_utc: str, device_id: str,
                        cls_name: Optional[str], conf: Optional[float],
                        file_path: Optional[str], img_bytes: Optional[bytes]):
    """Insert one detection row into PostgreSQL."""
    pg_connect_pool()
    conn = pool.getconn()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO detections (ts, device_id, class, confidence, file_path, image)
                VALUES (to_timestamp(%s, 'YYYY-MM-DD HH24:MI:SS') AT TIME ZONE 'UTC',
                        %s, %s, %s, %s, %s)
            """, (ts_utc, device_id, cls_name, conf, file_path, img_bytes if STORE_BLOB else None))
        conn.commit()
    finally:
        pool.putconn(conn)

# ========= Camera helpers =========
def set_cam(var, val, timeout=3):
    try:
        r = requests.get(CTRL_URL, params={"var": var, "val": val}, timeout=timeout)
        return r.ok
    except Exception:
        return False

# Start with low-latency settings (smaller files → fewer timeouts)
# framesize codes: 10=QVGA, 7=VGA, 6=SVGA, 5=XGA, 4=SXGA, 3=UXGA
set_cam("framesize", 10)   # 320x240
set_cam("quality",   25)   # more compression → smaller JPEG

# ========= HTTP session (reuse TCP) =========
session = requests.Session()
CONNECT_TIMEOUT = 3
READ_TIMEOUT    = 15       # allow enough time for the camera to capture+JPEG

# ========= App state =========
last_alert_time = 0
detection_count = 0

print("📸 Single snapshot mode (every 30s)")
print("Capture URL:", SNAP_URL)
print("DB:", DATABASE_URL)
print("-" * 60)

def save_and_log(annotated_bgr: np.ndarray,
                 prefix: str,
                 cls_name: Optional[str],
                 conf: Optional[float]) -> str:
    """Save annotated image to disk and insert a row into PostgreSQL."""
    ts_name = datetime.utcnow().strftime("%Y%m%d_%H%M%S")    # for filename
    ts_utc  = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S") # for DB

    file_path = f"{DET_DIR}/{prefix}_{ts_name}.jpg"
    cv2.imwrite(file_path, annotated_bgr)

    blob = None
    if STORE_BLOB:
        ok, enc = cv2.imencode(".jpg", annotated_bgr)
        if ok:
            blob = enc.tobytes()

    pg_insert_detection(
        ts_utc=ts_utc,
        device_id=DEVICE_ID,
        cls_name=cls_name,
        conf=conf,
        file_path=file_path,
        img_bytes=blob
    )
    return file_path

def insert_metadata_only():
    """Insert a row with no detection and no image (optional helper)."""
    ts_utc  = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    pg_insert_detection(ts_utc, DEVICE_ID, None, None, None, None)

def grab_snapshot() -> Optional[bytes]:
    try:
        r = session.get(SNAP_URL, timeout=(CONNECT_TIMEOUT, READ_TIMEOUT))
        if r.ok and r.content:
            return r.content
    except requests.exceptions.Timeout:
        print("⏳ Snapshot timeout — will retry next interval.")
    except Exception as e:
        print("❌ Snapshot error:", e)
    return None

def process_one_capture():
    global detection_count, last_alert_time

    img_bytes = grab_snapshot()
    ts_print  = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if not img_bytes:
        print(f"[{ts_print}] No frame captured.")
        # optional: write a metadata-only row so you see a heartbeat in DB
        # insert_metadata_only()
        return

    frame = cv2.imdecode(np.frombuffer(img_bytes, np.uint8), cv2.IMREAD_COLOR)
    if frame is None:
        print(f"[{ts_print}] Failed to decode JPEG.")
        return

    results = model(frame, conf=CONFIDENCE_THRESHOLD, verbose=False)

    poop_detected = False
    top_class, top_conf = None, None

    for r in results:
        if len(r.boxes) > 0:
            poop_detected = True
            # best detection for logging
            best = max(r.boxes, key=lambda b: float(b.conf.item()))
            top_class = r.names[int(best.cls)]
            top_conf  = float(best.conf.item())

    # Always build an annotated frame (for saving if there was a detection)
    annotated = results[0].plot()

    if poop_detected:
        now = time.time()
        if now - last_alert_time > ALERT_COOLDOWN:
            print(f"[{ts_print}] 🚨 ALERT: {top_class}  conf={top_conf:.2f}")
            if SAVE_DETECTIONS:
                path = save_and_log(annotated, "poop", top_class, top_conf)
                print(f"   📸 Saved & logged: {path}")
            detection_count += 1
            last_alert_time = now
        else:
            print(f"[{ts_print}] (Suppressed by cooldown) {top_class} {top_conf:.2f}")
    else:
        print(f"[{ts_print}] No detection.")

try:
    # Simple fixed schedule: run forever, capture once every 30s
    while True:
        start = time.time()
        process_one_capture()
        elapsed = time.time() - start
        sleep_for = max(0.0, CAPTURE_INTERVAL_SEC - elapsed)
        time.sleep(sleep_for)

except KeyboardInterrupt:
    print("\n⚠ Interrupted by user")
finally:
    if pool is not None:
        pool.closeall()
    print("\n✅ Stopped (single-snapshot scheduler).")
