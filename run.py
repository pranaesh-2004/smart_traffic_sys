import torch
import numpy as np
import os
import soundfile as sf
import librosa
import base64
import io
import wave
from flask import Flask, render_template, request, jsonify
from transformers import Wav2Vec2Processor, Wav2Vec2ForSequenceClassification

# ==============================
# CONFIG
# ==============================
MODEL_PATH = "wav2vec2_siren_model.pth"
MODEL_NAME = "facebook/wav2vec2-base"

SAMPLE_RATE = 16000
MAX_DURATION = 5
DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")

CLASS_NAMES = ["ambulance", "firetruck", "traffic"]

# Initialize Flask app
app = Flask(__name__, static_folder='.', static_url_path='')

# ==============================
# LOAD MODEL + PROCESSOR
# ==============================
print("🚀 Loading Wav2Vec2 model...")

processor = Wav2Vec2Processor.from_pretrained(MODEL_NAME)

model = Wav2Vec2ForSequenceClassification.from_pretrained(
    MODEL_NAME,
    num_labels=len(CLASS_NAMES)
)

if os.path.exists(MODEL_PATH):
    model.load_state_dict(torch.load(MODEL_PATH, map_location=DEVICE))
    print("✅ Model loaded successfully!")
else:
    print("⚠️ Model file not found! Please train the model first.")

model.to(DEVICE)
model.eval()

# ==============================
# AUDIO PROCESSING FUNCTIONS
# ==============================
def load_audio_bytes(audio_bytes, target_sr=16000):
    """Load audio from bytes"""
    try:
        # Try to read from bytes
        with io.BytesIO(audio_bytes) as audio_io:
            signal, sr = sf.read(audio_io)
        
        if len(signal.shape) > 1:
            signal = np.mean(signal, axis=1)
    except Exception:
        # Fallback to librosa
        with io.BytesIO(audio_bytes) as audio_io:
            signal, sr = librosa.load(audio_io, sr=None, mono=True)
    
    if sr != target_sr:
        signal = librosa.resample(signal, orig_sr=sr, target_sr=target_sr)
        sr = target_sr
    
    return signal, sr

def preprocess_audio_from_bytes(audio_bytes):
    """Preprocess audio bytes for model input"""
    try:
        signal, sr = load_audio_bytes(audio_bytes, SAMPLE_RATE)
    except Exception as e:
        print(f"❌ Error loading audio: {e}")
        return None
    
    # Normalize
    max_val = np.max(np.abs(signal))
    if max_val > 0:
        signal = signal / max_val
    
    # Fix length
    max_length = SAMPLE_RATE * MAX_DURATION
    
    if len(signal) > max_length:
        signal = signal[:max_length]
    else:
        pad_length = max_length - len(signal)
        signal = np.pad(signal, (0, pad_length))
    
    # Convert to model input
    inputs = processor(
        signal,
        sampling_rate=SAMPLE_RATE,
        return_tensors="pt",
        padding=True,
        return_attention_mask=True
    )
    
    return {
        "input_values": inputs["input_values"].to(DEVICE),
        "attention_mask": inputs["attention_mask"].to(DEVICE)
    }

def predict_audio_bytes(audio_bytes):
    """Predict from audio bytes"""
    inputs = preprocess_audio_from_bytes(audio_bytes)
    
    if inputs is None:
        return "Error", 0.0
    
    with torch.no_grad():
        outputs = model(
            input_values=inputs["input_values"],
            attention_mask=inputs["attention_mask"]
        )
        
        probabilities = torch.softmax(outputs.logits, dim=1)
        predicted = torch.argmax(probabilities, dim=1)
    
    predicted_class = CLASS_NAMES[predicted.item()]
    confidence = probabilities[0][predicted.item()].item()
    
    # Get all class probabilities
    all_probs = probabilities[0].cpu().numpy()
    all_probs_dict = {CLASS_NAMES[i]: float(all_probs[i]) for i in range(len(CLASS_NAMES))}
    
    return predicted_class, confidence, all_probs_dict

# ==============================
# FLASK ROUTES
# ==============================
@app.route('/')


def index():
    """Serve the HTML interface"""
    return render_template('siren.html')



@app.route('/predict', methods=['POST'])
def predict():
    """Handle prediction requests"""
    if 'audio' not in request.files:
        return jsonify({'error': 'No audio file provided'}), 400
    
    audio_file = request.files['audio']
    audio_bytes = audio_file.read()
    
    try:
        predicted_class, confidence, all_probs = predict_audio_bytes(audio_bytes)
        
        # Traffic control logic
        is_emergency = predicted_class in ["ambulance", "firetruck"]
        traffic_signal = "green" if is_emergency else "red"
        message = "🚨 EMERGENCY VEHICLE DETECTED! Give way!" if is_emergency else "✅ Normal Traffic - Proceed with caution"
        
        return jsonify({
            'success': True,
            'predicted_class': predicted_class,
            'confidence': confidence,
            'is_emergency': is_emergency,
            'traffic_signal': traffic_signal,
            'message': message,
            'all_probabilities': all_probs
        })
    
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/health')
def health():
    """Health check endpoint"""
    return jsonify({'status': 'healthy', 'model_loaded': os.path.exists(MODEL_PATH)})

# ==============================
# MAIN
# ==============================
if __name__ == '__main__':
    print(f"\n🌐 Starting web server...")
    print(f"📱 Open http://localhost:5000 in your browser")
    print(f"🎯 Press Ctrl+C to stop the server\n")
    app.run(host='0.0.0.0', port=5001, debug=True)