import os
import sys
from bson import ObjectId
from flask import Flask, jsonify, request, render_template, send_from_directory, session, redirect, url_for
from flask_cors import CORS
from dotenv import load_dotenv
from flask_socketio import emit, join_room,leave_room
from pymongo import MongoClient
from pymongo.errors import ConnectionFailure, ServerSelectionTimeoutError, DuplicateKeyError
from urllib.parse import quote_plus
from datetime import datetime, timedelta
import bcrypt
import re
import secrets
import traceback
import uuid
import socketio
import socketio

from yaml import emit

# Load environment variables
load_dotenv()
print("✅ Environment variables loaded")

# Initialize Flask app
app = Flask(__name__)
CORS(app, supports_credentials=True, origins=["http://localhost:5000", "http://127.0.0.1:5000"])
app.secret_key = os.getenv('SECRET_KEY', secrets.token_hex(32))
app.permanent_session_lifetime = timedelta(days=1)

# ============================================
# MONGODB CONNECTION WITH AUTO DATABASE CREATION
# ============================================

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
        db_name = 'traffic_analysis'  # Database name
        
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
            
            # This will automatically create the database when first data is inserted
            self._db = self._client[db_name]
            print(f"📁 Database 'traffic_analysis' ready (will be created when data is inserted)")
            
            # Initialize all collections
            self._initialize_collections()
            
            return True
            
        except Exception as e:
            print(f"❌ MongoDB connection failed: {e}")
            return False
    
    def _initialize_collections(self):
        """Create and initialize all collections"""
        try:
            # ============ 1. USERS COLLECTION ============
            # Stores user account information
            users_collection = self._db['users']
            
            # Create indexes
            try:
                users_collection.create_index("email", unique=True)
                users_collection.create_index("user_id", unique=True)
                print("📊 Created indexes for 'users' collection")
            except Exception as e:
                print(f"⚠️ Users collection indexes: {e}")
            
            # Add default admin if no users exist
            if users_collection.count_documents({}) == 0:
                default_password = "Admin@123"
                hashed = bcrypt.hashpw(default_password.encode('utf-8'), bcrypt.gensalt())
                
                default_admin = {
                    "user_id": str(uuid.uuid4()),
                    "name": "System Administrator",
                    "email": "admin@trafficanalysis.com",
                    "password": hashed,
                    "role": "admin",
                    "status": "active",
                    "email_verified": True,
                    "created_at": datetime.utcnow(),
                    "updated_at": datetime.utcnow(),
                    "last_login": None,
                    "login_count": 0,
                    "profile": {
                        "full_name": "System Administrator",
                        "avatar": None,
                        "phone": None,
                        "department": "IT"
                    },
                    "settings": {
                        "notifications": True,
                        "two_factor": False,
                        "theme": "dark"
                    }
                }
                
                users_collection.insert_one(default_admin)
                print("✅ Created 'users' collection with default admin")
                print(f"   👤 Admin: admin@trafficanalysis.com / Admin@123")
            
            # ============ 2. REGISTRATION_LOGS COLLECTION ============
            # Stores all registration attempts and history
            registration_logs = self._db['registration_logs']
            
            # Create indexes for logs
            try:
                registration_logs.create_index("email")
                registration_logs.create_index("timestamp")
                registration_logs.create_index("status")
                print("📊 Created indexes for 'registration_logs' collection")
            except Exception as e:
                print(f"⚠️ Registration logs indexes: {e}")
            
            # ============ 3. LOGIN_HISTORY COLLECTION ============
            # Stores user login history
            login_history = self._db['login_history']
            
            try:
                login_history.create_index("user_id")
                login_history.create_index("email")
                login_history.create_index("timestamp")
                print("📊 Created indexes for 'login_history' collection")
            except Exception as e:
                print(f"⚠️ Login history indexes: {e}")
            
            # ============ 4. TRAFFIC_DATA COLLECTION ============
            # Stores traffic analysis data
            traffic_data = self._db['traffic_data']
            
            try:
                traffic_data.create_index([("location", 1), ("timestamp", -1)])
                traffic_data.create_index("risk_level")
                traffic_data.create_index("timestamp")
                print("📊 Created indexes for 'traffic_data' collection")
            except Exception as e:
                print(f"⚠️ Traffic data indexes: {e}")
            
            # Add sample traffic data if collection is empty
            if traffic_data.count_documents({}) == 0:
                sample_data = [
                    {
                        "data_id": str(uuid.uuid4()),
                        "location": "Main Street Junction",
                        "vehicle_count": 120,
                        "risk_level": "high",
                        "risk_score": 85.5,
                        "congestion": "heavy",
                        "average_speed": 25.3,
                        "timestamp": datetime.utcnow(),
                        "weather": "clear",
                        "accident_reported": False,
                        "peak_hours": True,
                        "created_at": datetime.utcnow()
                    },
                    {
                        "data_id": str(uuid.uuid4()),
                        "location": "Highway 101 Exit 5",
                        "vehicle_count": 200,
                        "risk_level": "critical",
                        "risk_score": 95.2,
                        "congestion": "severe",
                        "average_speed": 15.8,
                        "timestamp": datetime.utcnow(),
                        "weather": "rainy",
                        "accident_reported": True,
                        "peak_hours": True,
                        "created_at": datetime.utcnow()
                    }
                ]
                
                traffic_data.insert_many(sample_data)
                print(f"✅ Added {len(sample_data)} sample records to 'traffic_data' collection")
            
            # ============ 5. PASSWORD_RESETS COLLECTION ============
            # Stores password reset requests
            password_resets = self._db['password_resets']
            
            try:
                password_resets.create_index("email")
                password_resets.create_index("token", unique=True)
                password_resets.create_index("expiry")
                print("📊 Created indexes for 'password_resets' collection")
            except Exception as e:
                print(f"⚠️ Password resets indexes: {e}")
            
            # Print collection summary
            print("\n" + "=" * 60)
            print("📊 DATABASE COLLECTIONS SUMMARY")
            print("=" * 60)
            print(f"   Database: traffic_analysis")
            collections = self._db.list_collection_names()
            for collection in collections:
                count = self._db[collection].count_documents({})
                print(f"   📁 {collection}: {count} documents")
            print("=" * 60)
            
        except Exception as e:
            print(f"⚠️ Error initializing collections: {e}")
            traceback.print_exc()
    
    @property
    def db(self):
        if self._db is None:
            self.connect()
        return self._db

