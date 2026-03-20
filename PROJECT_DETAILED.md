# Traffic Risk Analysis System — Detailed Project Description

This document describes the project at `d:\mi_project` in full detail: purpose, architecture, each component, data flow, and how the parts work together.

---

## 1. Purpose and Scope of the Project

The project is a **Traffic Risk Analysis and Smart Traffic Management System**. It is a web-based application that allows authorized users to:

- Log in and access a central dashboard.
- Upload traffic or intersection videos and run AI-based vehicle detection and tracking.
- See real-time risk scoring for each vehicle (overspeeding, wrong lane, intersection zone) and have that data stored in a database.
- View traffic data on a map and compute shortest-path routes (Dijkstra) with traffic context.
- Use a separate Smart Traffic Signal module that adapts signal phases (GREEN for vehicles vs GREEN for pedestrians) based on live vehicle and pedestrian counts.
- View reports, model analysis (precision, recall, confusion matrix), user management, settings, and activity logs.

The system targets traffic analysts, city planners, or operators who need to monitor risk, analyze historical traffic data, and experiment with adaptive signal logic. It uses a single MongoDB database (`traffic_analysis`) for users, traffic records, sessions, and logs, and uses YOLO plus DeepSORT for detection and tracking in the video pipeline.

---

## 2. High-Level Architecture and Entry Points

The project has **three main entry points**:

1. **`app.py`** — Main Flask application. It serves the login page, dashboard, map, smart traffic page, reports, analysis, users, settings, and logs. It connects to MongoDB Atlas, handles all authentication (register, login, forgot/reset password), and exposes REST APIs for traffic data, user management, and settings. It runs on `http://localhost:5000` and does **not** run the video processing pipeline or Socket.IO by default.
2. **`train.py`** — Flask application that includes **Socket.IO** and the full **video risk analysis pipeline**. It loads the custom-trained YOLO model (`runs/train/exp/weights/best.pt`), DeepSORT, and processes uploaded videos frame-by-frame: detection, tracking, lane/intersection checks, risk calculation, and storage to MongoDB. It also runs on port 5000 when started, so it is intended either as a replacement for `app.py` when doing risk analysis or as a separate service on another port (currently not configured that way).
3. **`smart_traffic.py`** — Standalone Flask application for the Smart Traffic Signal System. It uses the generic YOLOv8n model to count vehicles and pedestrians from two video feeds (or webcam), runs a control loop that switches signal phases based on thresholds, and exposes `/`, `/status`, `/start`, `/stop`, and `/upload`. It does not use the same MongoDB or auth as `app.py`; it is a separate script.

When a user opens the **Smart Traffic** or **Risk Analysis** page from the main app (`app.py`), they are served HTML from the main app’s templates (`smart_traffic.html`, `risk_analysis.html`). The Risk Analysis page is designed to work with a server that provides Socket.IO events and upload/processing endpoints (as in `train.py`). The Smart Traffic page can either call the main app’s backend or a separately running `smart_traffic.py` server, depending on how the frontend is configured.

The **database** is MongoDB Atlas. The connection string is built from environment variables `MONGO_USERNAME` and `MONGO_PASSWORD` in a `.env` file, with the database name fixed as `traffic_analysis`. Both `app.py` and `train.py` use a singleton `MongoDBConnection` class that connects once and initializes collections and indexes.

---

## 3. Main Application (app.py) in Detail

### 3.1 Setup and Configuration

- **Flask** app is created with `CORS` enabled for `http://localhost:5000` and `http://127.0.0.1:5000`, and `supports_credentials=True` for cookie-based sessions.
- **Session**: `secret_key` comes from `SECRET_KEY` in `.env` or a random 32-byte hex; `permanent_session_lifetime` is one day.
- **MongoDB**: On first access to `mongo_db.db`, the singleton connects using `mongodb+srv://...@cluster0.w97j9.mongodb.net/` and then runs `_initialize_collections()`.

### 3.2 MongoDB Connection and Collection Initialization

The `MongoDBConnection` class uses a singleton pattern. In `connect()` it:

