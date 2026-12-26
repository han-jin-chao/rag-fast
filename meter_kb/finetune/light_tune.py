"""纯 numpy 轻量训练：TF-IDF 字符 n-gram + softmax 回归。

用途不是替代 LLM，而是用可跑的模型验证「同一份 SFT 数据确实能提升工具选择准确率」：
- baseline：零样本规则路由（问题与工具描述的字符 n-gram Jaccard 相似度取最大）；
- tuned：在训练集上拟合的 TF-IDF + softmax 回归（手写前向 / 反向 + 小批量 SGD）。

全流程固定随机种子，同一份数据跑两次指标完全一致。
"""

from __future__ import annotations

import math
import re
import time
from collections import Counter

import numpy as np

from .collect import extract_args
from .evaluate import score
from .schema import ToolSpec, load_tool_specs

_NON_WORD_RE = re.compile(r"[\W_]+", re.UNICODE)


def _normalize(text: str) -> str:
    """小写 + 去掉标点与空白，保留中文 / 字母 / 数字。"""
    return _NON_WORD_RE.sub("", (text or "").lower())


def char_ngrams(text: str, n: tuple[int, ...] = (2, 3)) -> Counter:
    """字符 n-gram 计数（默认 2-gram + 3-gram）。"""
    normalized = _normalize(text)
    counts: Counter[str] = Counter()
    if not normalized:
        return counts
    for size in n:
        if len(normalized) < size:
            counts[normalized] += 1
            continue
        for index in range(len(normalized) - size + 1):
            counts[normalized[index : index + size]] += 1
    return counts


def build_vectorizer(
    texts: list[str], max_features: int = 20000
) -> tuple[dict[str, int], dict[str, float]]:
    """在训练文本上统计词表与 IDF，返回 (vocab, idf)。

    只保留文档频率 >= 2 的 n-gram（去掉一次性噪声），再按频率截断到 max_features。
    """
    counters = [char_ngrams(text) for text in texts]
    document_frequency: Counter[str] = Counter()
    for counter in counters:
        for gram in counter:
            document_frequency[gram] += 1

    kept = {gram: freq for gram, freq in document_frequency.items() if freq >= 2}
    if len(kept) < 10:
        kept = dict(document_frequency)
    ranked = sorted(kept.items(), key=lambda item: (-item[1], item[0]))[:max_features]

    vocab = {gram: index for index, (gram, _) in enumerate(ranked)}
    total = len(texts)
    idf = {
        gram: math.log((1.0 + total) / (1.0 + freq)) + 1.0 for gram, freq in ranked
    }
    return vocab, idf


class Vectorizer:
    """把文本转成 L2 归一化的 TF-IDF 向量。"""

    def __init__(self, vocab: dict[str, int], idf: dict[str, float]):
        self.vocab = vocab
        self.idf = idf

    def transform(self, texts: list[str]) -> np.ndarray:
        """返回 (len(texts), len(vocab)) 的 float32 矩阵，每行 L2 归一化。"""
        matrix = np.zeros((len(texts), len(self.vocab)), dtype=np.float32)
        for row, text in enumerate(texts):
            for gram, count in char_ngrams(text).items():
                index = self.vocab.get(gram)
                if index is not None:
                    matrix[row, index] = (1.0 + math.log(count)) * self.idf[gram]
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return matrix / norms


