"""CPU-only subprocess. Input is a JSON header followed by 224x224 RGB frames."""

import json
import sys
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer


def predict(folder, queries, pixels):
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 3
    opts.inter_op_num_threads = 1

    def session(name):
        return ort.InferenceSession(
            str(folder / f"{name}_model_quantized.onnx"), opts, providers=["CPUExecutionProvider"]
        )

    def unit(x):
        return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-9)

    aesthetic = isinstance(queries, dict) and queries.get("aesthetic")
    hints = queries.get("hints") if isinstance(queries, dict) else None
    if isinstance(queries, dict):
        base = folder if queries.get("mode") == "idea_similarity" else folder / "multilingual"
        tokenizer = Tokenizer.from_file(str(base / "tokenizer.json"))
        tokenizer.enable_truncation(max_length=128)
        tokenizer.enable_padding()
        if queries.get("mode") == "idea_similarity" and queries.get("encoder") == "nli":
            pairs = queries["pairs"]
            if len(pairs) > 128:
                raise ValueError("Too many pairs")
            model = ort.InferenceSession(
                str(base / "model_quantized.onnx"), opts, providers=["CPUExecutionProvider"]
            )
            result = []
            for start in range(0, len(pairs), 8):
                tokens = tokenizer.encode_batch([tuple(p) for p in pairs[start : start + 8]])
                mask = np.asarray([t.attention_mask for t in tokens], dtype=np.int64)
                data = dict(
                    input_ids=np.asarray([t.ids for t in tokens], dtype=np.int64), attention_mask=mask
                )
                if any(inp.name == "token_type_ids" for inp in model.get_inputs()):
                    data["token_type_ids"] = np.asarray([t.type_ids for t in tokens], dtype=np.int64)
                logits = model.run(None, data)[0]
                exp = np.exp(logits - logits.max(axis=1, keepdims=True))
                result.extend((exp / exp.sum(axis=1, keepdims=True)).tolist())
            return result
        tokens = tokenizer.encode_batch(queries["narration"])
        mask = np.asarray([t.attention_mask for t in tokens], dtype=np.int64)
        model = ort.InferenceSession(
            str(base / "model_quint8_avx2.onnx"),
            opts,
            providers=["CPUExecutionProvider"],
        )
        inputs = dict(input_ids=np.asarray([t.ids for t in tokens], dtype=np.int64), attention_mask=mask)
        if any(inp.name == "token_type_ids" for inp in model.get_inputs()):
            inputs["token_type_ids"] = np.zeros_like(mask)
        hidden = model.run(None, inputs)[0]
        pooled = (hidden * mask[:, :, None]).sum(1) / mask.sum(1, keepdims=True)
        if queries.get("mode") == "idea_similarity":
            vectors = unit(pooled)
            return (vectors @ vectors.T).tolist()
        # Pinned safetensors contains a single bias-free 768 -> 512 projection.
        data = (base / "model.safetensors").read_bytes()
        offset = 8 + int.from_bytes(data[:8], "little")
        weight = np.frombuffer(data, dtype="<f4", offset=offset).reshape(512, 768)
        words = unit(pooled @ weight.T)
        del model
        if queries.get("mode") == "claim_similarity":
            split = queries["split"]
            return (words[:split] @ words[split:].T).tolist()
        if queries.get("mode") == "text_similarity":
            return (words[1:] @ words[0]).tolist()
    if hints or not isinstance(queries, dict):
        tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        tokenizer.enable_truncation(max_length=77)
        tokenizer.enable_padding(pad_id=49407, pad_token="<|endoftext|>")
        tokens = tokenizer.encode_batch(["a photo of " + q for q in (hints or queries)])
        text = session("text")
        arrays = dict(input_ids=[t.ids for t in tokens], attention_mask=[t.attention_mask for t in tokens])
        english = unit(
            text.run(
                ["text_embeds"],
                {i.name: np.asarray(arrays[i.name], dtype=np.int64) for i in text.get_inputs()},
            )[0]
        )
        words = np.concatenate([words, english]) if hints else english
    images = session("vision")
    batch = np.frombuffer(pixels, dtype=np.uint8).reshape(-1, 224, 224, 3).astype(np.float32) / 255
    batch -= np.array([0.48145466, 0.4578275, 0.40821073], dtype=np.float32)
    batch /= np.array([0.26862954, 0.26130258, 0.27577711], dtype=np.float32)
    features = []
    for i in range(0, len(batch), 3):
        x = batch[i : i + 3].transpose(0, 3, 1, 2).copy()
        features.append(images.run(["image_embeds"], {"pixel_values": x})[0])
    embeddings = unit(np.concatenate(features))
    output = (words @ embeddings.T).tolist()
    if aesthetic:
        from zipfile import ZipFile

        # Never deserialize the pickle in a PyTorch checkpoint.
        with ZipFile(folder / "sa_0_4_vit_b_32_linear.pth") as archive:
            weights = np.frombuffer(archive.read("archive/data/0"), dtype="<f4").reshape(512)
            bias = np.frombuffer(archive.read("archive/data/1"), dtype="<f4").item()
        output.append((embeddings @ weights + bias).tolist())
    return output


if __name__ == "__main__":
    queries = json.loads(sys.stdin.buffer.readline())
    pixels = sys.stdin.buffer.read()
    print(json.dumps(predict(Path(sys.argv[1]), queries, pixels), allow_nan=False))