- Reads `MONGO_USERNAME` and `MONGO_PASSWORD` from the environment, URL-encodes them with `quote_plus`, and builds the Atlas URI.
- Creates a `MongoClient` with 10-second timeouts, pings the server, and sets `self._db = self._client['traffic_analysis']`.
- Calls `_initialize_collections()`.

In `_initialize_collections()` the following is done:

- **users**: Unique indexes on `email` and `user_id`. If the collection is empty, a default admin user is inserted: email `admin@trafficanalysis.com`, password `Admin@123` (bcrypt-hashed), role `admin`, with profile and settings sub-documents.
- **registration_logs**: Indexes on `email`, `timestamp`, `status`. Used to log every registration attempt (success or failure).
- **login_history**: Indexes on `user_id`, `email`, `timestamp`. Used to log every login attempt.
- **traffic_data**: Compound index on `(location, timestamp)` and indexes on `risk_level` and `timestamp`. If the collection is empty, two sample documents are inserted (e.g. Main Street Junction with high risk, Highway 101 Exit 5 with critical risk and accident reported).
- **password_resets**: Indexes on `email`, unique on `token`, and on `expiry`. Used to store reset tokens when a user requests a password reset.

After initialization, the code prints a summary of all collection names and document counts. The **activity_logs** collection is referenced later by the `/api/logs` endpoint but is **not** created or initialized here, so the Logs page may fail or return no data if nothing else ever creates that collection.

### 3.3 Helper Functions

- **validate_email(email)** — Returns True if the string contains `@` and `.` and has length greater than 5.
- **validate_password(password)** — Requires at least 6 characters; returns a tuple (success boolean, list of error messages).
- **log_registration_attempt(email, status, details)** — Inserts a document into `registration_logs` with `log_id`, `email`, `status`, `details`, `timestamp`, and optionally `ip_address` and `user_agent` from the Flask request.
- **log_login_attempt(user_id, email, status, details)** — Inserts a document into `login_history` with `login_id`, `user_id`, `email`, `status`, `details`, `timestamp`, and optionally request metadata.

### 3.4 Page Routes (HTML)

- **`/`** — Clears the session and renders `login.html`. This is the main entry point for unauthenticated users.
- **`/loading`** — Renders `loading.html` (e.g. a loading animation before redirecting to login).
- **`/dashboard`** — Protected. If `user_id` is not in the session, the user is redirected to `/`. Otherwise the user document is loaded from `users` by `ObjectId(session['user_id'])`, password is excluded, dates are serialized to ISO strings, and `dashboard.html` is rendered with the user object.
- **`/map`** — Protected. Renders `map.html` with the current user name. The map page implements Leaflet, Leaflet Routing Machine, and client-side Dijkstra-based cost for “shortest path” and route comparison.
- **`/smart_traffic`** — Protected. Renders `smart_traffic.html` with the user name.
- **`/reports`** — Protected. Renders `reports.html`.
- **`/users`** — Protected. Renders `users.html` for user management.
- **`/settings`** — Protected. Renders `settings.html`.
- **`/analysis`** — Protected. Renders `analysis.html` for model analysis (precision, recall, confusion matrix).
- **`/logs`** — Protected. Renders `logs.html` for activity logs.

All protected routes redirect to the index (login) if the user is not in the session.

### 3.5 Authentication API

