import json
import os
from pathlib import Path
from typing import List, Optional, Tuple
from google import genai
from src.types.schemas import LectureChunk, LectureCitation
from src.utils.vector import cosine_similarity

DATA_PATH = Path(__file__).resolve().parents[2] / "data" / "lectures_db.json"
SIMILARITY_THRESHOLD = 0.50

# Module-level singleton cache to avoid repeated disk reads per request
_LECTURE_CACHE: Optional[List[LectureChunk]] = None


def _load_lecture_chunks() -> List[LectureChunk]:
    global _LECTURE_CACHE
    if _LECTURE_CACHE is not None:
        return _LECTURE_CACHE

    if not DATA_PATH.exists():
        _LECTURE_CACHE = []
        return _LECTURE_CACHE

    with open(DATA_PATH, "r", encoding="utf-8") as f:
        raw_items = json.load(f)

    _LECTURE_CACHE = [LectureChunk(**item) for item in raw_items]
    return _LECTURE_CACHE


def retrieve_relevant_citations(
    query_text: str,
    concept_tag: str,
    top_k: int = 3,
) -> Tuple[List[LectureCitation], bool]:
    chunks = _load_lecture_chunks()
    if not chunks:
        return [], True

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured.")

    client = genai.Client(api_key=api_key)
    emb_response = client.models.embed_content(
        model="gemini-embedding-001",
        contents=query_text,
    )

    if not emb_response.embeddings or not emb_response.embeddings[0].values:
        return [], True

    query_vec = emb_response.embeddings[0].values

    # Filter by concept tag first; fall back to all chunks if no topic match exists
    filtered_chunks = [
        c for c in chunks if c.topic.strip().lower() == concept_tag.strip().lower()
    ]
    candidates = filtered_chunks if filtered_chunks else chunks

    scored: List[LectureCitation] = []
    for chunk in candidates:
        sim = cosine_similarity(query_vec, chunk.embedding)
        scored.append(
            LectureCitation(
                id=chunk.id,
                source_file=chunk.source_file,
                page_number=chunk.page_number,
                topic=chunk.topic,
                snippet=chunk.snippet,
                score=round(sim, 4),
            )
        )

    scored.sort(key=lambda item: item.score, reverse=True)
    top_citations = scored[:top_k]
    top_score = top_citations[0].score if top_citations else 0.0
    fallback_used = top_score < SIMILARITY_THRESHOLD
    return top_citations, fallback_used