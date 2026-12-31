"""Vietnamese text and WAV preparation independent of video structure."""

import audioop
import re
import wave

RATE = 48000


def spoken(text):
    text = re.sub(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", r"ngày \1 tháng \2 năm \3", text)
    text = re.sub(r"(\d)%", r"\1 phần trăm", text)
    names = {"AI": "ây ai", "API": "ây pi ai", "CPU": "xi pi iu", "GPU": "gi pi iu", "YouTube": "diu túp"}
    return re.sub(r"\b(AI|API|CPU|GPU|YouTube)\b", lambda m: names[m[0]], text).strip()


def normalize(source, target):
    with wave.open(str(source), "rb") as src:
        if (src.getnchannels(), src.getsampwidth(), src.getframerate()) != (1, 2, RATE):
            raise ValueError("Invalid format")
        data = src.readframes(src.getnframes())
        if len(data) != 2 * src.getnframes() or not audioop.rms(data, 2):
            raise ValueError("Invalid samples")
    factor = min(3277 / audioop.rms(data, 2), 30000 / audioop.max(data, 2), 4)
    with wave.open(str(target), "wb") as dst:
        dst.setparams((1, 2, RATE, 0, "NONE", ""))
        dst.writeframes(audioop.mul(data, 2, factor))