# Initialize MongoDB
mongo_db = MongoDBConnection()
db = mongo_db.db

# ============================================
# HELPER FUNCTIONS
# ============================================

def validate_email(email):
    """Simple email validation"""
    if not email:
        return False
    return '@' in email and '.' in email and len(email) > 5

def validate_password(password):
    """Password validation - 6+ characters"""
    errors = []
    if len(password) < 6:
        errors.append("Password must be at least 6 characters")
    return len(errors) == 0, errors

def log_registration_attempt(email, status, details=None):
    """Log registration attempts to registration_logs collection"""
    try:
        logs_collection = db['registration_logs']
        log_entry = {
            "log_id": str(uuid.uuid4()),
            "email": email,
            "status": status,
            "details": details,
            "timestamp": datetime.utcnow(),
            "ip_address": request.remote_addr if request else None,
            "user_agent": request.user_agent.string if request and hasattr(request, 'user_agent') else None
        }
        logs_collection.insert_one(log_entry)
    except Exception as e:
        print(f"⚠️ Failed to log registration attempt: {e}")

def log_login_attempt(user_id, email, status, details=None):
    """Log login attempts to login_history collection"""
    try:
        history_collection = db['login_history']
        log_entry = {
            "login_id": str(uuid.uuid4()),
            "user_id": user_id,
            "email": email,
            "status": status,
            "details": details,
            "timestamp": datetime.utcnow(),
            "ip_address": request.remote_addr if request else None,
            "user_agent": request.user_agent.string if request and hasattr(request, 'user_agent') else None
        }
        history_collection.insert_one(log_entry)
    except Exception as e:
        print(f"⚠️ Failed to log login attempt: {e}")