- **POST `/api/register`** — Expects JSON: `name`, `email`, `password`. Validates name length (≥2), email format, and password length (≥6). Checks if the email already exists in `users`. If not, hashes the password with bcrypt, creates a new user document with `user_id` (UUID), `role` `user`, `status` `active`, `email_verified` False, `profile` and `settings`, inserts into `users`, logs the attempt in `registration_logs`, and returns success and `user_id`. On duplicate email or duplicate key, returns 400 and logs failure.
- **POST `/api/login`** — Expects JSON: `email`, `password`. Finds the user by email in `users`. If not found, logs failed attempt in `login_history` and returns 401. If found, checks password with bcrypt; on success updates `last_login`, `updated_at`, increments `login_count`, logs success in `login_history`, sets session (`user_id`, `user_email`, `user_name`, `user_role`, `user_id_str`), and returns JSON with success, redirect URL to dashboard, and user info. On wrong password, logs failure and returns 401.
- **POST `/api/forgot-password`** — Expects JSON: `email`. If the user exists in `users`, generates a 32-byte URL-safe token and expiry 24 hours later, and inserts a document into `password_resets` (reset_id, user_id, email, token, expiry, used False, created_at, ip_address). Always returns a generic success message (no disclosure of whether the email exists).
- **POST `/api/reset-password`** — Expects JSON: `email`, `token`, `password`. Finds a non-expired, unused record in `password_resets` for that email and token. If found, hashes the new password, updates the user’s password in `users`, marks the reset record as used with `used_at`, and returns success.
- **POST `/api/logout`** — Clears the session and returns success.
- **GET `/api/auth/status`** — Returns whether the client is authenticated and, if so, the user’s email, name, and role from the session.

### 3.6 User and Profile API

- **GET `/api/users/profile`** — Requires session. Fetches the current user from `users` by `session['user_id']`, excludes password, serializes dates, and returns the user object.
- **GET `/api/users`** — Requires session. Returns all users from `users` with password and `_id` excluded.
- **GET/PUT/DELETE `/api/users/<user_id>`** — Requires session. GET returns the user with that `user_id` (no password). PUT expects JSON with `name`, `email`, `role`, `status` and updates that user. DELETE removes the user by `user_id`.

### 3.7 Traffic Data API

- **GET `/api/traffic-data`** — Query params: `limit` (default 100), optional `risk_level`. Queries `traffic_data` with optional risk filter, sorts by `timestamp` descending, limits results, excludes `_id`, and returns `success`, `count`, and `data`.
- **GET `/api/traffic-data/all`** — Same idea: `limit`, optional `risk_level`, returns documents from `traffic_data` sorted by timestamp, with `success`, `count`, `data`.
- **GET `/api/traffic-data/statistics`** — Aggregates over `traffic_data`: total record count, average vehicle count, average speed, critical count (number of documents with `risk_level` `critical`), risk level distribution (count and averages per level), congestion distribution (count per congestion value). Returns all of this under a `statistics` key.

These endpoints are used by the dashboard, reports, and any client that needs to list or analyze stored traffic data.

### 3.8 Settings and Logs API

- **GET/PUT `/api/settings`** — Requires session. GET returns the current user’s `settings` sub-document from `users`. PUT accepts JSON and updates the `settings` field for the current user.
- **GET `/api/logs`** — Requires session. Reads from the `activity_logs` collection with a limit (default 100), sorts by `timestamp` descending, and returns the list. The collection is never created or written to in `app.py`, so this may return empty or error if the collection does not exist.

### 3.9 Debug and Test

- **GET `/api/test`** — Returns JSON with API status, `db_connected`, database name, and timestamp.
- **GET `/api/debug/collections`** — Returns database name and, for each collection, document count and a sample document (for `users`, password and `_id` are excluded).
- **GET `/api/debug/registration-logs`** — Returns the last 20 documents from `registration_logs` with serialized timestamps.

### 3.10 Static and Other

- **GET `/images/<filename>`** — Sends files from the `images` directory (e.g. for analysis page images).

### 3.11 Run Configuration

When `app.py` is run as main, it optionally ensures `bcrypt` is installed, creates a `templates` folder if missing, prints a banner “TRAFFIC RISK ANALYSIS SYSTEM”, prints MongoDB status and collection counts, and lists the default admin credentials and debug endpoints. Then it starts the Flask development server with `app.run(host='localhost', port=5000, debug=True)`.

**Known issue in app.py:** There is a duplicate `import socketio` and an erroneous `from yaml import emit`, which can override or conflict with Flask-SocketIO’s `emit` and cause problems if Socket.IO is later added to this app.

---

## 4. Video Risk Analysis Pipeline (train.py) in Detail

### 4.1 Role of train.py

