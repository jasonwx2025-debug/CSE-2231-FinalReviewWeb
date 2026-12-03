import asyncio
import json
import logging
import os
import random
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Literal, Optional

from fastapi import APIRouter, HTTPException, Query
from google import genai
from google.genai import types
from pydantic import BaseModel

from src.services.gemini_service import generate_tutor_feedback
from src.services.log_service import log_review_event_async
from src.services.problem_service import list_review_problems
from src.services.rag_service import retrieve_relevant_citations
from src.types.schemas import (
    GenerateProblemRequest,
    ProblemCitationItem,
    ProblemListResponse,
    ReviewProblemItem,
    ReviewRequest,
    ReviewResponse,
)

logger = logging.getLogger("review_api")
router = APIRouter(prefix="/api", tags=["Review"])

LECTURES_PATH = Path(__file__).resolve().parents[2] / "data" / "lectures_db.json"
_LECTURE_CACHE: Optional[List[dict]] = None
_GENAI_CLIENT: Optional[genai.Client] = None


def _get_genai_client() -> genai.Client:
    global _GENAI_CLIENT
    if _GENAI_CLIENT is None:
        api_key = os.environ.get("GEMINI_API_KEY")
        if not api_key:
            raise HTTPException(
                status_code=500, detail="GEMINI_API_KEY is not configured."
            )
        _GENAI_CLIENT = genai.Client(api_key=api_key)
    return _GENAI_CLIENT


def _get_lectures_cache() -> List[dict]:
    global _LECTURE_CACHE
    if _LECTURE_CACHE is not None:
        return _LECTURE_CACHE
    if not LECTURES_PATH.exists():
        _LECTURE_CACHE = []
        return _LECTURE_CACHE
    with open(LECTURES_PATH, "r", encoding="utf-8") as f:
        _LECTURE_CACHE = json.load(f)
    return _LECTURE_CACHE


def _sanitize_latex_text(text: str) -> str:
    if not text:
        return text

    # 1. 修复被 JSON/字符串转义吞掉反斜杠前缀的常见 LaTeX 命令
    text = text.replace("\x0c", "\\f")
    text = text.replace("\t", "\\t")
    text = re.sub(r"(?<![a-zA-Z\\])rac\s*\{", r"\\frac{", text)
    text = re.sub(r"(?<![a-zA-Z\\])ext\s*\{", r"\\text{", text)
    text = re.sub(r"(?<![a-zA-Z\\])heta\b", r"\\Theta", text)
    text = re.sub(r"(?<![a-zA-Z\\])mega\b", r"\\Omega", text)
    text = re.sub(r"(?<![a-zA-Z\\])log\b", r"\\log", text)

    # 2. 保护已有的 $...$ 和 $$...$$ 片段，避免重复包裹
    tokens: List[str] = []

    def _stash(match: re.Match) -> str:
        tokens.append(match.group(0))
        return f"__MATH_TOKEN_{len(tokens) - 1}__"

    protected = re.sub(r"\$\$[\s\S]*?\$\$|\$[^$\n]+?\$", _stash, text)

    # 3. 将裸露的递推式或渐近复杂度表达式包裹进 $...$
    protected = re.sub(
        r"\b(T\([^)\n]+\)\s*=\s*[^.\n]+?)(?=[.;]|\s+(?:for|where|with|and|or|if|then)\b|$)",
        r"$\1$",
        protected,
    )
    protected = re.sub(
        r"(?:\\Theta|\\Omega|O)\s*\([^()\n]+(?:\([^()\n]*\)[^()\n]*)*\)",
        lambda m: m.group(0) if m.group(0).startswith("$") else f"${m.group(0)}$",
        protected,
    )

    # 4. 还原占位符并合并相邻的 $...$
    restored = re.sub(
        r"__MATH_TOKEN_(\d+)__",
        lambda m: tokens[int(m.group(1))],
        protected,
    )
    restored = re.sub(r"\$\s+\$", " ", restored)
    return restored.strip()