# ============================================
# ROUTES
# ============================================

@app.route('/')
def index():
    """Serve login page"""
    session.clear()
    return render_template('login.html')

@app.route('/dashboard')
def dashboard():
    """Protected dashboard"""
    if 'user_id' not in session:
        print("❌ Unauthorized access to dashboard")
        return redirect(url_for('index'))
    
    try:
        users_collection = db['users']
        from bson.objectid import ObjectId
        
        user = users_collection.find_one(
            {'_id': ObjectId(session['user_id'])},
            {'password': 0}
        )
        
        if user:
            user['_id'] = str(user['_id'])
            if 'created_at' in user:
                user['created_at'] = user['created_at'].isoformat()
            if 'last_login' in user and user['last_login']:
                user['last_login'] = user['last_login'].isoformat()
            
            return render_template('dashboard.html', user=user)
        else:
            session.clear()
            return redirect(url_for('index'))
            
    except Exception as e:
        print(f"❌ Dashboard error: {e}")
        session.clear()
        return redirect(url_for('index'))

# ============ REGISTER - Stores in USERS collection and logs to REGISTRATION_LOGS ============
@app.route('/api/register', methods=['POST'])
def register():
    """Register new user - Stores in USERS collection, logs in REGISTRATION_LOGS"""
    print("\n" + "=" * 60)
    print("🔵 REGISTRATION ATTEMPT")
    print("=" * 60)
    
    if db is None:
        return jsonify({'success': False, 'message': 'Database not connected'}), 503
    
    try:
        # Get request data
        data = request.json
        print(f"📦 Received data: {data}")
        
        if not data:
            return jsonify({'success': False, 'message': 'No data received'}), 400
        
        # Extract fields
        name = data.get('name', '').strip()
        email = data.get('email', '').strip().lower()
        password = data.get('password', '')
        
        print(f"👤 Name: '{name}'")
        print(f"📧 Email: '{email}'")
        print(f"🔑 Password length: {len(password)}")
        
        # Validate inputs
        if not name or len(name) < 2:
            return jsonify({'success': False, 'message': 'Name must be at least 2 characters'}), 400
        
        if not email or not validate_email(email):
            return jsonify({'success': False, 'message': 'Please enter a valid email address'}), 400
        
        if not password or len(password) < 6:
            return jsonify({'success': False, 'message': 'Password must be at least 6 characters'}), 400
        
        # Check if user exists in USERS collection
        users_collection = db['users']
        existing_user = users_collection.find_one({'email': email})
        
        if existing_user:
            print(f"❌ Email already registered: {email}")
            log_registration_attempt(email, 'failed', 'Email already exists')
            return jsonify({'success': False, 'message': 'This email is already registered'}), 400
        
        # Hash password
        hashed_password = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt())
        
        # Create user document for USERS collection
        user_id = str(uuid.uuid4())
        new_user = {
            'user_id': user_id,
            'name': name,
            'email': email,
            'password': hashed_password,
            'role': 'user',
            'status': 'active',
            'email_verified': False,
            'created_at': datetime.utcnow(),
            'updated_at': datetime.utcnow(),
            'last_login': None,
            'login_count': 0,
            'profile': {
                'full_name': name,
                'avatar': None,
                'phone': None,
                'joined_date': datetime.utcnow().strftime('%Y-%m-%d')
            },
            'settings': {
                'notifications': True,
                'two_factor': False,
                'theme': 'dark'
            }
        }
        
        # Insert into USERS collection
        result = users_collection.insert_one(new_user)
        print(f"✅ User inserted into 'users' collection with ID: {result.inserted_id}")
        
        # Log successful registration in REGISTRATION_LOGS collection
        log_registration_attempt(email, 'success', f'User {name} registered successfully')
        
        print("=" * 60)
        print("✅ REGISTRATION SUCCESSFUL!")
        print("=" * 60)
        
        return jsonify({
            'success': True,
            'message': 'Registration successful! Please login.',
            'user_id': user_id
        }), 201
        
    except DuplicateKeyError:
        log_registration_attempt(email, 'failed', 'Duplicate key error')
        return jsonify({'success': False, 'message': 'This email is already registered'}), 400
    except Exception as e:
        print(f"❌ Registration error: {e}")
        traceback.print_exc()
        log_registration_attempt(email, 'failed', str(e))
        return jsonify({'success': False, 'message': 'Registration failed'}), 500