`train.py` is a Flask application that provides the **AI-based video risk analysis** feature. It loads a custom YOLO model trained for vehicle detection, uses DeepSORT to track vehicles across frames, applies simple lane and intersection zones, computes per-vehicle risk (overspeed, wrong lane, intersection), and stores aggregated results in MongoDB. It also streams annotated frames and vehicle data to the browser in real time via Socket.IO.

### 4.2 Dependencies and Configuration

- Uses **OpenCV** (cv2), **numpy**, **ultralytics** (YOLO), **deep_sort_realtime** (DeepSort), **Flask**, **Flask-SocketIO**, **Flask-CORS**, **python-dotenv**, **pymongo**, **bcrypt**, **threading**, **base64**, **uuid**, etc.
- There is a workaround for a deprecated `symbol` module: `sys.modules['symbol'] = types.ModuleType('symbol')`.
- Flask app has `UPLOAD_FOLDER` set to `uploads`, max content length 500 MB, and the same session and CORS setup as in app.py. **Socket.IO** is attached with `SocketIO(app, cors_allowed_origins="*", max_http_buffer_size=10**7)`.
- MongoDB connection uses the same pattern as app.py (singleton, same URI from env, database `traffic_analysis`). In `_initialize_collections()` it only ensures **users** (unique index on email), **traffic_data** (indexes on data_id, location, risk_level, timestamp, session_id), and **processing_sessions** (unique session_id, index on user_id). It does not create registration_logs, login_history, or password_resets.

### 4.3 YOLO and DeepSORT

- **YOLO**: `model = YOLO("runs/train/exp/weights/best.pt")` — the custom-trained vehicle detector. The model is moved to CPU.
- **DeepSORT**: `DeepSort(max_age=30, n_init=2, embedder="mobilenet", max_iou_distance=0.7)` for multi-object tracking. Detections are passed as (bbox, confidence, class_name); tracks are updated each frame.

### 4.4 Vehicle, Lane, Intersection, and Risk Logic

- **Vehicle class**: Each tracked object has `id` (track_id), `position`, `prev_position`, `speed`, `risk_score`, `risk_level`, `reasons` (list of strings), and `history` (recent positions and times). `update(new_position, fps)` updates position, computes speed via `estimate_speed(prev_position, position, fps)` (Euclidean distance between positions multiplied by fps), and appends to history (capped at 50). `to_dict()` returns a JSON-serializable representation for the frontend.

- **estimate_speed(prev_pos, curr_pos, fps)**: Speed is computed as the L2 distance between the two pixel positions multiplied by fps. This is a proxy for “movement speed” in pixel space; it is not calibrated to real-world km/h unless the scene is calibrated.

- **LaneDetection**: `detect_lanes(frame)` sets lane boundaries as a fraction of frame width: `left = int(w * 0.3)`, `right = int(w * 0.7)`. `wrong_lane(vehicle)` returns True if the vehicle’s x-coordinate is outside [left, right].

- **IntersectionArea**: Fixed rectangle `x_range = (100, 300)`, `y_range = (200, 400)`. `contains(vehicle)` returns True if the vehicle’s (x, y) lies inside this rectangle.

- **calculate_risk(vehicle, lanes, intersection, speed_limit)**:
  - If `vehicle.speed > speed_limit`: add 8 to risk_score, append "Overspeed".
  - If `lanes.wrong_lane(vehicle)`: add 5, append "Wrong Lane".
  - If `intersection.contains(vehicle)`: add 3, append "Intersection Zone".
  - Then set `vehicle.risk_level`: `critical` if score ≥ 10, `high` if ≥ 5, `medium` if ≥ 3, else `low`.
  - Returns the vehicle’s risk_score.

The default `speed_limit` is 60 (used as a threshold for the pixel-based “speed” in the loop).

### 4.5 MongoDB Storage (train.py)

- **store_traffic_data(...)**: Builds a document with `data_id` (UUID), `location`, `vehicle_count`, `risk_level`, `risk_score`, `congestion`, `average_speed`, `timestamp`, `weather`, `accident_reported`, `peak_hours`, `created_at`, and also `session_id`, `video_name`, `frame_id`. Inserts into `traffic_data`. Uses the global `current_session_id` set when processing starts.

