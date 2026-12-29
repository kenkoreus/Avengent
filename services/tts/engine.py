import os
import shutil
import subprocess
import sysconfig
import wave
from pathlib import Path

from dotenv import dotenv_values

from core.config import ENV_FILE, ROOT

DEFAULT_MODEL = ROOT / "data/models/vi_VN-vais1000-medium.onnx"


def resolve_piper():
    configured = os.getenv("PIPER_PATH")
    if configured is None:
        configured = dotenv_values(ENV_FILE).get("PIPER_PATH")
    if configured and configured.strip():
        path = ROOT / Path(configured.strip()).expanduser()
        if not path.is_file():
            raise FileNotFoundError(f"Invalid PIPER_PATH: {path}")
        return str(path)

    name = "piper.exe" if os.name == "nt" else "piper"
    local = Path(sysconfig.get_path("scripts")) / name
    if local.is_file():
        return str(local)
    executable = shutil.which(name)
    if executable:
        return executable
    raise FileNotFoundError("Install piper-tts or set PIPER_PATH in .env")


def get_audio_duration(file_path):
    with wave.open(str(file_path), 'rb') as wf:
        frames = wf.getnframes()
        rate = wf.getframerate()
        return frames / float(rate)

def generate_audio(text, output_path, model_path=DEFAULT_MODEL):
    if not os.path.exists(model_path):
        raise FileNotFoundError(f"Model file not found at {model_path}")
        
    cmd = [
        resolve_piper(),
        "--model", model_path,
        "--output_file", output_path
    ]
    
    process = subprocess.run(
        cmd, input=text.encode("utf-8"), capture_output=True, timeout=120,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    if process.returncode:
        raise RuntimeError("Piper TTS failed")
        
    return output_path, get_audio_duration(output_path)

