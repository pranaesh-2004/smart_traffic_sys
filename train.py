import cv2
import numpy as np
from ultralytics import YOLO
from deep_sort_realtime.deepsort_tracker import DeepSort
from flask import Flask, Response, render_template, jsonify, request, session, redirect, url_for
from flask_socketio import SocketIO, emit
from flask_cors import CORS
from dotenv import load_dotenv
from pymongo import MongoClient
from pymongo.errors import ConnectionFailure, ServerSelectionTimeoutError, DuplicateKeyError
from urllib.parse import quote_plus
from datetime import datetime, timedelta
import bcrypt
import re
import secrets
import threading
import base64
import json
import os
import uuid

# ===================== Load Environment Variables =====================
load_dotenv()
print("✅ Environment variables loaded")
import sys
import types
sys.modules['symbol'] = types.ModuleType('symbol')

# ===================== Flask Setup =====================
app = Flask(__name__)
app.config['UPLOAD_FOLDER'] = 'uploads'
app.config['MAX_CONTENT_LENGTH'] = 500 * 1024 * 1024  # 500MB max file size
app.secret_key = os.getenv('SECRET_KEY', secrets.token_hex(32))
app.permanent_session_lifetime = timedelta(days=1)

CORS(app, supports_credentials=True, origins=["http://localhost:5000", "http://127.0.0.1:5000"])
socketio = SocketIO(app, cors_allowed_origins="*", max_http_buffer_size=10**7)

# Create upload folder if not exists
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# ===================== MongoDB Connection =====================
class MongoDBConnection:
    _instance = None
    _client = None
    _db = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance
    
    def connect(self):
        username = os.getenv('MONGO_USERNAME')
        password = os.getenv('MONGO_PASSWORD')
        db_name = 'traffic_analysis'  # Your database name
        
        if not username or not password:
            print("❌ MongoDB credentials not found in .env file")
            return False
        
        try:
            encoded_username = quote_plus(username)
            encoded_password = quote_plus(password)
            uri = f"mongodb+srv://{encoded_username}:{encoded_password}@cluster0.w97j9.mongodb.net/?retryWrites=true&w=majority"
            
            print(f"📡 Connecting to MongoDB Atlas...")
            
            self._client = MongoClient(
                uri,
                serverSelectionTimeoutMS=10000,
                connectTimeoutMS=10000,
                socketTimeoutMS=10000
            )
            
            self._client.admin.command('ping')
            print("✅ Connected to MongoDB Atlas successfully!")
            
            self._db = self._client[db_name]
            
            # Initialize collections
            self._initialize_collections()
            
            return True
            
        except Exception as e:
            print(f"❌ MongoDB connection failed: {e}")
            return False
    
    def _initialize_collections(self):
        """Create and initialize all collections"""
        try:
            # ============ USERS COLLECTION ============
            users_collection = self._db['users']
            try:
                users_collection.create_index("email", unique=True)
                print("📊 Created index for 'users' collection")
            except:
                pass
            
            # ============ TRAFFIC_DATA COLLECTION ============
            # This stores all traffic analysis data matching your schema
            traffic_collection = self._db['traffic_data']
            
            # Create indexes for faster queries
            try:
                traffic_collection.create_index("data_id", unique=True)
                traffic_collection.create_index("location")
                traffic_collection.create_index("risk_level")
                traffic_collection.create_index("timestamp")
                traffic_collection.create_index("session_id")
                print("📊 Created indexes for 'traffic_data' collection")
            except Exception as e:
                print(f"⚠️ Traffic data indexes: {e}")
            
            # ============ PROCESSING_SESSIONS COLLECTION ============
            sessions_collection = self._db['processing_sessions']
            try:
                sessions_collection.create_index("session_id", unique=True)
                sessions_collection.create_index("user_id")
                print("📊 Created indexes for 'processing_sessions' collection")
            except Exception as e:
                print(f"⚠️ Sessions indexes: {e}")
            
            print(f"\n📊 DATABASE READY: {self._db.name}")
            print(f"   Collections: users, traffic_data, processing_sessions")
            
        except Exception as e:
            print(f"⚠️ Error initializing collections: {e}")
    
    @property
    def db(self):
        if self._db is None:
            self.connect()
        return self._db