# ============ LOGIN - Checks USERS collection, logs to LOGIN_HISTORY ============
@app.route('/api/login', methods=['POST'])
def login():
    """Login user - Checks USERS collection, logs to LOGIN_HISTORY"""
    print("\n" + "=" * 60)
    print("🔵 LOGIN ATTEMPT")
    print("=" * 60)
    
    if db is None:
        return jsonify({'success': False, 'message': 'Database not connected'}), 503
    
    try:
        data = request.json
        email = data.get('email', '').strip().lower()
        password = data.get('password', '')
        
        print(f"📧 Email: {email}")
        
        if not email or not password:
            return jsonify({'success': False, 'message': 'Email and password required'}), 400
        
        # Find user in USERS collection
        users_collection = db['users']
        user = users_collection.find_one({'email': email})
        
        if not user:
            print(f"❌ User not found: {email}")
            log_login_attempt(None, email, 'failed', 'User not found')
            return jsonify({'success': False, 'message': 'Invalid email or password'}), 401
        
        # Verify password
        if bcrypt.checkpw(password.encode('utf-8'), user['password']):
            # Update user stats in USERS collection
            users_collection.update_one(
                {'_id': user['_id']},
                {
                    '$set': {
                        'last_login': datetime.utcnow(),
                        'updated_at': datetime.utcnow()
                    },
                    '$inc': {'login_count': 1}
                }
            )
            
            # Log successful login in LOGIN_HISTORY collection
            log_login_attempt(
                user.get('user_id', str(user['_id'])),
                email,
                'success',
                f"User {user['name']} logged in"
            )
            
            # Set session
            session.permanent = True
            session['user_id'] = str(user['_id'])
            session['user_email'] = user['email']
            session['user_name'] = user['name']
            session['user_role'] = user.get('role', 'user')
            session['user_id_str'] = user.get('user_id', str(user['_id']))
            
            print(f"✅ Login successful: {email}")
            print(f"   Name: {user['name']}")
            print(f"   Role: {user.get('role', 'user')}")
            
            return jsonify({
                'success': True,
                'message': 'Login successful',
                'redirect': url_for('dashboard'),
                'user': {
                    'name': user['name'],
                    'email': user['email'],
                    'role': user.get('role', 'user')
                }
            })
        else:
            print(f"❌ Invalid password for: {email}")
            log_login_attempt(user.get('user_id', str(user['_id'])), email, 'failed', 'Invalid password')
            return jsonify({'success': False, 'message': 'Invalid email or password'}), 401
            
    except Exception as e:
        print(f"❌ Login error: {e}")
        traceback.print_exc()
        log_login_attempt(None, email, 'failed', str(e))
        return jsonify({'success': False, 'message': 'Login failed'}), 500

# ============ FORGOT PASSWORD - Stores in PASSWORD_RESETS collection ============
@app.route('/api/forgot-password', methods=['POST'])
def forgot_password():
    """Handle forgot password - Stores reset tokens in PASSWORD_RESETS collection"""
    if db is None:
        return jsonify({'success': False, 'message': 'Database not connected'}), 503
    
    try:
        data = request.json
        email = data.get('email', '').strip().lower()
        
        if not email:
            return jsonify({'success': False, 'message': 'Email required'}), 400
        
        # Check if user exists in USERS collection
        users_collection = db['users']
        user = users_collection.find_one({'email': email})
        
        if user:
            # Generate reset token
            reset_token = secrets.token_urlsafe(32)
            reset_expiry = datetime.utcnow() + timedelta(hours=24)
            
            # Store in PASSWORD_RESETS collection
            resets_collection = db['password_resets']
            resets_collection.insert_one({
                "reset_id": str(uuid.uuid4()),
                "user_id": user.get('user_id', str(user['_id'])),
                "email": email,
                "token": reset_token,
                "expiry": reset_expiry,
                "used": False,
                "created_at": datetime.utcnow(),
                "ip_address": request.remote_addr if request else None
            })
            
            print(f"📧 Password reset token stored in 'password_resets' collection for: {email}")
            print(f"   Token: {reset_token}")
            print(f"   Expires: {reset_expiry}")
        
        return jsonify({
            'success': True,
            'message': 'If your email is registered, you will receive a password reset link'
        })
        
    except Exception as e:
        print(f"❌ Forgot password error: {e}")
        return jsonify({'success': False, 'message': 'Request failed'}), 500

