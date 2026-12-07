"""Embedding & similarity.

- `HashingEmbedder`: deterministic and fully local (no external calls) - default and tests.
- `AzureOpenAIEmbedder`: Azure AI Foundry embedding deployment (e.g. text-embedding-3-small) via the
  OpenAI v1 endpoint. Selected with EMBEDDER=azure-openai.

Every chunk stores the `name` of the embedder that produced its vector; search only compares vectors
from the same embedder, so switching models never mixes incompatible vectors (run /documents/reindex).
"""

from __future__ import annotations

import hashlib
import math
import re
from typing import Protocol

TOKEN = re.compile(r"[a-z0-9]+")
STOP = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "for",
        "from",
        "has",
        "have",
        "i",
        "in",
        "is",
        "it",
        "its",
        "of",
        "on",
        "or",
        "that",
        "the",
        "this",
        "to",
        "was",
        "were",
        "will",
        "with",
        "you",
        "your",
        "my",
        "me",
        "what",
        "which",
        "who",
        "how",
        "does",
        "do",
    ]
)


class Embedder(Protocol):
    name: str

    def embed(self, text: str) -> list[float]: ...
    def embed_many(self, texts: list[str]) -> list[list[float]]: ...


def tokens(text: str) -> list[str]:
    return [t for t in TOKEN.findall(text.lower()) if t not in STOP]


class HashingEmbedder:
    """Signed feature hashing of unigrams + bigrams + light stemming, L2-normalised."""

    def __init__(self, dim: int = 512) -> None:
        self.dim = dim
        self.name = f"hashing-{dim}"

    @staticmethod
    def _stem(t: str) -> str:
        for suf in ("ing", "ies", "es", "ed", "s"):
            if len(t) > len(suf) + 2 and t.endswith(suf):
                return t[: -len(suf)]
        return t

    def embed(self, text: str) -> list[float]:
        toks = [self._stem(t) for t in tokens(text)]
        feats = toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:], strict=False)]
        vec = [0.0] * self.dim
        for f in feats:
            h = hashlib.blake2b(f.encode(), digest_size=8).digest()
            idx = int.from_bytes(h[:4], "big") % self.dim
            vec[idx] += 1.0 if h[4] & 1 else -1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [round(v / norm, 6) for v in vec]

    def embed_many(self, texts: list[str]) -> list[list[float]]:
        return [self.embed(t) for t in texts]


class AzureOpenAIEmbedder:
    """Azure AI Foundry embeddings (OpenAI v1 API). Vectors are L2-normalised so cosine == dot product."""

    BATCH = 64

    def __init__(self, client, deployment: str) -> None:
        self.client = client
        self.deployment = deployment
        self.name = f"azure-openai:{deployment}"

    def embed(self, text: str) -> list[float]:
        return self.embed_many([text])[0]

    def embed_many(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), self.BATCH):
            resp = self.client.embeddings.create(model=self.deployment, input=texts[i : i + self.BATCH])
            for item in sorted(resp.data, key=lambda d: d.index):
                v = list(item.embedding)
                norm = math.sqrt(sum(x * x for x in v)) or 1.0
                out.append([round(x / norm, 7) for x in v])
        return out


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=False))


def build_embedder(settings, client_factory) -> Embedder:
    if settings.embedder == "hashing":
        return HashingEmbedder(settings.embedding_dim)
    if settings.embedder == "azure-openai":
        return AzureOpenAIEmbedder(client_factory(), settings.azure_openai_embedding_deployment)
    raise ValueError(f"Unknown EMBEDDER {settings.embedder!r}")
