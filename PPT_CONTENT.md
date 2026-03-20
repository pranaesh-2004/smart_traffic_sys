# Traffic Risk Analysis System — PPT Content

Use this document to build your PowerPoint presentation. Each section can become 1–2 slides.

---

## Slide 1: Title

**Title:** Traffic Risk Analysis & Smart Traffic Management System  
**Subtitle:** AI-Powered Vehicle Detection, Risk Scoring & Adaptive Signals  
**Optional:** Your name, institution, date

---

## Slide 2: Problem Statement

**What problem does the project address?**

- **Traffic congestion** — Unmanaged flow leads to delays and pollution.
- **Safety risks** — Overspeeding, wrong-lane driving, and intersection conflicts cause accidents.
- **Fixed traffic signals** — Traditional signals don’t adapt to real-time vehicle and pedestrian density.
- **Lack of analytics** — No centralized system to store and analyze traffic data for decision-making.
- **Manual monitoring** — Reliance on human operators instead of automated detection and risk scoring.

**One-liner:** *“Cities need a single system that detects vehicles, scores risk in real time, stores data for analysis, and adapts traffic signals to current conditions.”*

---

## Slide 3: Proposed Solution (Overview)

**Traffic Risk Analysis System** — A web-based platform that:

1. **Detects & tracks vehicles** using YOLO + DeepSORT on video.
2. **Computes risk scores** (overspeed, wrong lane, intersection zone) per vehicle and per frame.
3. **Stores all data** in MongoDB for dashboards, reports, and analytics.
4. **Adaptive traffic signals** — Smart module that switches GREEN/RED based on vehicle and pedestrian counts.
5. **Map & routing** — Dijkstra-based shortest path for traffic-aware routing.
6. **User management** — Login, registration, roles, and session-based access.

**Tech stack in one line:** Flask, MongoDB Atlas, YOLOv8, DeepSORT, OpenCV, Socket.IO, Leaflet.

---

## Slide 4: System Architecture (High-Level)

**Layers:**

| Layer | Components |
|-------|------------|
| **Frontend** | HTML/CSS/JS, Chart.js, Leaflet, Socket.IO client |
| **Backend** | Flask (app.py), REST APIs, WebSocket (Socket.IO) |
| **AI/ML** | YOLOv8 (vehicle detection), DeepSORT (tracking), custom risk logic |
| **Data** | MongoDB Atlas — users, traffic_data, sessions, logs |
| **Entry points** | Main app (app.py), Video analysis (train.py), Smart signals (smart_traffic.py) |

**Flow:** User → Login → Dashboard → Upload video / View map / Smart traffic → YOLO+DeepSORT → Risk calculation → Store in DB → Show on dashboard & reports.

---

## Slide 5: Implementations — 1. Vehicle Detection & Training

**Dataset**

- **Vehicle Detection (YOLOv8)** from Roboflow.
- 626 images, YOLO format, single class: **Vehicle**.
- Preprocessing: resize 640×640; augmentation: 50% horizontal flip.

**Training (train.py / model.py)**

- Base model: **YOLOv8n**.
- Epochs: 20, image size: 416, batch: 4, device: CPU.
- Output: `runs/train/exp/weights/best.pt` (custom vehicle detector).

**Why it helps:** Custom model tuned for your traffic scenes improves detection accuracy over a generic COCO model.

---

## Slide 6: Implementations — 2. Video Risk Analysis Pipeline (train.py)

**Pipeline steps:**

1. **Input:** Uploaded video (e.g. intersection/camera feed).
2. **YOLO** — Detect vehicles (using `best.pt`).
3. **DeepSORT** — Track each vehicle across frames (ID, position over time).
4. **Lane detection** — Simple lane bounds (e.g. 30%–70% of frame width); “wrong lane” if outside.
5. **Intersection zone** — Fixed ROI; vehicles inside get extra risk.
6. **Speed** — Estimated from displacement between frames and FPS.
7. **Risk rules:**
   - Overspeed → +8
   - Wrong lane → +5
   - In intersection zone → +3  
   Level: **critical** (≥10), **high** (≥5), **medium** (≥3), **low** (&lt;3).
