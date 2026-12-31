"""Optional offline sentence encoder. Only this explicit command downloads weights."""

from tools.setup_vision import ROOT, setup

MODEL = ROOT / "data/models/story-minilm"
BASE = "https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2/resolve/e8f8c211226b894fcb81acc59f3b34ba3efd5f42/"
FILES = {
    "tokenizer.json": (9081518, "2c3387be76557bd40970cec13153b3bbf80407865484b209e655e5e4729076b8"),
    "onnx/model_quint8_avx2.onnx": (
        118453870,
        "98a01d88b7de996cdea58c32ca71208c09968d143798814b2ea09d3439dc334f",
    ),
}

if __name__ == "__main__":
    setup(MODEL, FILES, BASE)
