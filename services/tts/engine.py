import subprocess
import os
import wave
from pathlib import Path

# Cập nhật đường dẫn model tiếng Việt
DEFAULT_MODEL = "data/models/vi_VN-vais1000-medium.onnx"
PIPER_PATH = "D:/ThinhNQ/Avengent/.venv/Scripts/piper.exe"

def get_audio_duration(file_path):
    with wave.open(file_path, 'rb') as wf:
        frames = wf.getnframes()
        rate = wf.getframerate()
        return frames / float(rate)

def generate_audio(text, output_path, model_path=DEFAULT_MODEL):
    if not os.path.exists(model_path):
        raise FileNotFoundError(f"Model file not found at {model_path}")
        
    # Gọi piper-tts bằng đường dẫn tuyệt đối
    cmd = [
        PIPER_PATH,
        "--model", model_path,
        "--output_file", output_path
    ]
    
    # Gửi text qua stdin để piper xử lý
    process = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    stdout, stderr = process.communicate(input=text.encode('utf-8'))
    
    if process.returncode != 0:
        raise RuntimeError(f"Piper TTS failed: {stderr.decode('utf-8')}")
        
    return output_path, get_audio_duration(output_path)

