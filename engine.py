"""
Zero-Model Semantic Similarity Engine for LLM FinOps Gateway.
Pure Python standard library (unicodedata, collections, math, re).
Zero PyTorch, zero sentence-transformers, zero model downloads.
Computes weighted n-gram cosine similarity over sparse feature vectors in < 1ms.
"""

from __future__ import annotations

import collections
import math
import re
import unicodedata
from typing import Dict, List, Set, Tuple

STOP_WORDS = {
    "a", "an", "the", "and", "or", "in", "on", "at", "to", "for", "of", "with",
    "is", "are", "was", "were", "be", "been", "me", "my", "you", "your", "it",
    "que", "de", "do", "da", "em", "um", "uma", "para", "com", "na", "no", "por",
    "qual", "quais", "como", "o", "os", "as", "e", "ou", "se", "diga", "fale", "tell"
}


def strip_accents(text: str) -> str:
    """Normalizes characters removing accents and diacritics."""
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def tokenize(text: str) -> list[str]:
    """Tokenizes text into lowercase alphanumeric words without accents."""
    clean = strip_accents(text.lower())
    return re.findall(r"\b\w+\b", clean)


def extract_features(text: str, n_gram_size: int = 3) -> collections.Counter[str]:
    """
    Extracts word frequency and character n-grams to detect exact keywords
    and semantic variations (plurals, verb tenses, prefixes).
    """
    words = [w for w in tokenize(text) if w not in STOP_WORDS]
    counts: collections.Counter[str] = collections.Counter()

    # Word frequency (weight: 2.0)
    for w in words:
        counts[f"w_{w}"] += 2.0

    # Sub-word character n-grams (weight: 1.0)
    clean_text = " ".join(words)
    if len(clean_text) >= n_gram_size:
        for i in range(len(clean_text) - n_gram_size + 1):
            counts[f"ng_{clean_text[i:i+n_gram_size]}"] += 1.0

    return counts


def cosine_similarity(vec1: collections.Counter[str], vec2: collections.Counter[str]) -> float:
    """Calculates cosine similarity between two sparse feature vectors."""
    intersection = set(vec1.keys()) & set(vec2.keys())
    if not intersection:
        return 0.0

    dot_product = sum(vec1[k] * vec2[k] for k in intersection)
    norm1 = math.sqrt(sum(v * v for v in vec1.values()))
    norm2 = math.sqrt(sum(v * v for v in vec2.values()))

    if norm1 == 0.0 or norm2 == 0.0:
        return 0.0

    return dot_product / (norm1 * norm2)


class SemanticSimilarityEngine:
    """In-memory zero-model similarity calculator."""

    def __init__(self, threshold: float = 0.85) -> None:
        self.threshold = threshold

    def compute_similarity(self, text1: str, text2: str) -> float:
        """Returns similarity between 0.0 and 1.0."""
        t1, t2 = text1.strip().lower(), text2.strip().lower()
        if t1 == t2:
            return 1.0

        v1 = extract_features(t1)
        v2 = extract_features(t2)
        return cosine_similarity(v1, v2)
