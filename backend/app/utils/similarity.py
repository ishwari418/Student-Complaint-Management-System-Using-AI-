import math
import re
from collections import Counter
from typing import Iterable

_STOPWORDS = {
    "the", "and", "for", "that", "this", "with", "from", "have", "has", "been",
    "were", "was", "are", "is", "not", "but", "all", "can", "will", "would",
    "there", "their", "about", "which", "when", "what", "who", "also", "very",
    "into", "than", "then", "our", "your", "please", "kindly", "issue", "problem",
    "complaint", "since", "days", "day", "today", "yesterday", "near", "still",
}


def tokenize(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]{2,}", (text or "").lower())
    return [w for w in words if w not in _STOPWORDS]


def cosine_similarity_counts(a: Counter[str], b: Counter[str]) -> float:
    if not a or not b:
        return 0.0
    common = set(a.keys()) & set(b.keys())
    if not common:
        return 0.0
    dot = sum(a[k] * b[k] for k in common)
    mag_a = math.sqrt(sum(v * v for v in a.values()))
    mag_b = math.sqrt(sum(v * v for v in b.values()))
    if mag_a == 0 or mag_b == 0:
        return 0.0
    return dot / (mag_a * mag_b)


def compute_complaint_similarity(
    target_text: str,
    target_category: str,
    target_subcategory: str,
    target_location: str,
    candidate_text: str,
    candidate_category: str,
    candidate_subcategory: str,
    candidate_location: str,
    days_apart: float,
) -> float:
    """
    Pure-Python deterministic similarity score (0.0 - 1.0) combining description overlap,
    category/subcategory match, location match, and submission proximity.
    Zero external API cost.
    """
    target_tokens = Counter(tokenize(target_text))
    cand_tokens = Counter(tokenize(candidate_text))
    text_sim = cosine_similarity_counts(target_tokens, cand_tokens)

    loc_target = Counter(tokenize(target_location))
    loc_cand = Counter(tokenize(candidate_location))
    loc_sim = cosine_similarity_counts(loc_target, loc_cand)

    cat_bonus = 0.12 if target_category.lower() == candidate_category.lower() else 0.0
    sub_bonus = 0.13 if target_subcategory.lower() == candidate_subcategory.lower() else 0.0
    time_bonus = 0.10 if days_apart <= 3 else (0.05 if days_apart <= 14 else 0.0)

    score = min(1.0, (text_sim * 0.50) + (loc_sim * 0.15) + cat_bonus + sub_bonus + time_bonus)
    return round(score, 3)


def extract_top_keywords(text: str, limit: int = 6) -> list[str]:
    counts = Counter(tokenize(text))
    return [word for word, _ in counts.most_common(limit)]


def rule_based_priority_suggestion(text: str) -> tuple[str, str]:
    """Transparent safety-first baseline criteria for priority (used when AI is unconfigured or as cross-check)."""
    lower = (text or "").lower()
    critical_terms = [
        "fire", "smoke", "short circuit", "spark", "exposed wire", "electrocution",
        "electric shock", "gas leak", "collapse", "ceiling fell", "emergency",
        "assault", "harassment", "threat", "unsafe", "injury", "bleeding", "ragging",
    ]
    high_terms = [
        "leakage", "flood", "burst pipe", "major", "no water", "power outage",
        "blackout", "broken door", "lock broken", "spoiled food", "food poisoning",
        "cockroach", "rat", "sewage", "overflow", "exam", "security",
    ]
    medium_terms = [
        "wi-fi", "wifi", "internet", "projector", "fan", "light", "ac ", "air condition",
        "desk", "chair", "bench", "computer", "lab", "printer", "timetable", "attendance",
        "washroom", "cleaning", "dirty",
    ]
    for term in critical_terms:
        if term in lower:
            return "Critical", f"Matches immediate safety/hazard criterion ('{term}')."
    for term in high_terms:
        if term in lower:
            return "High", f"Matches major disruption or infrastructure criterion ('{term}')."
    for term in medium_terms:
        if term in lower:
            return "Medium", f"Matches standard academic/facility equipment criterion ('{term}')."
    return "Low", "No critical, safety, or major disruption keywords detected."


def merge_similar_results(items: Iterable[dict], top_k: int = 5) -> list[dict]:
    sorted_items = sorted(items, key=lambda x: x.get("similarity_score", 0.0), reverse=True)
    return sorted_items[:top_k]