- **store_processing_session(user_id, video_filename)**: Inserts into `processing_sessions` a document with `session_id` (UUID), `user_id`, `video_filename`, `start_time`, `end_time` None, `status` `'processing'`, and numeric fields 0. Returns the new session_id.

- **update_processing_session(session_id, total_frames, total_vehicles, avg_risk, max_risk)**: Updates that session’s document with the given numbers.

- **complete_processing_session(session_id)**: Sets `end_time` and `status` to `'completed'`.

### 4.6 Video Processing Loop (process_video)

- **Input**: `video_path` (path to uploaded video file).
- Opens the video with OpenCV. If it fails, emits `processing_error` via Socket.IO and returns.
- Reads FPS (default 30 if missing). Gets `user_id` from Flask session or uses `'anonymous'`. Creates a new processing session and sets the global `current_session_id`.
- **Per frame**:
  - Reads a frame; if no frame, breaks.
  - Runs lane detection on the frame (updates `lanes.left`, `lanes.right`, etc.).
  - Keeps a copy in `current_frame` (used by the optional MJPEG `video_feed` generator).
  - Runs `model.predict(frame, conf=0.4, verbose=False)`. Converts boxes to (x1, y1, w, h), confidence, and class "vehicle" for DeepSORT.
  - Calls `deepsort.update_tracks(detections, frame=frame)`.
  - For each confirmed track: gets track_id and bounding box; computes center (cx, cy). Creates or updates a `Vehicle` in the global `vehicle_db`, then calls `calculate_risk` for that vehicle. Accumulates vehicle_count, total_speed, total_risk_sum, max_risk, and counts of high_risk and critical.
  - Draws bounding boxes and risk labels (ID, risk_level, risk_score, speed and reasons) on the frame with color by risk (red critical, orange high, green low). Draws lane lines and intersection rectangle and a text overlay with video name and session id.
  - Computes frame-level averages: avg_speed, avg_risk. Sets overall_risk and congestion from critical_count, high_risk_count, vehicle_count (e.g. critical → "critical" / "severe", else high_risk_count > 2 → "high" / "heavy", etc.).
  - Every 30 frames, calls `store_traffic_data(...)` with the current aggregates and location like "Intersection - Frame {frame_id}".
  - Every 100 frames, calls `update_processing_session` with current frame_id, len(vehicle_db), avg_risk, max_risk.
  - Encodes the frame as JPEG, base64, and emits Socket.IO event `frame_update` with frame, vehicles list, lane_info, intersection info, timestamp, frame_id, video_name, session_id.
  - Uses `socketio.sleep(0.01)` to throttle.
- After the loop, optionally stores one final traffic_data record and calls `complete_processing_session`. Then emits `processing_complete` with total_vehicles and session_id.
- Sets `is_processing = False` and releases the video capture.

The loop can be stopped by setting the global `is_processing` to False (e.g. via Socket.IO `stop_processing`).

### 4.7 Flask Routes in train.py

- **GET `/`** — Renders `risk_analysis.html` (not the login page). So when you run train.py, the root URL is the risk analysis UI.
- **GET `/video_feed`** — Returns a streaming response that repeatedly encodes `current_frame` as JPEG and yields MJPEG boundary frames. This is an alternative to Socket.IO for viewing the current frame.
- **POST `/upload`** — Expects a file in request key `video`. Saves it under `uploads` with a UUID filename, sets global `current_video_path` and `video_filename`, and returns JSON with success and message.

### 4.8 Socket.IO Events in train.py

- **start_processing**: Payload can include `speed_limit` (default 60). Checks that `current_video_path` is set; then starts a daemon thread that runs `process_video(current_video_path)` and emits `processing_started`.
- **stop_processing**: Sets `is_processing = False` and emits `processing_stopped`.
- **reset_processing**: Clears vehicle_db, resets processing state and video path/filename/session_id, and emits `reset_complete`.
- **get_stats**: Emits `stats_update` with total_vehicles, active_vehicles, high_risk count, overspeed/wrong_lane counts, video_name, session_id.