8. **Storage** — Every 30 frames: write to MongoDB `traffic_data` (vehicle_count, avg_speed, risk_level, congestion, etc.).
9. **Real-time UI** — Socket.IO streams frames + vehicle list + lane/intersection overlay to the browser.

**Collections used:** `traffic_data`, `processing_sessions`.

---

## Slide 7: Implementations — 3. Main Web Application (app.py)

**Features:**

- **Auth:** Register, login, forgot/reset password (bcrypt, sessions).
- **MongoDB collections:**  
  `users`, `registration_logs`, `login_history`, `traffic_data`, `password_resets`.
- **Pages (after login):**
  - **Dashboard** — Overview, traffic stats, charts.
  - **Map** — Leaflet + Dijkstra shortest path (traffic router).
  - **Smart Traffic** — Link to adaptive signal system.
  - **Reports** — Traffic data summaries.
  - **Analysis** — Model metrics (precision, recall, confusion matrix).
  - **Users** — User management (admin).
  - **Settings** — User preferences.
  - **Logs** — Activity/audit (API uses `activity_logs`).
- **APIs:**  
  `/api/traffic-data`, `/api/traffic-data/all`, `/api/traffic-data/statistics`, user CRUD, settings, logs.

**Default admin:** admin@trafficanalysis.com / Admin@123.

---

## Slide 8: Implementations — 4. Smart Traffic Signal System (smart_traffic.py)

**Idea:** Change signal phase (GREEN for vehicles vs GREEN for pedestrians) using live counts.

**Logic:**

- **YOLO** counts **vehicles** (car, bus, truck, motorcycle) and **pedestrians** (person in lower part of frame).
- **Thresholds:** e.g. vehicle_threshold = 6, pedestrian_threshold = 8.
- **Rules:**
  - Pedestrians ≥ threshold → GREEN for pedestrians, RED for vehicles (with countdown).
  - Low vehicle count + pedestrians waiting → Short pedestrian phase (e.g. 20 s).
  - High vehicle count (congestion) → GREEN for vehicles (e.g. 15 s).
  - Default → Normal cycle (e.g. 6 s vehicles).
- **Input:** Uploaded vehicle and pedestrian videos (or webcam 0 if no upload).

**How it helps:** Reduces waiting time for pedestrians when many are present and prioritizes vehicles when the road is congested.

---

## Slide 9: Implementations — 5. Map & Routing (map.html)

- **Leaflet** — Interactive map.
- **Leaflet Routing Machine** — Route from A to B.
- **Dijkstra shortest path** — Used in the UI for “traffic router” style shortest path.
- **Title in UI:** “SMART TRAFFIC ROUTER · DIJKSTRA SHORTEST PATH”.

**Benefit:** Users can plan optimal routes; can be extended to use live traffic_data for edge weights.

---

## Slide 10: Data Model (MongoDB)

**Main collections:**

- **users** — email, hashed password, role, profile, settings.
- **traffic_data** — data_id, location, vehicle_count, risk_level, risk_score, congestion, average_speed, timestamp, weather, accident_reported, peak_hours, session_id, video_name, frame_id.
- **processing_sessions** — session_id, user_id, video_filename, start/end time, status, total_frames, total_vehicles, avg/max risk.
- **registration_logs** — Registration attempts (email, status, timestamp).
- **login_history** — Login attempts (user_id, email, status, timestamp).
- **password_resets** — Reset tokens and expiry.

**Why it helps:** Single source of truth for traffic and users; supports dashboards, reports, and auditing.

---

## Slide 11: How It Helps (Benefits)

| Benefit | How the system delivers it |
|--------|-----------------------------|
| **Safety** | Real-time risk scoring (overspeed, wrong lane, intersection); critical/high risk highlighted. |
| **Congestion** | Vehicle count + congestion level stored; smart signals give GREEN to vehicles when congested. |
| **Pedestrian priority** | Smart traffic gives GREEN to pedestrians when count exceeds threshold. |
| **Data-driven decisions** | All traffic and sessions in MongoDB; statistics API and reports for trends. |
| **Accountability** | Registration/login logs; processing sessions linked to user and video. |
| **Scalable access** | Role-based users; one dashboard for admins and operators. |
| **Routing** | Map with Dijkstra-based shortest path for efficient travel planning. |