# Initialize MongoDB
mongo_db = MongoDBConnection()
db = mongo_db.db

# ===================== YOLO =====================
model = YOLO("runs/train/exp/weights/best.pt")
model.to("cpu")

# ===================== DeepSORT =====================
deepsort = DeepSort(
    max_age=30,
    n_init=2,
    embedder="mobilenet",
    max_iou_distance=0.7
)

# ===================== VEHICLE =====================
class Vehicle:
    def __init__(self, track_id, position):
        self.id = track_id
        self.position = position
        self.prev_position = position
        self.speed = 0
        self.risk_score = 0
        self.risk_level = "low"
        self.reasons = []
        self.history = []

    def update(self, new_position, fps):
        self.prev_position = self.position
        self.position = new_position
        self.speed = estimate_speed(self.prev_position, self.position, fps)
        self.risk_score = 0
        self.reasons = []
        self.history.append({
            'position': new_position,
            'time': datetime.now().strftime("%H:%M:%S"),
            'speed': self.speed
        })
        if len(self.history) > 50:
            self.history.pop(0)

    def to_dict(self):
        return {
            'id': self.id,
            'position': self.position,
            'speed': round(self.speed, 1),
            'risk_score': self.risk_score,
            'risk_level': self.risk_level,
            'reasons': self.reasons,
            'history': self.history[-10:]
        }

# ===================== SPEED =====================
def estimate_speed(prev_pos, curr_pos, fps):
    if fps == 0:
        return 0
    dist = np.linalg.norm(np.array(curr_pos) - np.array(prev_pos))
    return dist * fps

# ===================== LANE =====================
class LaneDetection:
    def detect_lanes(self, frame):
        h, w, _ = frame.shape
        self.left = int(w * 0.3)
        self.right = int(w * 0.7)
        self.width = w
        self.height = h
        
    def get_lane_info(self):
        return {
            'left': self.left,
            'right': self.right,
            'width': self.width,
            'height': self.height
        }
    
    def wrong_lane(self, vehicle):
        x, _ = vehicle.position
        return not (self.left <= x <= self.right)

# ===================== INTERSECTION =====================
class IntersectionArea:
    def __init__(self):
        self.x_range = (100, 300)
        self.y_range = (200, 400)
    
    def contains(self, vehicle):
        x, y = vehicle.position
        return self.x_range[0] <= x <= self.x_range[1] and self.y_range[0] <= y <= self.y_range[1]
    
    def get_info(self):
        return {
            'x1': self.x_range[0],
            'y1': self.y_range[0],
            'x2': self.x_range[1],
            'y2': self.y_range[1]
        }

# ===================== RISK =====================
def calculate_risk(vehicle, lanes, intersection, speed_limit):
    if vehicle.speed > speed_limit:
        vehicle.risk_score += 8
        vehicle.reasons.append("Overspeed")

    if lanes.wrong_lane(vehicle):
        vehicle.risk_score += 5
        vehicle.reasons.append("Wrong Lane")

    if intersection.contains(vehicle):
        vehicle.risk_score += 3
        vehicle.reasons.append("Intersection Zone")
    
    # Determine risk level
    if vehicle.risk_score >= 10:
        vehicle.risk_level = "critical"
    elif vehicle.risk_score >= 5:
        vehicle.risk_level = "high"
    elif vehicle.risk_score >= 3:
        vehicle.risk_level = "medium"
    else:
        vehicle.risk_level = "low"
    
    return vehicle.risk_score