### 4.9 Traffic Data API in train.py

train.py also defines REST endpoints for traffic data, so that the same server can both run the pipeline and serve data:

- **GET `/api/traffic-data/all`** — Same semantics as in app.py: limit, optional risk_level, returns traffic_data sorted by timestamp.
- **GET `/api/traffic-data/by-risk/<risk_level>`** — Filter by risk_level.
- **GET `/api/traffic-data/by-location`** — Query param `location`, regex search on `traffic_data.location`.
- **GET `/api/traffic-data/by-session/<session_id>`** — Filter by session_id.
- **GET `/api/traffic-data/statistics`** — Aggregations: total_records, recent_24h count, risk_distribution, congestion_distribution, top_locations by vehicle count.
- **GET `/api/traffic-data/sample`** — Returns a single hardcoded sample document.

### 4.10 Main Block

When run as main, train.py ensures bcrypt and templates folder exist, prints connection and collection info, and then runs **socketio.run(app, debug=True, host='0.0.0.0', port=5000)**. So running train.py binds to port 5000 and serves the risk analysis UI and Socket.IO; it does not serve the login or dashboard from app.py. To use the full app (login, dashboard, map, etc.) and still have risk analysis, you would either run app.py and integrate the train.py pipeline into it (or run train.py on another port and point the risk analysis page to that server).

---

## 5. Smart Traffic Signal System (smart_traffic.py) in Detail

### 5.1 Purpose

The Smart Traffic Signal System is a separate Flask application that simulates **adaptive traffic signals** based on live vehicle and pedestrian counts from video (or webcam). The idea is: when many pedestrians are waiting, give them GREEN; when the road is congested, give vehicles GREEN longer; otherwise alternate in a “normal” cycle.

### 5.2 Models and Classes

- Two YOLO instances: **vehicle_model** and **pedestrian_model**, both `YOLO("yolov8n.pt")` (generic COCO model, not the custom vehicle model).
- **vehicle_classes** = `['car', 'bus', 'truck', 'motorcycle']`.
- **pedestrian_class** = `'person'`.
- **vehicle_threshold** = 6, **pedestrian_threshold** = 8. These control when the system switches phase.

### 5.3 Global State

- **vehicle_count**, **pedestrian_count**: Current counts from the two feeds.
- **vehicle_frame**, **pedestrian_frame**: Latest annotated frames (for status API).
- **signal_status**: String describing the current signal state (e.g. “GREEN for Pedestrians | RED for Vehicles”).
- **system_active**: Whether the system has been started.
- **pause_vehicle**: A `threading.Event`. When set, the vehicle processing thread runs; when cleared, that thread blocks (so “RED for vehicles” is implemented by pausing the vehicle feed).
- **vehicle_video_path** and **pedestrian_video_path**: Set only when the user uploads files via `/upload`. They are **not** initialized at module load. If the user clicks Start without uploading, `process_vehicle_feed` and `process_pedestrian_feed` will reference these names before assignment and can raise **NameError**.

### 5.4 Routes

- **GET `/`** — Renders `smart_traffic.html`.
- **GET `/status`** — Returns JSON: vehicle_count, pedestrian_count, signal_status, system_active, and base64-encoded vehicle_frame and pedestrian_frame.
- **POST `/start`** — If not already active, sets system_active True, stop_threads False, and starts three daemon threads: `process_vehicle_feed`, `process_pedestrian_feed`, `traffic_control_loop`. Returns JSON “System started”.
- **POST `/stop`** — Sets system_active and stop_threads so the three loops exit.
- **POST `/upload`** — Form data: `type` (e.g. 'vehicle' or 'pedestrian') and `file`. Saves the file as `uploads/vehicle_<timestamp>.mp4` or `uploads/pedestrian_<timestamp>.mp4` and sets the corresponding global path.

### 5.5 Processing Threads