class GeneratedProblemDraft(BaseModel):
    title: str
    conceptTag: str
    difficulty: Literal["Easy", "Medium", "Hard"]
    statement: str
    referenceSolution: str


@router.get("/problems", response_model=ProblemListResponse)
async def get_problems_endpoint(
    concept_tag: Optional[str] = Query(default=None, max_length=100),
) -> ProblemListResponse:
    try:
        items = list_review_problems(concept_tag=concept_tag)
        return ProblemListResponse(total=len(items), problems=items)
    except Exception as exc:
        logger.error(
            "GET /api/problems failed | timestamp=%s | concept_tag=%s | error=%s",
            datetime.now(timezone.utc).isoformat(),
            concept_tag,
            repr(exc),
            exc_info=True,
        )
        raise HTTPException(
            status_code=500,
            detail="Unable to load review problems right now. Please try again later.",
        )


@router.post("/problems/generate", response_model=ReviewProblemItem)
async def generate_problem_endpoint(req: GenerateProblemRequest) -> ReviewProblemItem:
    try:
        client = _get_genai_client()
        lectures = _get_lectures_cache()
        exclude_note = (
            f"Do NOT repeat or closely duplicate these recent titles: {', '.join(req.exclude_titles[-6:])}."
            if req.exclude_titles
            else ""
        )

        if req.mode == "variant":
            if not req.base_statement:
                raise HTTPException(
                    status_code=400,
                    detail="base_statement is required for variant mode.",
                )

            all_probs = list_review_problems()
            base_obj = next(
                (p for p in all_probs if p.id == req.base_problem_id), None
            )
            ref_sol = (
                base_obj.referenceSolution
                if base_obj and base_obj.referenceSolution
                else ""
            )
            citations = base_obj.relatedCitations if base_obj else []
            target_tag = req.concept_tag or (
                base_obj.conceptTag if base_obj else "CSE 2331 Core Concepts"
            )

            prompt = f"""You are a CSE 2331 (Foundations II: Data Structures & Algorithms) professor writing a final exam practice variant.
Create ONE new problem that tests the EXACT SAME underlying concept, theorem, or proof technique as the base homework problem below, but alters the parameters, recurrence exponents, loop bounds, hash probing formula, or reduction constraints so the student cannot rely on memorization.

Target Concept Tag: {target_tag}
Base Problem Statement:
{req.base_statement}

Base Reference Solution (for structural alignment only, do NOT leak in statement):
{ref_sol}

Strict Formatting & Quality Rules:
1. Keep the problem completely self-contained and solvable via text/math reasoning (do NOT require drawing diagrams).
2. NEVER leak the final answer or hint inside `statement`. Provide a clear step-by-step `referenceSolution`.
3. Wrap ALL mathematical expressions, fractions, big-O/Theta/Omega bounds, recurrences, and code variables in standard inline LaTeX `$ ... $` (e.g., $T(n) = 4T(n/2) + \\frac{{n^2 \\log n}}{{\\log \\log n}}$, $\\Theta(n^2)$). Always use `\\frac{{numerator}}{{denominator}}`.
4. {exclude_note}
5. Set `conceptTag` to "{target_tag}".
"""
            prefix_id = f"var-{uuid.uuid4().hex[:8]}"

        else:  # req.mode == "lecture_drill"
            if not lectures:
                raise HTTPException(
                    status_code=500, detail="Lecture knowledge base is empty."
                )

            pool = lectures
            if req.concept_tag and req.concept_tag.strip().lower() != "all":
                target = req.concept_tag.strip().lower()
                filtered = [
                    l
                    for l in lectures
                    if l.get("topic", "").strip().lower() == target
                ]
                if filtered:
                    pool = filtered

            sampled = random.sample(pool, k=min(2, len(pool)))
            target_tag = (
                req.concept_tag
                if (req.concept_tag and req.concept_tag.strip().lower() != "all")
                else sampled[0].get("topic", "CSE 2331 Core Concepts")
            )

            citations = [
                ProblemCitationItem(
                    id=item["id"],
                    sourceFile=item.get("source_file") or item.get("sourceFile", ""),
                    pageNumber=item.get("page_number") or item.get("pageNumber", 1),
                    topic=item.get("topic", target_tag),
                    snippet=item.get("snippet", ""),
                )
                for item in sampled
            ]

            context_blocks = "\n\n".join(
                f"[{c.sourceFile} - Page {c.pageNumber} | {c.topic}]: {c.snippet}"
                for c in citations
            )

            prompt = f"""You are a CSE 2331 (Foundations II: Data Structures & Algorithms) professor writing a conceptual drill question grounded strictly in the following lecture slide excerpts.

Lecture Excerpts:
{context_blocks}

Strict Rules:
1. Write ONE crisp, exam-style conceptual question (`statement`) testing definitions, asymptotic edge cases, algorithm invariants, counterexamples, or runtime trade-offs directly supported by the excerpts above.
2. Make it a pure text/math reasoning question (no diagram drawing required).
3. NEVER leak the answer inside `statement`. Write a concise, accurate `referenceSolution`.
4. Wrap ALL mathematical expressions, fractions, complexities, and variable names in standard inline LaTeX `$ ... $`. Always use `\\frac{{numerator}}{{denominator}}`.
5. {exclude_note}
6. Set `conceptTag` to "{target_tag}".
"""
            prefix_id = f"drill-{uuid.uuid4().hex[:8]}"

        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=GeneratedProblemDraft,
                temperature=0.45,
                max_output_tokens=2048,
            ),
        )
        if not response.text:
            raise RuntimeError("Empty response from Gemini while generating problem.")

        draft = GeneratedProblemDraft.model_validate_json(response.text)
        return ReviewProblemItem(
            id=prefix_id,
            title=_sanitize_latex_text(draft.title),
            conceptTag=draft.conceptTag,
            difficulty=draft.difficulty,
            statement=_sanitize_latex_text(draft.statement),
            referenceSolution=_sanitize_latex_text(draft.referenceSolution),
            relatedCitations=citations,
        )

    except HTTPException:
        raise
    except Exception as exc:
        logger.error(
            "POST /api/problems/generate failed | mode=%s | error=%s",
            req.mode,
            repr(exc),
            exc_info=True,
        )
        raise HTTPException(
            status_code=500,
            detail="Failed to generate a new problem right now. Please try again.",
        )