# ===================== MONGODB STORAGE FUNCTIONS =====================
def store_traffic_data(video_name, frame_id, vehicle_count, avg_speed, 
                      risk_level, risk_score, congestion, weather="clear", 
                      accident_reported=False, peak_hours=False, location="Main Street Junction"):
    """Store traffic analysis data in traffic_data collection matching your schema"""
    try:
        traffic_collection = db['traffic_data']
        
        # Create document matching your exact schema
        traffic_doc = {
            'data_id': str(uuid.uuid4()),
            'location': location,
            'vehicle_count': vehicle_count,
            'risk_level': risk_level,
            'risk_score': round(risk_score, 1),
            'congestion': congestion,
            'average_speed': round(avg_speed, 1),
            'timestamp': datetime.utcnow(),
            'weather': weather,
            'accident_reported': accident_reported,
            'peak_hours': peak_hours,
            'created_at': datetime.utcnow(),
            'session_id': current_session_id,
            'video_name': video_name,
            'frame_id': frame_id
        }
        
        result = traffic_collection.insert_one(traffic_doc)
        print(f"✅ Stored traffic data in 'traffic_data' collection with ID: {result.inserted_id}")
        return str(result.inserted_id)
        
    except Exception as e:
        print(f"❌ Error storing traffic data: {e}")
        return None

def store_processing_session(user_id, video_filename):
    """Store video processing session information"""
    try:
        sessions_collection = db['processing_sessions']
        session_id = str(uuid.uuid4())
        
        session_data = {
            'session_id': session_id,
            'user_id': user_id if user_id else 'anonymous',
            'video_filename': video_filename,
            'start_time': datetime.utcnow(),
            'end_time': None,
            'status': 'processing',
            'total_frames': 0,
            'total_vehicles': 0,
            'avg_risk_score': 0,
            'max_risk_score': 0
        }
        
        sessions_collection.insert_one(session_data)
        return session_id
    except Exception as e:
        print(f"❌ Error storing session: {e}")
        return None

def update_processing_session(session_id, total_frames, total_vehicles, avg_risk, max_risk):
    """Update processing session progress"""
    try:
        sessions_collection = db['processing_sessions']
        sessions_collection.update_one(
            {'session_id': session_id},
            {'$set': {
                'total_frames': total_frames,
                'total_vehicles': total_vehicles,
                'avg_risk_score': round(avg_risk, 1),
                'max_risk_score': round(max_risk, 1)
            }}
        )
    except Exception as e:
        print(f"❌ Error updating session: {e}")

def complete_processing_session(session_id):
    """Mark processing session as completed"""
    try:
        sessions_collection = db['processing_sessions']
        sessions_collection.update_one(
            {'session_id': session_id},
            {'$set': {
                'end_time': datetime.utcnow(),
                'status': 'completed'
            }}
        )
        print(f"✅ Session {session_id} completed")
    except Exception as e:
        print(f"❌ Error completing session: {e}")

# ===================== GLOBAL VARIABLES =====================
vehicle_db = {}
lanes = LaneDetection()
intersection = IntersectionArea()
current_fps = 30
speed_limit = 60
is_processing = False
current_frame = None
current_video_path = None
video_filename = ""
current_session_id = None
current_user_id = None

