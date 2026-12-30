"""Run in .venv-align only. No model downloads or transcript output."""

import audioop
import hashlib
import json
import sys
import wave
from pathlib import Path

import numpy as np
import torch
import whisper
from whisper.timing import find_alignment


def measure(model, tokenizer, audio, words):
    pieces = [tokenizer.encode(" " + w) for w in words]
    tokens = sum(pieces, [])
    if not tokens or len(tokens) > 400 or not 1600 <= len(audio) <= 400000 or np.max(np.abs(audio)) < 0.005:
        return None
    mel = whisper.log_mel_spectrogram(whisper.pad_or_trim(audio))
    spans = find_alignment(model, tokenizer, tokens, mel, len(audio) // 160)
    times = [round(s.start * 100) for s in spans for _ in s.tokens]
    if len(times) != len(tokens):
        return None
    offsets = np.cumsum([0] + [len(p) for p in pieces[:-1]])
    score = float(np.mean([s.probability for s in spans]))
    if not np.isfinite(score):
        return None
    return [[times[i] for i in offsets], round(score, 4)]


def main(model_path, audio):
    with Path(model_path).open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != whisper._MODELS["base"].split("/")[-2]:
            raise ValueError("model checksum")
    torch.set_num_threads(3)
    model = whisper.load_model(model_path, device="cpu").eval()
    model.set_alignment_heads(whisper._ALIGNMENT_HEADS["base"])
    tokenizer = whisper.tokenizer.get_tokenizer(True, language="vi", task="transcribe")
    results = []
    with wave.open(audio, "rb") as src, torch.no_grad():
        if (src.getnchannels(), src.getsampwidth()) != (1, 2):
            raise ValueError("PCM mono required")
        rate = src.getframerate()
        for start, end, words in json.load(sys.stdin.buffer):
            src.setpos(min(src.getnframes(), round(rate * start / 100)))
            data = src.readframes(round(rate * (end - start) / 100))
            raw, _ = audioop.ratecv(data, 2, 1, rate, 16000, None)
            samples = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768
            results.append(measure(model, tokenizer, samples, words))
    print(json.dumps(results))


if __name__ == "__main__":
    main(*sys.argv[1:])
