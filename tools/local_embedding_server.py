"""本地 BGE-M3 ONNX 向量服务（OpenAI 兼容 /v1/embeddings）。

用途：在外部 Embedding API 额度不可用时，为平台提供稳定的本地 1024 维向量能力。
模型文件来自 ModelScope 的 BAAI/bge-m3 onnx 目录（model.onnx + model.onnx_data + tokenizer.json）。

启动：
    python tools/local_embedding_server.py --model-dir E:/韩锦超/models/bge-m3 --port 8099

接口：
    POST /v1/embeddings  {"model":"bge-m3","input":"..." | ["...", ...]}
    GET  /health
    GET  /v1/models
"""

from __future__ import annotations

import argparse
import json
import logging
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

LOGGER = logging.getLogger("local-embedding")

_SESSION: ort.InferenceSession | None = None
_TOKENIZER: Tokenizer | None = None
_LOCK = threading.Lock()
_MAX_LENGTH = 8192
_BATCH_SIZE = 32
_DIM = 1024
_OUTPUT_NAME = "sentence_embedding"
_POOLING = "sentence"
_INPUT_NAMES: list[str] = ["input_ids", "attention_mask"]


def load_model(model_dir: Path, threads: int) -> None:
    global _SESSION, _TOKENIZER, _DIM, _OUTPUT_NAME, _POOLING, _INPUT_NAMES, _MAX_LENGTH
    so = ort.SessionOptions()
    so.intra_op_num_threads = max(1, threads)
    so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    # 降低常驻内存：关闭内存 arena 与内存模式，避免在宿主内存紧张时被 OOM 杀掉
    so.enable_cpu_mem_arena = False
    so.enable_mem_pattern = False
    model_path = model_dir / "model_int8.onnx"
    if not model_path.exists():
        model_path = model_dir / "model.onnx"
    _SESSION = ort.InferenceSession(
        str(model_path), so, providers=["CPUExecutionProvider"]
    )
    _TOKENIZER = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
    cfg_path = model_dir / "config.json"
    if cfg_path.exists():
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            _MAX_LENGTH = min(8192, int(cfg.get("max_position_embeddings", 512)))
        except Exception:  # noqa: BLE001
            _MAX_LENGTH = 512
    _INPUT_NAMES = [i.name for i in _SESSION.get_inputs()]
    output_names = [o.name for o in _SESSION.get_outputs()]
    if "sentence_embedding" in output_names:
        _OUTPUT_NAME, _POOLING = "sentence_embedding", "sentence"
    else:
        _OUTPUT_NAME, _POOLING = "last_hidden_state", "cls"
    _DIM = int(_SESSION.get_outputs()[output_names.index(_OUTPUT_NAME)].shape[-1])
    LOGGER.info(
        "model loaded: %s (threads=%s, dim=%s, output=%s, pooling=%s)",
        model_dir,
        threads,
        _DIM,
        _OUTPUT_NAME,
        _POOLING,
    )


def _encode_one(text: str) -> list[int]:
    enc = _TOKENIZER.encode(text)
    ids = enc.ids[:_MAX_LENGTH]
    mask = enc.attention_mask[:_MAX_LENGTH]
    if not ids:
        ids, mask = [0], [1]
    return ids, mask


def embed_texts(texts: list[str]) -> list[list[float]]:
    assert _SESSION is not None and _TOKENIZER is not None
    out: list[list[float]] = []
    for start in range(0, len(texts), _BATCH_SIZE):
        chunk = texts[start : start + _BATCH_SIZE]
        encoded = [_encode_one(t) for t in chunk]
        max_len = max(len(ids) for ids, _ in encoded)
        arrays: dict[str, np.ndarray] = {}
        for name in _INPUT_NAMES:
            arrays[name] = np.zeros((len(encoded), max_len), dtype=np.int64)
        for i, (ids, mask) in enumerate(encoded):
            if "input_ids" in arrays:
                arrays["input_ids"][i, : len(ids)] = ids
            if "attention_mask" in arrays:
                arrays["attention_mask"][i, : len(mask)] = mask
            if "token_type_ids" in arrays:
                arrays["token_type_ids"][i, : len(ids)] = 0
        with _LOCK:
            vectors = _SESSION.run([_OUTPUT_NAME], arrays)[0]
        if vectors.ndim == 3:
            vectors = vectors[:, 0, :]  # CLS pooling
        for vec in vectors:
            vec = vec.astype(np.float32)
            norm = float(np.linalg.norm(vec))
            out.append((vec / norm if norm > 0 else vec).tolist())
    return out