# ===================== VIDEO PROCESSING =====================
def process_video(video_path):
    global vehicle_db, current_fps, is_processing, current_frame, lanes, intersection, video_filename, current_session_id
    
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        socketio.emit('processing_error', {'error': 'Could not open video file'})
        return
        
    current_fps = cap.get(cv2.CAP_PROP_FPS) or 30
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    
    # Get user_id from session
    user_id = session.get('user_id') if session else None
    if not user_id:
        user_id = 'anonymous'
    
    # Store processing session
    current_session_id = store_processing_session(user_id, video_filename)
    
    frame_id = 0
    is_processing = True
    total_risk_sum = 0
    max_risk = 0
    frame_count_for_storage = 0
    
    while cap.isOpened() and is_processing:
        ret, frame = cap.read()
        if not ret:
            break
        
        frame_id += 1
        frame_count_for_storage += 1
        
        # Detect lanes
        lanes.detect_lanes(frame)
        current_frame = frame.copy()
        
        # YOLO detection
        results = model.predict(frame, conf=0.4, verbose=False)
        boxes = results[0].boxes
        
        # Prepare detections for DeepSORT
        detections = []
        if boxes is not None:
            for box, conf in zip(
                boxes.xyxy.cpu().numpy(),
                boxes.conf.cpu().numpy()
            ):
                x1, y1, x2, y2 = map(int, box)
                detections.append(
                    ([x1, y1, x2 - x1, y2 - y1], float(conf), "vehicle")
                )
        
        # Update tracks
        tracks = deepsort.update_tracks(detections, frame=frame)
        
        # Process tracks
        vehicles_data = []
        vehicle_count = 0
        total_speed = 0
        high_risk_count = 0
        critical_count = 0
        
        for track in tracks:
            if not track.is_confirmed():
                continue
            
            vehicle_count += 1
            tid = track.track_id
            x1, y1, x2, y2 = map(int, track.to_ltrb())
            cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
            
            if tid not in vehicle_db:
                vehicle_db[tid] = Vehicle(tid, (cx, cy))
            else:
                vehicle_db[tid].update((cx, cy), current_fps)
            
            v = vehicle_db[tid]
            calculate_risk(v, lanes, intersection, speed_limit)
            total_speed += v.speed
            total_risk_sum += v.risk_score
            
            if v.risk_score > max_risk:
                max_risk = v.risk_score
            
            if v.risk_score >= 10:
                critical_count += 1
                high_risk_count += 1
            elif v.risk_score >= 5:
                high_risk_count += 1
            
            # Draw on frame
            cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
            
            # Risk color coding
            if v.risk_score >= 10:
                color = (0, 0, 255)  # Red - Critical risk
            elif v.risk_score >= 5:
                color = (0, 165, 255)  # Orange - High risk
            else:
                color = (0, 255, 0)  # Green - Low risk
            
            cv2.putText(
                frame,
                f"ID {v.id} | {v.risk_level}: {v.risk_score} | Speed: {v.speed:.1f}",
                (x1, y1 - 10),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                color,
                2
            )
            
            for i, r in enumerate(v.reasons):
                cv2.putText(
                    frame,
                    r,
                    (x1, y2 + 15 + i * 15),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.45,
                    (255, 0, 0),
                    1
                )
            
            vehicles_data.append(v.to_dict())
        
        # Draw lane lines
        cv2.line(frame, (lanes.left, 0), (lanes.left, lanes.height), (255, 0, 0), 2)
        cv2.line(frame, (lanes.right, 0), (lanes.right, lanes.height), (255, 0, 0), 2)
        
        # Draw intersection zone
        cv2.rectangle(frame, 
                     (intersection.x_range[0], intersection.y_range[0]),
                     (intersection.x_range[1], intersection.y_range[1]),
                     (0, 255, 255), 2)
        cv2.putText(frame, "Intersection Zone", 
                   (intersection.x_range[0], intersection.y_range[0] - 10),
                   cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 2)
        
        # Add video name on frame
        cv2.putText(frame, 
                   f"Video: {os.path.basename(video_filename)} | Session: {current_session_id[:8]}", 
                   (10, 30),
                   cv2.FONT_HERSHEY_SIMPLEX, 
                   0.6, 
                   (255, 255, 255), 
                   2)
        
        # Calculate average values
        avg_speed = total_speed / max(vehicle_count, 1)
        avg_risk = total_risk_sum / max(frame_id, 1)
        
        # Determine overall risk level for this frame
        if critical_count > 0:
            overall_risk = "critical"
            congestion = "severe"
        elif high_risk_count > 2:
            overall_risk = "high"
            congestion = "heavy"
        elif vehicle_count > 10:
            overall_risk = "medium"
            congestion = "moderate"
        else:
            overall_risk = "low"
            congestion = "light"
        
        # STORE DATA IN TRAFFIC_DATA COLLECTION (every 30 frames to avoid too many records)
        if frame_id % 30 == 0 and current_session_id:
            store_traffic_data(
                video_name=video_filename,
                frame_id=frame_id,
                vehicle_count=vehicle_count,
                avg_speed=avg_speed,
                risk_level=overall_risk,
                risk_score=avg_risk,
                congestion=congestion,
                weather="clear",
                accident_reported=False,
                peak_hours=frame_id > 100 and frame_id < 300,  # Example logic
                location=f"Intersection - Frame {frame_id}"
            )
        
        # Update session progress every 100 frames
        if frame_id % 100 == 0 and current_session_id:
            update_processing_session(
                current_session_id,
                frame_id,
                len(vehicle_db),
                avg_risk,
                max_risk
            )
        
        # Emit data via WebSocket
        _, buffer = cv2.imencode('.jpg', frame)
        frame_base64 = base64.b64encode(buffer).decode('utf-8')
        
        socketio.emit('frame_update', {
            'frame': frame_base64,
            'vehicles': vehicles_data,
            'lane_info': lanes.get_lane_info(),
            'intersection': intersection.get_info(),
            'timestamp': datetime.now().strftime("%H:%M:%S"),
            'frame_id': frame_id,
            'video_name': os.path.basename(video_filename),
            'session_id': current_session_id
        })
        
        # Small delay to control processing speed
        socketio.sleep(0.01)
    
    # Store final data for the last frame
    if current_session_id and vehicle_count > 0:
        store_traffic_data(
            video_name=video_filename,
            frame_id=frame_id,
            vehicle_count=vehicle_count,
            avg_speed=avg_speed,
            risk_level=overall_risk,
            risk_score=avg_risk,
            congestion=congestion,
            weather="clear",
            accident_reported=False,
            peak_hours=False,
            location=f"Intersection - Final Frame"
        )
    
    # Complete the session
    if current_session_id:
        complete_processing_session(current_session_id)
    
    cap.release()
    is_processing = False
    socketio.emit('processing_complete', {
        'message': 'Video processing completed!',
        'total_vehicles': len(vehicle_db),
        'session_id': current_session_id
    })

