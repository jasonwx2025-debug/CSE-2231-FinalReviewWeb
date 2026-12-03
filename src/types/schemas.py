from typing import List, Literal, Optional
from pydantic import BaseModel, Field

ReviewMode = Literal["hint", "explain"]
ErrorCategory = Literal[
    "Unclear Concept Boundaries",
    "Skipped Derivation Steps",
    "Calculation or Algebraic Slip",
]


class LectureChunk(BaseModel):
    """Prebuilt lecture slice and vector stored in lectures_db.json."""
    id: str = Field(..., min_length=1)
    source_file: str = Field(..., min_length=1)
    page_number: int = Field(..., ge=1)
    topic: str = Field(..., min_length=1)
    snippet: str = Field(..., min_length=1)
    embedding: List[float]


class LectureCitation(BaseModel):
    """Citation payload returned to the frontend for highlighting and jump-to-page."""
    id: str
    source_file: str
    page_number: int
    topic: str
    snippet: str
    score: float


class ReviewRequest(BaseModel):
    """Request payload when a student submits a reasoning step."""
    problem_id: str = Field(..., min_length=1, max_length=100)
    statement: str = Field(..., min_length=1, max_length=3000)
    concept_tag: str = Field(..., min_length=1, max_length=100)
    mode: ReviewMode = "hint"
    user_step: str = Field(..., min_length=1, max_length=500)


class TutorLLMOutput(BaseModel):
    """Structured schema enforced on Gemini model output."""
    feedback: str
    is_correct: bool
    cited_ids: List[str]
    error_category: Optional[ErrorCategory] = None


class ReviewResponse(BaseModel):
    feedback: str
    is_correct: bool
    understanding_score: int = Field(default=0, ge=0, le=100)
    cited_ids: List[str] = []
    citations: List[LectureCitation] = []
    error_category: Optional[str] = None
    fallback_used: bool = False


class ProblemCitationItem(BaseModel):
    """Lecture reference attached to a review problem."""
    id: str
    sourceFile: str
    pageNumber: int
    topic: str
    snippet: str


class ReviewProblemItem(BaseModel):
    """Single review problem record stored in problems_db.json."""
    id: str
    title: str
    conceptTag: str
    difficulty: Literal["Easy", "Medium", "Hard"]
    statement: str
    referenceSolution: Optional[str] = None
    relatedCitations: List[ProblemCitationItem] = []


class ProblemListResponse(BaseModel):
    """Standardized response for GET /api/problems."""
    total: int
    problems: List[ReviewProblemItem]


class GenerateProblemRequest(BaseModel):
    mode: Literal["variant", "lecture_drill"]
    concept_tag: Optional[str] = Field(default=None, max_length=100)
    base_problem_id: Optional[str] = Field(default=None, max_length=120)
    base_statement: Optional[str] = Field(default=None, max_length=4000)
    exclude_titles: List[str] = Field(default_factory=list)
