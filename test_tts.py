
from services.tts.engine import generate_audio
import os

text = "Xin chao, day la giong doc AI."
output_path = "data/output_test.wav"

try:
    generate_audio(text, output_path)
    if os.path.exists(output_path):
        print("SUCCESS")
    else:
        print("FAILED: File not created")
except Exception as e:
    print(f"FAILED: {e}")