@router.post("/review", response_model=ReviewResponse)
async def review_step_endpoint(req: ReviewRequest) -> ReviewResponse:
    try:
        citations, fallback_used = retrieve_relevant_citations(
            query_text=f"{req.statement}\n{req.user_step}",
            concept_tag=req.concept_tag,
        )

        # 如果是题库中的 HW 母题，提取参考解答辅助 Judge 评分（不直接暴露给前端）
        all_probs = list_review_problems()
        matched_prob = next((p for p in all_probs if p.id == req.problem_id), None)
        ref_sol = matched_prob.referenceSolution if matched_prob else None

        llm_result = generate_tutor_feedback(
            statement=req.statement,
            user_step=req.user_step,
            mode=req.mode,
            citations=citations,
            reference_solution=ref_sol,
        )

        asyncio.create_task(
            log_review_event_async(
                problem_id=req.problem_id,
                concept_tag=req.concept_tag,
                user_step=req.user_step,
                fallback_used=fallback_used,
            )
        )

        return ReviewResponse(
            feedback=_sanitize_latex_text(llm_result.feedback),
            is_correct=llm_result.is_correct,
            understanding_score=llm_result.understanding_score,
            cited_ids=llm_result.cited_ids,
            citations=citations,
            error_category=llm_result.error_category,
            fallback_used=fallback_used,
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error(
            "POST /api/review failed | timestamp=%s | problem_id=%s | mode=%s | error=%s",
            datetime.now(timezone.utc).isoformat(),
            req.problem_id,
            req.mode,
            repr(exc),
            exc_info=True,
        )
        raise HTTPException(
            status_code=500,
            detail="Unable to process your review submission right now. Please try again later.",
        )