def generate_frames():
    global current_frame
    while True:
        if current_frame is not None:
            _, buffer = cv2.imencode('.jpg', current_frame)
            frame_bytes = buffer.tobytes()
            yield (b'--frame\r\n'
                   b'Content-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n')
        socketio.sleep(0.03)

# ===================== FLASK ROUTES =====================
@app.route('/')
def index():
    return render_template('risk_analysis.html')

@app.route('/video_feed')
def video_feed():
    return Response(generate_frames(), mimetype='multipart/x-mixed-replace; boundary=frame')

@app.route('/upload', methods=['POST'])
def upload_video():
    """Handle video file upload from user"""
    if 'video' not in request.files:
        return jsonify({'error': 'No video file provided'}), 400
    
    file = request.files['video']
    if file.filename == '':
        return jsonify({'error': 'No file selected'}), 400
    
    # Generate unique filename
    ext = file.filename.split('.')[-1]
    filename = f"{uuid.uuid4()}.{ext}"
    filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
    
    # Save file
    file.save(filepath)
    
    global current_video_path, video_filename
    current_video_path = filepath
    video_filename = file.filename
    
    return jsonify({
        'success': True,
        'filename': file.filename,
        'path': filepath,
        'message': 'Video uploaded successfully! Click Start to begin analysis.'
    })

@socketio.on('start_processing')
def handle_start(data):
    global speed_limit, is_processing, current_video_path, video_filename, current_session_id
    
    if not current_video_path:
        emit('processing_error', {'error': 'Please upload a video first'})
        return
    
    speed_limit = data.get('speed_limit', 60)
    
    if not is_processing:
        thread = threading.Thread(target=process_video, args=(current_video_path,))
        thread.daemon = True
        thread.start()
        emit('processing_started', {
            'status': 'success',
            'video_name': video_filename,
            'speed_limit': speed_limit
        })

@socketio.on('stop_processing')
def handle_stop():
    global is_processing
    is_processing = False
    emit('processing_stopped', {'status': 'success'})

@socketio.on('reset_processing')
def handle_reset():
    """Reset all data for new video"""
    global vehicle_db, is_processing, current_video_path, video_filename, current_session_id
    vehicle_db = {}
    is_processing = False
    current_video_path = None
    video_filename = ""
    current_session_id = None
    emit('reset_complete', {'status': 'success'})

