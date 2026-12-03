import json
from pathlib import Path
from typing import List, Optional
from src.types.schemas import ReviewProblemItem

PROBLEMS_PATH = Path(__file__).resolve().parents[2] / "data" / "problems_db.json"

# Module-level singleton cache to avoid repeated disk reads per request
_PROBLEM_CACHE: Optional[List[ReviewProblemItem]] = None


def _load_problems_from_memory() -> List[ReviewProblemItem]:
    global _PROBLEM_CACHE
    if _PROBLEM_CACHE is not None:
        return _PROBLEM_CACHE

    if not PROBLEMS_PATH.exists():
        _PROBLEM_CACHE = []
        return _PROBLEM_CACHE

    with open(PROBLEMS_PATH, "r", encoding="utf-8") as f:
        raw_items = json.load(f)

    _PROBLEM_CACHE = [ReviewProblemItem(**item) for item in raw_items]
    return _PROBLEM_CACHE


def list_review_problems(concept_tag: Optional[str] = None) -> List[ReviewProblemItem]:
    problems = _load_problems_from_memory()
    if not concept_tag or not concept_tag.strip():
        return problems

    target = concept_tag.strip().lower()
    return [p for p in problems if p.conceptTag.strip().lower() == target]