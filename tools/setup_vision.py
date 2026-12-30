"""Explicit model installation. Runtime scoring never downloads files."""

import hashlib
import tempfile
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "data/models/clip-b32"
BASE = "https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/6b7c523703ae26e39be4b03774966f8571c7f523/"
FILES = {
    "tokenizer.json": (2224119, "f7f3b7af117d467b58374797691a6438d3e6b9e9cef800dfd5dced7f697a90cd"),
    "onnx/text_model_quantized.onnx": (
        64504507,
        "73baab855d406190da9faa498cfedf65f15cf309f4cc7385b7b032e6d08e5c3a",
    ),
    "onnx/vision_model_quantized.onnx": (
        89117001,
        "583fd1110a514667812fee7d684952aaf82a99b959760c8d7dca7e0ab9839299",
    ),
}


def valid(path, name, files=FILES):
    size, digest = files[name]
    if not path.is_file() or path.stat().st_size != size:
        return False
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() == digest


def setup(model=MODEL, files=FILES, base=BASE):
    model.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=model) as tmp:
        for name, (size, _) in files.items():
            target = model / Path(name).name
            if not valid(target, name, files):
                stage = Path(tmp) / target.name
                with urlopen(base + name, timeout=90) as src, stage.open("wb") as out:
                    while chunk := src.read(1024 * 1024):
                        if out.tell() + len(chunk) > size:
                            raise ValueError("Unexpected model size")
                        out.write(chunk)
                if not valid(stage, name, files):
                    raise ValueError("Invalid checksum")
                stage.replace(target)
            print(target.name, "OK", flush=True)


if __name__ == "__main__":
    try:
        setup()
    except Exception as exc:
        raise SystemExit("CLIP setup failed: " + type(exc).__name__) from None
