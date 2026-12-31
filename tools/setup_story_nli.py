"""Manual offline installation of the multilingual inference model."""

from tools.setup_vision import ROOT, setup

MODEL = ROOT / "data/models/story-nli"
BASE = "https://huggingface.co/Xenova/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7/resolve/0864ced79bf1ef851bfaf9dd9de0aa54d735d9d0/"
FILES = {
    "tokenizer.json": (16316151, "e23095eb61ba944c7be3a5d3e8ec19e37ce7ced0daa03550bde03e83c21b3f8a"),
    "onnx/model_quantized.onnx": (
        338679132,
        "ccb655bf617edf1d3b0ccdc5b4576a4322e28cee5ce9ab8cd21af4b1f13e6836",
    ),
}
if __name__ == "__main__":
    setup(MODEL, FILES, BASE)
