"""Manual local speech sample. Importing this module does not run inference."""

from services.tts.engine import generate_audio

if __name__ == "__main__":
    path, duration = generate_audio(
        "Xin chào, đây là giọng đọc tiếng Việt của AVENGENT.", "data/vieneu_demo.wav"
    )
    print(f"{path} ({duration:.2f}s)")
