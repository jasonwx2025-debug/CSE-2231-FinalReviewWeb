import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
import logging

logger = logging.getLogger("review_log")

async def log_review_event_async(
    problem_id: str,
    concept_tag: str,
    user_step: str,
    fallback_used: bool,
) -> None:
    try:
        logger.info(
            "review_event | problem_id=%s | tag=%s | fallback=%s | step_len=%d",
            problem_id,
            concept_tag,
            fallback_used,
            len(user_step),
        )
    except Exception:
        pass

MISS_LOG_PATH = Path(__file__).resolve().parents[2] / "data" / "miss_queries.jsonl"


def _append_jsonl_sync(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(payload, ensure_ascii=False) + "\n")


async def log_review_event_async(
    problem_id: str,
    concept_tag: str,
    user_step: str,
    fallback_used: bool,
) -> None:
    if not fallback_used:
        return

    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "problem_id": problem_id,
        "concept_tag": concept_tag,
        "step_preview": user_step[:120],
        "reason": "low_similarity_fallback",
    }
    await asyncio.to_thread(_append_jsonl_sync, MISS_LOG_PATH, entry)