# ============ RESET PASSWORD - Updates USERS collection, removes from PASSWORD_RESETS ============
@app.route('/api/reset-password', methods=['POST'])
def reset_password():
    """Reset password with token - Updates USERS collection"""
    if db is None:
        return jsonify({'success': False, 'message': 'Database not connected'}), 503
    
    try:
        data = request.json
        email = data.get('email', '').strip().lower()
        token = data.get('token', '')
        new_password = data.get('password', '')
        
        if not email or not token or not new_password:
            return jsonify({'success': False, 'message': 'All fields are required'}), 400
        
        # Check token in PASSWORD_RESETS collection
        resets_collection = db['password_resets']
        reset_record = resets_collection.find_one({
            'email': email,
            'token': token,
            'expiry': {'$gt': datetime.utcnow()},
            'used': False
        })
        
        if not reset_record:
            return jsonify({'success': False, 'message': 'Invalid or expired reset token'}), 400
        
        # Find user in USERS collection
        users_collection = db['users']
        user = users_collection.find_one({'email': email})
        
        if not user:
            return jsonify({'success': False, 'message': 'User not found'}), 404
        
        # Hash new password
        hashed_password = bcrypt.hashpw(new_password.encode('utf-8'), bcrypt.gensalt())
        
        # Update password in USERS collection
        users_collection.update_one(
            {'_id': user['_id']},
            {
                '$set': {
                    'password': hashed_password,
                    'updated_at': datetime.utcnow()
                }
            }
        )
        
        # Mark token as used in PASSWORD_RESETS collection
        resets_collection.update_one(
            {'_id': reset_record['_id']},
            {'$set': {'used': True, 'used_at': datetime.utcnow()}}
        )
        
        print(f"✅ Password reset successful for: {email}")
        
        return jsonify({
            'success': True,
            'message': 'Password reset successful! Please login.'
        })
        
    except Exception as e:
        print(f"❌ Reset password error: {e}")
        return jsonify({'success': False, 'message': 'Password reset failed'}), 500

# ============ LOGOUT ============
@app.route('/api/logout', methods=['POST'])
def logout():
    """Logout user"""
    email = session.get('user_email', 'Unknown')
    session.clear()
    print(f"👋 Logout successful: {email}")
    return jsonify({'success': True, 'message': 'Logged out successfully'})

# ============ AUTH STATUS ============
@app.route('/api/auth/status')
def auth_status():
    """Check authentication status"""
    if 'user_id' in session:
        return jsonify({
            'authenticated': True,
            'user': {
                'email': session.get('user_email'),
                'name': session.get('user_name'),
                'role': session.get('user_role')
            }
        })
    else:
        return jsonify({
            'authenticated': False,
            'user': None
        })

# ============ USER PROFILE ============
@app.route('/api/users/profile', methods=['GET'])
def get_profile():
    """Get user profile from USERS collection"""
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Not authenticated'}), 401
    
    try:
        users_collection = db['users']
        from bson.objectid import ObjectId
        
        user = users_collection.find_one(
            {'_id': ObjectId(session['user_id'])},
            {'password': 0}
        )
        
        if user:
            user['_id'] = str(user['_id'])
            if 'created_at' in user:
                user['created_at'] = user['created_at'].isoformat()
            if 'last_login' in user and user['last_login']:
                user['last_login'] = user['last_login'].isoformat()
            
            return jsonify({'success': True, 'user': user})
        else:
            return jsonify({'success': False, 'message': 'User not found'}), 404
            
    except Exception as e:
        print(f"❌ Profile error: {e}")
        return jsonify({'success': False, 'message': 'Failed to get profile'}), 500