class SoftmaxRegressor:
    """手写 softmax 回归：前向 + 反向 + 小批量 SGD。"""

    def __init__(
        self,
        lr: float = 0.5,
        epochs: int = 300,
        l2: float = 1e-4,
        seed: int = 42,
        batch_size: int = 32,
    ):
        self.lr = lr
        self.epochs = epochs
        self.l2 = l2
        self.seed = seed
        self.batch_size = batch_size
        self.classes_: np.ndarray | None = None
        self.weights_: np.ndarray | None = None
        self.bias_: np.ndarray | None = None

    def fit(self, X: np.ndarray, y: np.ndarray) -> "SoftmaxRegressor":
        """训练。X 为 (n, d) 特征矩阵，y 为 0..k-1 的类别下标。"""
        rng = np.random.default_rng(self.seed)
        n_samples, n_features = X.shape
        classes = np.unique(y)
        self.classes_ = classes
        n_classes = len(classes)
        class_map = {int(value): index for index, value in enumerate(classes)}
        targets = np.zeros((n_samples, n_classes), dtype=np.float32)
        targets[np.arange(n_samples), [class_map[int(v)] for v in y]] = 1.0

        self.weights_ = np.zeros((n_features, n_classes), dtype=np.float32)
        self.bias_ = np.zeros(n_classes, dtype=np.float32)

        for _ in range(self.epochs):
            order = rng.permutation(n_samples)
            for start in range(0, n_samples, self.batch_size):
                batch = order[start : start + self.batch_size]
                x_batch = X[batch]
                y_batch = targets[batch]
                logits = x_batch @ self.weights_ + self.bias_
                logits -= logits.max(axis=1, keepdims=True)
                probs = np.exp(logits)
                probs /= probs.sum(axis=1, keepdims=True)
                grad = (probs - y_batch) / len(batch)
                self.weights_ -= self.lr * (x_batch.T @ grad + self.l2 * self.weights_)
                self.bias_ -= self.lr * grad.sum(axis=0)
        return self

    def predict(self, X: np.ndarray) -> np.ndarray:
        """返回类别下标（对应 fit 时出现的类别，按升序）。"""
        if self.weights_ is None or self.bias_ is None or self.classes_ is None:
            raise RuntimeError("SoftmaxRegressor 尚未训练")
        return self.classes_[np.argmax(X @ self.weights_ + self.bias_, axis=1)]


def rule_baseline_predict(questions: list[str], specs: list[ToolSpec]) -> list[str]:
    """零样本规则路由：问题与工具描述（名称 + 说明书 + 参数名）的 Jaccard 取最大。"""
    tool_texts = [
        f"{spec.name} {spec.description} {' '.join(spec.params)}" for spec in specs
    ]
    tool_grams = [set(char_ngrams(text)) for text in tool_texts]

    predictions: list[str] = []
    for question in questions:
        grams = set(char_ngrams(question))
        best_index = 0
        best_score = -1.0
        for index, candidate in enumerate(tool_grams):
            union = len(grams | candidate)
            similarity = len(grams & candidate) / union if union else 0.0
            if similarity > best_score:
                best_score = similarity
                best_index = index
        predictions.append(specs[best_index].name)
    return predictions


def _to_golds(samples: list[dict]) -> list[dict]:
    """把样本转成评测器需要的标注格式。"""
    return [
        {
            "id": sample.get("id", ""),
            "question": sample.get("question", ""),
            "expected_tool": (sample.get("tools") or [""])[0],
            "expected_args": sample.get("args") or {},
        }
        for sample in samples
    ]


def _to_preds(golds: list[dict], tools: list[str]) -> list[dict]:
    """把路由结果转成预测格式，参数由共用抽取器从问题里抽。"""
    return [
        {"id": gold["id"], "tool": tool, "args": extract_args(tool, gold["question"])}
        for gold, tool in zip(golds, tools)
    ]


def train_and_eval(
    train: list[dict],
    test: list[dict],
    specs: list[ToolSpec] | None = None,
    seed: int = 42,
    epochs: int = 300,
    lr: float = 0.5,
) -> dict:
    """训练轻量分类头并对比 baseline / tuned。"""
    specs = specs or load_tool_specs()
    started = time.perf_counter()

    train_texts = [sample.get("question", "") for sample in train]
    train_labels = [(sample.get("tools") or [""])[0] for sample in train]
    classes = sorted(set(train_labels))
    class_index = {name: index for index, name in enumerate(classes)}
    y_train = np.array([class_index[label] for label in train_labels], dtype=np.int64)

    vocab, idf = build_vectorizer(train_texts)
    vectorizer = Vectorizer(vocab, idf)
    x_train = vectorizer.transform(train_texts)

    golds = _to_golds(test)
    test_texts = [gold["question"] for gold in golds]
    x_test = vectorizer.transform(test_texts)

    model = SoftmaxRegressor(lr=lr, epochs=epochs, seed=seed)
    model.fit(x_train, y_train)
    tuned_tools = [classes[int(index)] for index in model.predict(x_test)]
    baseline_tools = rule_baseline_predict(test_texts, specs)

    baseline_preds = _to_preds(golds, baseline_tools)
    tuned_preds = _to_preds(golds, tuned_tools)
    elapsed = time.perf_counter() - started

    return {
        "baseline": score(baseline_preds, golds),
        "tuned": score(tuned_preds, golds),
        "trainSize": len(train),
        "testSize": len(test),
        "epochs": epochs,
        "trainSeconds": round(elapsed, 3),
        "vocabSize": len(vocab),
        "predictions": {"baseline": baseline_preds, "tuned": tuned_preds},
    }
