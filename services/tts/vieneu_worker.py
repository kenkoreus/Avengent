"""Run in the isolated VieNeu CPU environment."""

import sys


def main():
    try:
        from vieneu import Vieneu
    except Exception:
        return 10
    try:
        tts = Vieneu()
    except Exception:
        return 11
    try:
        text = sys.stdin.buffer.read().decode("utf-8")
        audio = tts.infer(text, voice=sys.argv[2]) if sys.argv[2] else tts.infer(text)
        tts.save(audio, sys.argv[1])
    except Exception:
        return 12
    return 0


if __name__ == "__main__":
    sys.exit(main())