# ============ TRAFFIC DATA ============
@app.route('/api/traffic-data', methods=['GET'])
def get_traffic_data():
    """Get traffic data from TRAFFIC_DATA collection"""
    if db is None:
        return jsonify({'error': 'Database not connected'}), 503
    
    try:
        limit = int(request.args.get('limit', 100))
        risk_level = request.args.get('risk_level')
        
        query = {}
        if risk_level:
            query['risk_level'] = risk_level
        
        data = list(db['traffic_data'].find(query, {'_id': 0})
                   .limit(limit).sort('timestamp', -1))
        
        return jsonify({
            'success': True,
            'count': len(data),
            'data': data
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# ============ DEBUG - VIEW ALL COLLECTIONS ============
@app.route('/api/debug/collections', methods=['GET'])
def debug_collections():
    """View all collections and their counts"""
    if db is None:
        return jsonify({'error': 'Database not connected'}), 503
    
    try:
        collections = db.list_collection_names()
        result = {
            'database': 'traffic_analysis',
            'collections': {}
        }
        
        for collection in collections:
            count = db[collection].count_documents({})
            result['collections'][collection] = {
                'count': count
            }
            
            # Get sample document (without sensitive data)
            if count > 0:
                if collection == 'users':
                    sample = db[collection].find_one({}, {'password': 0, '_id': 0})
                else:
                    sample = db[collection].find_one({}, {'_id': 0})
                result['collections'][collection]['sample'] = sample
        
        return jsonify(result)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# ============ DEBUG - VIEW REGISTRATION LOGS ============
@app.route('/api/debug/registration-logs', methods=['GET'])
def debug_registration_logs():
    """View registration logs"""
    if db is None:
        return jsonify({'error': 'Database not connected'}), 503
    
    try:
        logs = list(db['registration_logs'].find({}, {'_id': 0})
                   .sort('timestamp', -1).limit(20))
        
        for log in logs:
            if 'timestamp' in log:
                log['timestamp'] = log['timestamp'].isoformat()
        
        return jsonify({
            'success': True,
            'count': len(logs),
            'logs': logs
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# ============ TEST ENDPOINT ============
@app.route('/api/test', methods=['GET'])
def test():
    """Test if API is working"""
    return jsonify({
        'success': True,
        'message': 'API is working!',
        'db_connected': db is not None,
        'database': 'traffic_analysis',
        'timestamp': datetime.utcnow().isoformat()
    })
@app.route('/loading')
def loading():
    """Show loading animation before redirecting to login"""
    return render_template('loading.html')

# ==================== MAP PAGE ====================
# ==================== ALL YOUR EXISTING ROUTES ====================
# (your existing /, /dashboard, /api/register, /api/login, etc.)

# ==================== MAP PAGE ROUTE - ADD THIS ====================
@app.route('/map')
def map_page():
    """Render traffic map page"""
    if 'user_id' not in session:
        return redirect(url_for('index'))
    return render_template('map.html', user=session.get('user_name'))
@app.route('/smart_traffic')
def smart_traffic():
    """Render Smart Traffic Signal System page"""
    if 'user_id' not in session:
        return redirect(url_for('index'))
    return render_template('smart_traffic.html', user=session.get('user_name'))
@app.route('/reports')
def reports_page():
    """Render reports page"""
    if 'user_id' not in session:
        return redirect(url_for('index'))
    return render_template('reports.html', user=session.get('user_name'))
# ==================== ADD THIS MISSING ENDPOINT ====================
@app.route('/api/traffic-data/all', methods=['GET'])
def get_all_traffic_data():
    """Get all traffic data from traffic_data collection"""
    if db is None:
        return jsonify({'error': 'Database not connected'}), 503
    
    try:
        # Get query parameters
        limit = int(request.args.get('limit', 100))
        risk_level = request.args.get('risk_level')
        
        # Get collection
        traffic_collection = db['traffic_data']
        
        # Build query
        query = {}
        if risk_level and risk_level != 'all':
            query['risk_level'] = risk_level
        
        # Fetch data from MongoDB
        data = list(traffic_collection.find(
            query,
            {'_id': 0}  # Exclude MongoDB _id
        ).sort('timestamp', -1).limit(limit))
        
        print(f"✅ /api/traffic-data/all - Returning {len(data)} records")
        
        return jsonify({
            'success': True,
            'count': len(data),
            'data': data
        })
        
    except Exception as e:
        print(f"❌ Error in /api/traffic-data/all: {str(e)}")
        return jsonify({'error': str(e)}), 500
    # ==================== FIXED STATISTICS ENDPOINT ====================
@app.route('/api/traffic-data/statistics', methods=['GET'])
def get_traffic_statistics():
    """Get comprehensive statistics from traffic_data collection"""
    if db is None:
        return jsonify({'error': 'Database not connected'}), 503
    
    try:
        traffic_collection = db['traffic_data']
        
        # Overall statistics
        total_records = traffic_collection.count_documents({})
        
        # Calculate average vehicle count
        pipeline_avg = [
            {
                '$group': {
                    '_id': None,
                    'avg_vehicle_count': {'$avg': '$vehicle_count'},
                    'avg_speed': {'$avg': '$average_speed'},
                    'avg_risk_score': {'$avg': '$risk_score'}
                }
            }
        ]
        avg_result = list(traffic_collection.aggregate(pipeline_avg))
        avg_vehicle_count = avg_result[0]['avg_vehicle_count'] if avg_result else 0
        avg_speed = avg_result[0]['avg_speed'] if avg_result else 0
        
        # Risk level distribution
        risk_pipeline = [
            {
                '$group': {
                    '_id': '$risk_level',
                    'count': {'$sum': 1},
                    'avg_vehicle_count': {'$avg': '$vehicle_count'},
                    'avg_risk_score': {'$avg': '$risk_score'},
                    'avg_speed': {'$avg': '$average_speed'}
                }
            }
        ]
        risk_stats = list(traffic_collection.aggregate(risk_pipeline))
        
        # Congestion distribution
        congestion_pipeline = [
            {
                '$group': {
                    '_id': '$congestion',
                    'count': {'$sum': 1}
                }
            }
        ]
        congestion_stats = list(traffic_collection.aggregate(congestion_pipeline))
        
        # Critical count for badge
        critical_count = 0
        for item in risk_stats:
            if item['_id'] == 'critical':
                critical_count = item['count']
                break
        
        return jsonify({
            'success': True,
            'statistics': {
                'total_records': total_records,
                'avg_vehicle_count': round(avg_vehicle_count, 1) if avg_vehicle_count else 0,
                'avg_speed': round(avg_speed, 1) if avg_speed else 0,
                'critical_count': critical_count,
                'risk_distribution': risk_stats,
                'congestion_distribution': congestion_stats
            }
        })
        
    except Exception as e:
        print(f"❌ Error in statistics endpoint: {str(e)}")
        return jsonify({'error': str(e)}), 500
    # Add these to your app.py:

@app.route('/api/users', methods=['GET'])
def get_users():
    """Get all users"""
    if 'user_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401
    users_collection = db['users']
    users = list(users_collection.find({}, {'password': 0, '_id': 0}))
    return jsonify({'success': True, 'users': users})

@app.route('/api/users/<user_id>', methods=['GET', 'PUT', 'DELETE'])
def manage_user(user_id):
    """Get, update or delete specific user"""
    if 'user_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401
    users_collection = db['users']
    
    if request.method == 'GET':
        user = users_collection.find_one({'user_id': user_id}, {'password': 0, '_id': 0})
        return jsonify({'success': True, 'user': user})
    
    elif request.method == 'PUT':
        data = request.json
        users_collection.update_one(
            {'user_id': user_id},
            {'$set': {
                'name': data['name'],
                'email': data['email'],
                'role': data['role'],
                'status': data['status'],
                'updated_at': datetime.utcnow()
            }}
        )
        return jsonify({'success': True, 'message': 'User updated successfully'})
    
    elif request.method == 'DELETE':
        users_collection.delete_one({'user_id': user_id})
        return jsonify({'success': True, 'message': 'User deleted successfully'})
    # ==================== USER MANAGEMENT PAGE ====================
@app.route('/users')
def users_page():
    """Render user management page"""
    if 'user_id' not in session:
        return redirect(url_for('index'))
    return render_template('users.html', user=session.get('user_name'))
# Add these to your app.py for full functionality:

@app.route('/settings')
def settings_page():
    """Render settings page"""
    if 'user_id' not in session:
        return redirect(url_for('index'))
    return render_template('settings.html', user=session.get('user_name'))

@app.route('/api/settings', methods=['GET', 'PUT'])
def user_settings():
    """Get or update user settings"""
    if 'user_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401
    
    users_collection = db['users']
    
    if request.method == 'GET':
        user = users_collection.find_one({'_id': ObjectId(session['user_id'])}, {'settings': 1})
        return jsonify({'success': True, 'settings': user.get('settings', {})})
    
    elif request.method == 'PUT':
        settings = request.json
        users_collection.update_one(
            {'_id': ObjectId(session['user_id'])},
            {'$set': {'settings': settings}}
        )
        return jsonify({'success': True, 'message': 'Settings updated'})
    # Add these to your app.py:
@app.route('/analysis')
def analysis_page():
    """Render model analysis page with precision, recall, confusion matrix"""
    if 'user_id' not in session:
        return redirect(url_for('index'))
    return render_template('analysis.html', user=session.get('user_name'))

@app.route('/logs')
def logs_page():
    """Render activity logs page"""
    if 'user_id' not in session:
        return redirect(url_for('index'))
    return render_template('logs.html', user=session.get('user_name'))

@app.route('/api/logs', methods=['GET'])
def get_logs():
    """Get activity logs"""
    if 'user_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401
    
    try:
        logs_collection = db['activity_logs']
        limit = int(request.args.get('limit', 100))
        
        logs = list(logs_collection.find({}, {'_id': 0})
                   .sort('timestamp', -1).limit(limit))
        
        return jsonify({'success': True, 'logs': logs})
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    
@app.route('/images/<filename>')
def serve_analysis_image(filename):
    """Serve images from the images folder"""
    return send_from_directory('images', filename)
    
# ==================== ANALYSIS PAGE ROUTE ====================


# ============================================
# MAIN
# ============================================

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
    
    print("\n" + "=" * 60)
    print("🚦 TRAFFIC RISK ANALYSIS SYSTEM")
    print("=" * 60)
    
    if db is not None:
        print("📡 MongoDB Atlas: CONNECTED ✓")
        print(f"   Database: traffic_analysis")
        
        # List all collections
        try:
            collections = db.list_collection_names()
            print(f"\n📊 COLLECTIONS:")
            for collection in collections:
                count = db[collection].count_documents({})
                print(f"   📁 {collection}: {count} documents")
        except Exception as e:
            print(f"   ⚠️ Could not list collections: {e}")
    
    print(f"\n🚀 Server: http://localhost:5000")
    print("=" * 60)
    print("\n📝 DEFAULT ADMIN LOGIN:")
    print("   Email: admin@trafficanalysis.com")
    print("   Password: Admin@123")
    print("=" * 60)
    print("\n📌 COLLECTIONS:")
    print("   1. users              - User accounts")
    print("   2. registration_logs  - Registration attempts")
    print("   3. login_history      - Login history")
    print("   4. traffic_data       - Traffic analysis data")
    print("   5. password_resets    - Password reset tokens")
    print("=" * 60)
    print("\n🔍 DEBUG ENDPOINTS:")
    print("   GET /api/debug/collections      - View all collections")
    print("   GET /api/debug/registration-logs - View registration logs")
    print("=" * 60)
    
    
    # Run app
    app.run(host='localhost', port=5000, debug=True)