from tools.setup_vision import MODEL, setup

BASE = "https://huggingface.co/sentence-transformers/clip-ViT-B-32-multilingual-v1/resolve/58edf8cada9e398793dca955574a48cbb7f18be2/"
FILES = {
    "tokenizer.json": (1961847, "5b4e1a8171c81dfd666ae40265b9530c6e0b3d53923fe8ac493dcc84229adf81"),
    "2_Dense/model.safetensors": (
        1572984,
        "d12568dc7300970a4d3dbb49068ad16cd89b99840b74b026f8e48071e9414f74",
    ),
    "onnx/model_quint8_avx2.onnx": (
        135377779,
        "fbc8fbeaa5237d96bd1bf430057c70d34de8334a463e933a5faa305f6caeed9c",
    ),
}
if __name__ == "__main__":
    setup(MODEL / "multilingual", FILES, BASE)