class Handler(BaseHTTPRequestHandler):
    server_version = "LocalBgeM3/1.0"

    def _send(self, code: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self) -> bytes:
        """读取请求体，兼容 OpenAI SDK 大批量请求使用的 chunked 编码。"""
        if (self.headers.get("Transfer-Encoding") or "").lower() == "chunked":
            chunks: list[bytes] = []
            while True:
                line = self.rfile.readline().strip()
                if not line:
                    break
                size = int(line.split(b";", 1)[0], 16)
                if size == 0:
                    self.rfile.readline()
                    break
                chunks.append(self.rfile.read(size))
                self.rfile.read(2)
            return b"".join(chunks)
        length = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(length) if length else b""

    def do_GET(self) -> None:  # noqa: N802
        if self.path.rstrip("/") in ("/health", "/healthz"):
            self._send(200, {"status": "ok", "model": "bge-m3", "dim": _DIM})
            return
        if self.path.rstrip("/") in ("/v1/models", "/models"):
            self._send(200, {"object": "list", "data": [{"id": "bge-m3", "object": "model"}]})
            return
        self._send(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        started = time.time()
        path = self.path.rstrip("/")
        if path not in ("/v1/embeddings", "/embeddings", "/rerank"):
            self._send(404, {"error": "not found"})
            return
        try:
            payload = json.loads(self._read_body() or b"{}")
            if path == "/rerank":
                self._handle_rerank(payload, started)
                return
            raw = payload.get("input", "")
            texts = [raw] if isinstance(raw, str) else list(raw)
            if not texts:
                self._send(400, {"error": "input is empty"})
                return
            vectors = embed_texts([str(t) for t in texts])
            data = [
                {"object": "embedding", "index": i, "embedding": vec}
                for i, vec in enumerate(vectors)
            ]
            self._send(
                200,
                {
                    "object": "list",
                    "data": data,
                    "model": payload.get("model", "bge-m3"),
                    "usage": {"prompt_tokens": len(texts), "total_tokens": len(texts)},
                },
            )
            LOGGER.info(
                "embedded %s texts in %.0f ms", len(texts), (time.time() - started) * 1000
            )
        except Exception as exc:  # noqa: BLE001
            LOGGER.exception("embedding failed")
            self._send(500, {"error": str(exc)})

    def _handle_rerank(self, payload: dict, started: float) -> None:
        """双编码器精排：query 与文档分别向量化后按余弦相似度排序。

        与交叉编码器相比精度略低，但复用同一 BGE-M3 模型、无需额外模型文件，
        在无外部 rerank API 时提供可用的精排能力。
        """
        query = str(payload.get("query", ""))
        documents = [str(d) for d in payload.get("documents", [])]
        if not documents:
            self._send(200, {"results": []})
            return
        vectors = embed_texts([query] + documents)
        q = np.asarray(vectors[0], dtype=np.float32)
        scores = []
        for i, vec in enumerate(vectors[1:]):
            scores.append({"index": i, "relevance_score": float(np.dot(q, np.asarray(vec, dtype=np.float32)))})
        scores.sort(key=lambda x: x["relevance_score"], reverse=True)
        top_n = payload.get("top_n")
        if isinstance(top_n, int) and top_n > 0:
            scores = scores[:top_n]
        self._send(200, {"results": scores})
        LOGGER.info(
            "reranked %s docs in %.0f ms", len(documents), (time.time() - started) * 1000
        )

    def log_message(self, fmt: str, *args) -> None:  # 静默默认访问日志
        return


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model-dir", default="E:/韩锦超/models/bge-m3")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8099)
    parser.add_argument("--threads", type=int, default=8)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--max-length", type=int, default=8192)
    parser.add_argument("--log", default="server.log")
    args = parser.parse_args()

    global _BATCH_SIZE, _MAX_LENGTH
    _BATCH_SIZE = args.batch_size
    _MAX_LENGTH = args.max_length

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.FileHandler(args.log, encoding="utf-8"), logging.StreamHandler()],
    )
    load_model(Path(args.model_dir), args.threads)
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    LOGGER.info("listening on http://%s:%s", args.host, args.port)
    server.serve_forever()


if __name__ == "__main__":
    main()
