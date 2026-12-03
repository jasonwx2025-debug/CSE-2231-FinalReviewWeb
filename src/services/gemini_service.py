import os
from typing import List, Optional

from fastapi import HTTPException
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from src.types.schemas import LectureCitation

_GEMINI_CLIENT: Optional[genai.Client] = None


def _get_client() -> genai.Client:
    global _GEMINI_CLIENT
    if _GEMINI_CLIENT is None:
        api_key = os.environ.get("GEMINI_API_KEY")
        if not api_key:
            raise HTTPException(
                status_code=500, detail="GEMINI_API_KEY is not configured."
            )
        _GEMINI_CLIENT = genai.Client(api_key=api_key)
    return _GEMINI_CLIENT


class TutorFeedbackResult(BaseModel):
    feedback: str
    is_correct: bool
    understanding_score: int = Field(
        default=0,
        ge=0,
        le=100,
        description="Relevance and conceptual/derivation understanding score from 0 to 100.",
    )
    cited_ids: List[str] = Field(default_factory=list)
    error_category: Optional[str] = None


def generate_tutor_feedback(
    statement: str,
    user_step: str,
    mode: str,
    citations: List[LectureCitation],
    reference_solution: Optional[str] = None,
) -> TutorFeedbackResult:
    client = _get_client()

    citations_block = "\n".join(
        f"- [{c.id}] ({c.source_file}, p.{c.page_number}, {c.topic}): {c.snippet}"
        for c in citations
    ) or "No lecture citations retrieved."

    ref_block = (
        f"\nInternal Reference Solution (do NOT reveal full answer directly in 'hint' mode):\n{reference_solution}"
        if reference_solution
        else ""
    )

    prompt = f"""You are a Socratic teaching assistant for CSE 2331 (Data Structures & Algorithms).
Evaluate the student's current reasoning step for the problem below, using the lecture citations as ground truth.

Mode: {mode} ("hint" = guide step-by-step without giving away the final answer; "explain" = give a clear full explanation after addressing the student's step).

Problem Statement:
{statement}
{ref_block}

Student's Reasoning Step:
{user_step}

Retrieved Lecture Citations:
{citations_block}

Scoring Rubric for `understanding_score` (0 to 100):
- 90-100: Directly addresses the step, core definitions/recurrences/complexity/invariants are accurate, only minor polish or notation cleanup needed.
- 65-89: Right direction or core concept, but misses a boundary condition, constant factor, justification step, or counterexample detail.
- 30-64: Touches related concepts, but has clear misunderstandings (e.g., confusing O, Theta, Omega; missing Master Theorem conditions; wrong loop/recurrence bounds).
- 0-29: Off-track or unrelated to the prompt/concept; needs to re-read the problem and start from lecture definitions.

Formatting Rules:
- Do NOT repeat the numerical score inside `feedback` (the UI displays `understanding_score` separately); jump directly into concise, helpful guidance.
- Wrap all math expressions, bounds, recurrences, and variables in inline LaTeX `$ ... $`.
- Put only relevant citation IDs (from the list above) in `cited_ids`.
"""

    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=TutorFeedbackResult,
            temperature=0.2,
            max_output_tokens=1500,
        ),
    )

    if not response.text:
        raise RuntimeError("Empty response from Gemini during step review.")

    return TutorFeedbackResult.model_validate_json(response.text)