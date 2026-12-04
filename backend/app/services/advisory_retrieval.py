"""Bilingual retrieval over the advisory knowledge base (BM25 plus keyword boosts).

The knowledge base lives in app/data/advisory_kb.json so agronomists can review and edit it
without touching code. This module only finds relevant entries; it never invents content.
"""
import json
import math
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

KB_PATH = Path(__file__).resolve().parent.parent / "data" / "advisory_kb.json"

_TOKEN = re.compile(r"[a-z0-9]+|[ঀ-৿]+")
_BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")

_STOP_EN = {
    "the", "a", "an", "is", "are", "do", "does", "how", "what", "when", "where", "why", "i", "my",
    "to", "of", "in", "on", "for", "and", "or", "can", "should", "it", "with", "me", "at", "be",
    "from", "this", "that", "about", "your", "we", "you", "there", "any", "have", "has", "if",
}
_STOP_BN = {
    "কি", "কী", "কীভাবে", "কিভাবে", "আমি", "আমার", "করব", "করবো", "করে", "কত", "কেন", "কখন",
    "কোথায়", "এর", "এই", "ও", "না", "হয়", "হবে", "জন্য", "থেকে", "আছে", "যায়", "দেব", "দিতে",
    "কোন", "কোনটি", "তা", "যে", "এবং", "বা", "কিছু",
}
# Common Bangla inflections, longest first. Light stripping only; keyword substring matching
# covers the rest.
_BN_SUFFIXES = ("গুলোর", "গুলো", "দের", "ের", "কে", "তে", "টি", "টা", "র", "এ")

# Minimum evidence for an entry to count as relevant (otherwise we say "no answer").
MIN_BM25 = 3.0
KEYWORD_WEIGHT = 2.0  # curated keywords are a stronger signal than raw term statistics
MAX_KEYWORD_BOOST = 6.0
OFF_CROP_PENALTY = 0.5
ON_CROP_BONUS = 2.0  # added when an entry is written for the farmer's own crop


def normalize_digits(text: str) -> str:
    return text.translate(_BN_DIGITS)


def tokenize(text: str) -> List[str]:
    tokens: List[str] = []
    for raw in _TOKEN.findall(normalize_digits(text.lower())):
        if raw in _STOP_EN or raw in _STOP_BN:
            continue
        if raw.isascii():
            if len(raw) > 3 and raw.endswith("s") and not raw.endswith("ss"):
                raw = raw[:-1]
        else:
            for suffix in _BN_SUFFIXES:
                if raw.endswith(suffix) and len(raw) - len(suffix) >= 3:
                    raw = raw[: -len(suffix)]
                    break
        tokens.append(raw)
    return tokens


def _keyword_in(keyword: str, query_lower: str) -> bool:
    kw = keyword.lower()
    if kw.isascii():
        # Word-start match so "sar" does not fire inside "disaster", yet "irrigat" still
        # matches "irrigation".
        return re.search(r"(?<![a-z0-9])" + re.escape(kw), query_lower) is not None
    return kw in query_lower


@dataclass
class Hit:
    entry: Dict[str, Any]
    score: float
    bm25: float
    keyword_hits: int
    matched_keywords: List[str] = field(default_factory=list)


class KnowledgeBase:
    def __init__(self, entries: List[Dict[str, Any]]):
        self.entries = entries
        self._doc_tokens: List[List[str]] = []
        for entry in entries:
            self._doc_tokens.append(tokenize(self._entry_text(entry)))
        self._avg_len = (sum(len(d) for d in self._doc_tokens) / len(self._doc_tokens)) if entries else 0.0
        self._df: Dict[str, int] = {}
        for doc in self._doc_tokens:
            for term in set(doc):
                self._df[term] = self._df.get(term, 0) + 1

    @staticmethod
    def _entry_text(entry: Dict[str, Any]) -> str:
        parts: List[str] = list(entry.get("keywords", []))
        for lang in ("en", "bn"):
            parts.append(entry["title"][lang])
            parts.append(entry["body"][lang])
            parts.extend(entry["bullets"][lang])
        return " ".join(parts)

    def _bm25(self, query_tokens: List[str], doc_index: int, k1: float = 1.5, b: float = 0.75) -> float:
        doc = self._doc_tokens[doc_index]
        if not doc:
            return 0.0
        n_docs = len(self.entries)
        score = 0.0
        for term in set(query_tokens):
            tf = doc.count(term)
            if tf == 0:
                continue
            df = self._df.get(term, 0)
            idf = math.log(1 + (n_docs - df + 0.5) / (df + 0.5))
            score += idf * (tf * (k1 + 1)) / (tf + k1 * (1 - b + b * len(doc) / (self._avg_len or 1)))
        return score

    def search(self, query: str, crop: Optional[str] = None, top_k: int = 3) -> List[Hit]:
        query_lower = normalize_digits(query.lower())
        query_tokens = tokenize(query)
        crop_key = (crop or "").strip().lower()
        hits: List[Hit] = []
        for i, entry in enumerate(self.entries):
            matched = [kw for kw in entry.get("keywords", []) if _keyword_in(kw, query_lower)]
            bm25 = self._bm25(query_tokens, i)
            relevant = bool(matched) or bm25 >= MIN_BM25
            if not relevant:
                continue
            score = bm25 + min(MAX_KEYWORD_BOOST, KEYWORD_WEIGHT * len(matched))
            crops = entry.get("crops", ["any"])
            if "any" not in crops and crop_key:
                if crop_key in crops:
                    score += ON_CROP_BONUS
                else:
                    score *= OFF_CROP_PENALTY
            hits.append(Hit(entry=entry, score=score, bm25=bm25, keyword_hits=len(matched), matched_keywords=matched))
        hits.sort(key=lambda h: h.score, reverse=True)
        return hits[:top_k]


@lru_cache(maxsize=1)
def load_knowledge_base() -> KnowledgeBase:
    with open(KB_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)
    return KnowledgeBase(data["entries"])