- **process_vehicle_feed**: Opens `cv2.VideoCapture(vehicle_video_path if vehicle_video_path else 0)`. In a loop (while not stop_threads), waits on `pause_vehicle`, reads a frame, runs vehicle_model inference, counts boxes whose class is in vehicle_classes, sets vehicle_count and vehicle_frame (results.plot()), and sleeps 1/fps. So when pause_vehicle is cleared, the vehicle feed effectively pauses.
- **process_pedestrian_feed**: Same idea with pedestrian_video_path or 0. Counts only persons whose bounding box bottom (ymin) is below 65% of frame height (pedestrian “zone”). Updates pedestrian_count and pedestrian_frame.
- **traffic_control_loop**: Runs until stop_threads. Each iteration:
  - Builds a status string with vehicle and pedestrian counts.
  - If pedestrian_count >= 8: “GREEN for Pedestrians”, clears pause_vehicle (pause vehicle feed), countdown min(pedestrian_count*2, 30) seconds, then sets pause_vehicle again.
  - Else if vehicle_count < 5 and pedestrian_count > 0: “GREEN for Pedestrians” for 20 seconds (pause vehicle).
  - Else if vehicle_count >= 6: “Traffic Congestion”, GREEN for vehicles (pause_vehicle set), 15 s countdown.
  - Else: “Normal flow”, GREEN for vehicles, 6 s countdown.
  - Then sleeps 1 second and repeats.

So the logic is entirely threshold-based and time-based; there is no MongoDB or database in smart_traffic.py.

### 5.6 Main Block

Creates `uploads` directory and runs `app.run(debug=True, threaded=True)` (no port specified, so default 5000). Again, this is a separate process from app.py and train.py; if the main app’s Smart Traffic page is served by app.py, the frontend would need to call this server’s URLs (e.g. different port or same machine) to Start/Stop/Upload and get status.

---

## 6. Training and Model (model.py and train.py training)

### 6.1 Dataset

The folder **Vehicle_Detection_Image_Dataset** contains a Roboflow-exported dataset for vehicle detection in YOLO format:

- **data.yaml** specifies: train images at `../train/images`, val at `../valid/images`, one class `Vehicle` (nc: 1, names: ['Vehicle']). Metadata includes roboflow workspace, project, version, and license (CC BY 4.0).
- The dataset has 626 images; preprocessing was resize to 640×640 (stretch); augmentation included 50% horizontal flip for a second version.

### 6.2 model.py

**model.py** is a short script that loads `YOLO('yolov8n.pt')` and calls `model.train(data='Vehicle_Detection_Image_Dataset/data.yaml', epochs=20, imgsz=416, batch=4, device='cpu', save=True, save_dir='runs/train/exp')`. So it trains the YOLOv8 nano backbone on the vehicle dataset and saves the run under `runs/train/exp`. The trained weights used by train.py are at `runs/train/exp/weights/best.pt`.

The same training configuration is reflected in **runs/train/exp/args.yaml** (task detect, 20 epochs, batch 4, imgsz 416, device cpu, data path, etc.).

---

## 7. Map Page and Dijkstra (templates/map.html)

The map page is titled “SMART TRAFFIC ROUTER · DIJKSTRA SHORTEST PATH”. It uses:

- **Leaflet** for the map.
- **Leaflet Routing Machine** to compute routes between two points (waypoints) and show alternatives.
- **Custom JavaScript** that:
  - Maintains a **routingControl** for the current route.
  - Defines **computeDijkstraWeight(routeCoords, totalDist)** which computes a “Dijkstra cost” based on distance (e.g. base = totalDist/1000 in km) and can add penalties for cameras, signals, incidents for display; the comment states that “Dijkstra cost is based on distance” for the shortest path.
  - Uses **aiRank** and other logic to evaluate routes.
  - Sorts routes by this **dijkstraCost** and treats the smallest as the “shortest path”.
  - Highlights the best route with a green border (“dijkstra-best”) and shows a suggestion text like “DIJKSTRA SHORTEST PATH: Route #X (X.XX km)” and “GREEN border = SHORTEST PATH (Dijkstra)”.
  - Can show dynamic signals, cameras, and incidents; the exact data source (e.g. from traffic_data or mock) depends on the rest of the template.