---

## Slide 12: Current Problems / Limitations

**Technical issues:**

1. **Code quality**
   - `app.py`: Duplicate `import socketio`; erroneous `from yaml import emit` (conflicts with Socket.IO `emit`).
   - `smart_traffic.py`: `vehicle_video_path` and `pedestrian_video_path` not initialized at startup — can cause errors if “Start” is pressed before upload.

2. **Integration**
   - **Two servers:** Main app is `app.py` (port 5000); full video pipeline (YOLO+DeepSORT+Socket.IO) is in `train.py` (also port 5000). Only one can run at a time unless ports or apps are split/merged.
   - **Smart traffic:** `smart_traffic.py` is a separate Flask app; `/smart_traffic` in app.py only serves HTML. The page may expect the standalone smart_traffic server or different APIs.

3. **Missing data**
   - **activity_logs:** Used by `/api/logs` but not created or populated in app.py — Logs page may be empty or fail.

4. **Operational**
   - Video processing is CPU-bound (YOLO on CPU); heavy videos may be slow.
   - Smart traffic uses fixed thresholds; no auto-tuning from historical traffic_data.

**Suggested next steps:** Fix imports and global vars; merge train.py into app.py or run on another port; add activity_logs initialization and logging; consider GPU for YOLO.

---

## Slide 13: Screenshots / Demo Points (What to Show)

1. **Login** — Login page and successful redirect to dashboard.
2. **Dashboard** — Cards (e.g. total records, critical count), charts (risk distribution, congestion).
3. **Risk Analysis** — Upload video → Start → Live frame stream with bounding boxes, IDs, risk labels (overspeed, wrong lane, intersection), lane and intersection overlay.
4. **Map** — Select A/B and show route (Dijkstra/shortest path).
5. **Smart Traffic** — Upload vehicle + pedestrian videos, Start, show status (vehicle/pedestrian count, signal status, countdown).
6. **Reports** — Traffic data table or charts.
7. **Analysis** — Model metrics (precision, recall, confusion matrix) if you have saved results.
8. **Users** — List users (admin only).
9. **API** — Quick call to `/api/traffic-data/statistics` or `/api/traffic-data/all` to show JSON.

---

## Slide 14: Conclusion

**Summary**

- **What:** A Traffic Risk Analysis System with vehicle detection (YOLOv8), tracking (DeepSORT), risk scoring, MongoDB storage, adaptive smart signals, and a map with shortest path.
- **How:** Flask backend, REST + WebSocket, custom-trained YOLO, rule-based risk and signal logic.
- **Why:** Improve safety (risk awareness), reduce congestion (data + adaptive signals), prioritize pedestrians when needed, and support planning (routing + reports).

**Future work (optional slide or bullet):**

- Merge video pipeline into main app or run on separate port with clear docs.
- Fix activity_logs and all known bugs.
- Use GPU for YOLO; optional fine-tuning with more data.
- Auto-tune smart traffic thresholds from traffic_data.
- Add real-time camera support and alerts for critical risk.

---

## Slide 15: Thank You / Q&A

- **Thank you**
- **Questions?**
- **Contact / repository link (if any)**

---

## Quick Reference: Key Files

| File | Purpose |
|------|--------|
| app.py | Main Flask app: auth, dashboard, map, reports, users, settings, traffic APIs. |
| train.py | YOLO+DeepSORT video pipeline, risk calculation, MongoDB traffic_data, Socket.IO. |
| smart_traffic.py | Standalone Flask app: vehicle/pedestrian count, adaptive signal logic. |
| model.py | YOLO training script (same dataset as train.py). |
| requirements.txt | Flask, PyMongo, ultralytics, opencv, torch, etc. |
| Vehicle_Detection_Image_Dataset/ | Roboflow dataset (626 images), data.yaml. |
| runs/train/exp/weights/best.pt | Trained vehicle detection weights. |

Use this content to create your slides; you can copy-paste bullet points and tables directly into PowerPoint or Google Slides.