@socketio.on('get_stats')
def handle_stats():
    stats = {
        'total_vehicles': len(vehicle_db),
        'active_vehicles': sum(1 for v in vehicle_db.values() if v.speed > 0),
        'high_risk': sum(1 for v in vehicle_db.values() if v.risk_score >= 10),
        'overspeed': sum(1 for v in vehicle_db.values() if 'Overspeed' in v.reasons),
        'wrong_lane': sum(1 for v in vehicle_db.values() if 'Wrong Lane' in v.reasons),
        'video_name': video_filename,
        'session_id': current_session_id
    }
    emit('stats_update', stats)

# ===================== API ROUTES TO FETCH TRAFFIC DATA =====================
# ==================== FIX: ADD MISSING TRAFFIC DATA ENDPOINT ====================
@app.route('/api/traffic-data/all', methods=['GET'])
def get_all_traffic_data():
    """Get all traffic data from traffic_data collection"""
    if db is None:
        return jsonify({'error': 'Database not connected'}), 503
    
    try:
        limit = int(request.args.get('limit', 100))
        risk_level = request.args.get('risk_level')
        
        traffic_collection = db['traffic_data']
        
        # Build query
        query = {}
        if risk_level and risk_level != 'all':
            query['risk_level'] = risk_level
        
        data = list(traffic_collection.find(
            query, 
            {'_id': 0}  # Exclude MongoDB _id
        ).sort('timestamp', -1).limit(limit))
        
        return jsonify({
            'success': True,
            'count': len(data),
            'data': data
        })
    except Exception as e:
        print(f"❌ Error in /api/traffic-data/all: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/traffic-data/by-risk/<risk_level>', methods=['GET'])
def get_traffic_data_by_risk(risk_level):
    """Get traffic data filtered by risk level"""
    if db is None:
        return jsonify({'error': 'Database not connected'}), 503
    
    try:
        limit = int(request.args.get('limit', 100))
        traffic_collection = db['traffic_data']
        
        data = list(traffic_collection.find(
            {'risk_level': risk_level},
            {'_id': 0}
        ).sort('timestamp', -1).limit(limit))
        
        return jsonify({
            'success': True,
            'count': len(data),
            'risk_level': risk_level,
            'data': data
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/traffic-data/by-location', methods=['GET'])
def get_traffic_data_by_location():
    """Get traffic data filtered by location"""
    if db is None:
        return jsonify({'error': 'Database not connected'}), 503
    
    try:
        location = request.args.get('location', '')
        limit = int(request.args.get('limit', 100))
        
        if not location:
            return jsonify({'error': 'Location parameter required'}), 400
        
        traffic_collection = db['traffic_data']
        
        data = list(traffic_collection.find(
            {'location': {'$regex': location, '$options': 'i'}},
            {'_id': 0}
        ).sort('timestamp', -1).limit(limit))
        
        return jsonify({
            'success': True,
            'count': len(data),
            'location': location,
            'data': data
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/traffic-data/by-session/<session_id>', methods=['GET'])
def get_traffic_data_by_session(session_id):
    """Get traffic data for a specific processing session"""
    if db is None:
        return jsonify({'error': 'Database not connected'}), 503
    
    try:
        traffic_collection = db['traffic_data']
        
        data = list(traffic_collection.find(
            {'session_id': session_id},
            {'_id': 0}
        ).sort('timestamp', -1))
        
        return jsonify({
            'success': True,
            'count': len(data),
            'session_id': session_id,
            'data': data
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/traffic-data/statistics', methods=['GET'])
def get_traffic_statistics():
    """Get comprehensive statistics from traffic_data collection"""
    if db is None:
        return jsonify({'error': 'Database not connected'}), 503
    
    try:
        traffic_collection = db['traffic_data']
        
        # Overall statistics
        total_records = traffic_collection.count_documents({})
        
        # Risk level distribution
        risk_pipeline = [
            {'$group': {
                '_id': '$risk_level',
                'count': {'$sum': 1},
                'avg_vehicle_count': {'$avg': '$vehicle_count'},
                'avg_risk_score': {'$avg': '$risk_score'},
                'avg_speed': {'$avg': '$average_speed'}
            }}
        ]
        risk_stats = list(traffic_collection.aggregate(risk_pipeline))
        
        # Congestion distribution
        congestion_pipeline = [
            {'$group': {
                '_id': '$congestion',
                'count': {'$sum': 1}
            }}
        ]
        congestion_stats = list(traffic_collection.aggregate(congestion_pipeline))
        
        # Top locations by vehicle count
        top_locations = list(traffic_collection.aggregate([
            {'$group': {
                '_id': '$location',
                'total_vehicles': {'$sum': '$vehicle_count'},
                'avg_risk': {'$avg': '$risk_score'},
                'count': {'$sum': 1}
            }},
            {'$sort': {'total_vehicles': -1}},
            {'$limit': 10}
        ]))
        
        # Time-based statistics (last 24 hours)
        last_24h = datetime.utcnow() - timedelta(hours=24)
        recent_count = traffic_collection.count_documents({
            'timestamp': {'$gte': last_24h}
        })
        
        return jsonify({
            'success': True,
            'statistics': {
                'total_records': total_records,
                'recent_24h': recent_count,
                'risk_distribution': risk_stats,
                'congestion_distribution': congestion_stats,
                'top_locations': top_locations
            }
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/traffic-data/sample', methods=['GET'])
def get_sample_data():
    """Get sample traffic data (for testing)"""
    if db is None:
        return jsonify({'error': 'Database not connected'}), 503
    
    try:
        # Your existing sample data
        sample_data = {
            'data_id': 'b64e9c6f-aff3-4600-a601-766a2fbbbd6e',
            'location': 'Main Street Junction',
            'vehicle_count': 120,
            'risk_level': 'high',
            'risk_score': 85.5,
            'congestion': 'heavy',
            'average_speed': 25.3,
            'timestamp': datetime.utcnow().isoformat(),
            'weather': 'clear',
            'accident_reported': False,
            'peak_hours': True,
            'created_at': datetime.utcnow().isoformat()
        }
        
        return jsonify({
            'success': True,
            'sample': sample_data
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# ===================== MAIN =====================
if __name__ == '__main__':
    # Install bcrypt if needed
    try:
        import bcrypt
    except ImportError:
        print("📦 Installing bcrypt...")
        os.system('pip install bcrypt')
        import bcrypt
    
    # Create templates folder
    if not os.path.exists('templates'):
        os.makedirs('templates')
        print("📁 Created templates folder")
    
    # Print status
    print("\n" + "=" * 60)
    print("🚦 TRAFFIC RISK ANALYSIS SYSTEM")
    print("=" * 60)
    
    if db is not None:
        print("📡 MongoDB Atlas: CONNECTED ✓")
        print(f"   Database: traffic_analysis")
        
        # Check collections
        collections = db.list_collection_names()
        for collection in collections:
            count = db[collection].count_documents({})
            print(f"   📁 {collection}: {count} documents")
    
    print(f"\n🚀 Server: http://localhost:5000")
    print("=" * 60)
    print("\n📊 TRAFFIC DATA COLLECTION:")
    print("   ✅ Your video processing data will be stored in 'traffic_data' collection")
    print("   ✅ Schema matches your existing document:")
    print("      - data_id, location, vehicle_count, risk_level, risk_score")
    print("      - congestion, average_speed, timestamp, weather")
    print("      - accident_reported, peak_hours, created_at")
    print("=" * 60)
    print("\n📡 API ENDPOINTS TO FETCH DATA:")
    print("   GET  /api/traffic-data/all          - Get all traffic data")
    print("   GET  /api/traffic-data/by-risk/<level> - Filter by risk level")
    print("   GET  /api/traffic-data/by-location  - Filter by location")
    print("   GET  /api/traffic-data/by-session/<id> - Filter by session")
    print("   GET  /api/traffic-data/statistics   - Get statistics")
    print("   GET  /api/traffic-data/sample       - Get sample data")
    print("=" * 60)
    
    socketio.run(app, debug=True, host='0.0.0.0', port=5000)