So the “Dijkstra” here is used in the sense of **choosing the route with the smallest computed cost** (distance-based with optional penalties) among the alternatives returned by the routing machine, not a full graph-based Dijkstra implementation on a custom graph.

---

## 8. Frontend Templates Overview

- **login.html** — Login form (and typically link to register); submits to `/api/login`, redirects to dashboard on success.
- **dashboard.html** — Sidebar navigation (Dashboard, Map, Smart Traffic, Reports, Analysis, Users, Settings, Logs), main content area with cards and Chart.js charts that consume `/api/traffic-data` and `/api/traffic-data/statistics` to show traffic overview and risk/congestion distribution.
- **map.html** — Leaflet map, routing control, Dijkstra-based route comparison and highlighting as above.
- **smart_traffic.html** — UI for the Smart Traffic system: upload vehicle/pedestrian videos, Start/Stop, and display status (and possibly frames). It may call the same origin or a different server for /start, /stop, /upload, /status depending on how it’s configured.
- **reports.html** — Reports view; likely fetches traffic data from the same APIs.
- **analysis.html** — Model analysis: precision, recall, confusion matrix; may load images from `/images/...`.
- **users.html** — User list and management (GET/PUT/DELETE users).
- **settings.html** — User settings form (GET/PUT `/api/settings`).
- **logs.html** — Activity logs table; calls GET `/api/logs` (which reads `activity_logs` — a collection not initialized in app.py).
- **risk_analysis.html** — Risk analysis UI: upload video, Start/Stop/Reset, video display, and Socket.IO client listening for `frame_update`, `processing_started`, `processing_complete`, `processing_error`, `stats_update`, etc. Designed to work with a server that provides Socket.IO and the upload/start/stop/reset/stats events (i.e. train.py).

---

## 9. Data Flow Summary

- **Registration/Login**: Client → app.py → users, registration_logs, login_history; session cookie set.
- **Dashboard/Reports**: Client → app.py → traffic_data (and statistics aggregation); HTML/JS render charts and tables.
- **Risk Analysis (when using train.py)**: Client uploads video to train.py → saved under uploads; client emits start_processing → train.py runs process_video in a thread → each frame: YOLO + DeepSORT → risk per vehicle → every 30 frames write to traffic_data, every 100 frames update processing_sessions → Socket.IO frame_update to client; on end → complete_processing_session, processing_complete.
- **Map**: Client loads map.html; routing and Dijkstra cost are computed in the browser; any traffic layers would need to be fed from APIs (e.g. traffic_data or statistics) if implemented.
- **Smart Traffic**: If using smart_traffic.py, client uploads two videos and calls Start → three threads run (vehicle count, pedestrian count, control loop); status and frames are returned via /status. No database in this script.

---

## 10. Current Problems and Gaps (Technical)

- **app.py**: Duplicate `import socketio` and `from yaml import emit` can cause conflicts and should be fixed (remove yaml emit, keep one socketio import if needed).
- **smart_traffic.py**: `vehicle_video_path` and `pedestrian_video_path` are only set in `/upload`. They should be initialized at module level (e.g. `None`) to avoid NameError when Start is used without upload (or when using webcam 0).
- **activity_logs**: Referenced by `/api/logs` in app.py but the collection is never created or written to; logs page may be empty or raise an error.
- **Two apps on port 5000**: app.py and train.py both use port 5000. Only one can run at a time unless one is moved to another port or the risk analysis pipeline is merged into app.py.
- **Smart Traffic integration**: The main app serves smart_traffic.html but the Start/Stop/Upload/Status logic lives in smart_traffic.py. The frontend must either call smart_traffic.py (different port) or the same logic must be exposed from app.py (or a shared backend).
- **train.py session**: process_video uses Flask session to get user_id; when run as a standalone app, the user may have logged in via app.py on another port, so session might be empty (user_id then 'anonymous').

This detailed description covers the project structure, each major file, the database, the APIs, the video and risk pipeline, the Smart Traffic logic, the map/Dijkstra behavior, and known issues, in non-summary form.
