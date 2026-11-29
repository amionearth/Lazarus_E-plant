"""Dialogue uniqueness verification and repetition suppression."""

from __future__ import annotations

import difflib
import logging
from typing import Any, Sequence

logger = logging.getLogger("sprout.uniqueness")


def extract_word_trigrams(text: str) -> set[tuple[str, str, str]]:
    words = [w.strip().lower() for w in text.split() if w.strip()]
    if len(words) < 3:
        return set()
    return {tuple(words[i : i + 3]) for i in range(len(words) - 2)}


def trigram_jaccard_similarity(text_a: str, text_b: str) -> float:
    tri_a = extract_word_trigrams(text_a)
    tri_b = extract_word_trigrams(text_b)
    if not tri_a or not tri_b:
        return 0.0
    intersection = len(tri_a & tri_b)
    union = len(tri_a | tri_b)
    return intersection / float(union) if union > 0 else 0.0


def difflib_similarity(text_a: str, text_b: str) -> float:
    return difflib.SequenceMatcher(None, text_a.lower().strip(), text_b.lower().strip()).ratio()


class DialogueUniquenessChecker:
    def __init__(
        self,
        difflib_ratio_max: float = 0.60,
        word_trigram_jaccard_max: float = 0.30,
        history_size: int = 20,
    ) -> None:
        self.difflib_ratio_max = difflib_ratio_max
        self.word_trigram_jaccard_max = word_trigram_jaccard_max
        self.history_size = history_size
        self.history: list[str] = []
        self.regeneration_count = 0
        self.fallback_count = 0

    def add_line(self, line: str) -> None:
        clean = line.strip()
        if clean:
            self.history.append(clean)
            if len(self.history) > self.history_size:
                self.history.pop(0)

    def get_recent_avoidance_list(self, n: int = 5) -> list[str]:
        return self.history[-n:] if self.history else []

    def is_unique(self, candidate: str) -> tuple[bool, float, float, str]:
        """Returns (is_unique, max_difflib, max_trigram_jaccard, most_similar_line)."""
        candidate_clean = candidate.strip()
        if not candidate_clean or not self.history:
            return True, 0.0, 0.0, ""

        max_diff = 0.0
        max_tri = 0.0
        most_similar = ""

        for past in self.history:
            d_sim = difflib_similarity(candidate_clean, past)
            t_sim = trigram_jaccard_similarity(candidate_clean, past)
            if d_sim > max_diff:
                max_diff = d_sim
                most_similar = past
            if t_sim > max_tri:
                max_tri = t_sim

        is_rep = (max_diff > self.difflib_ratio_max) or (max_tri > self.word_trigram_jaccard_max)
        return not is_rep, round(max_diff, 3), round(max_tri, 3), most_similar
