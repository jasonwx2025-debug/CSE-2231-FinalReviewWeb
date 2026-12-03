import glob
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import List, Literal
import pymupdf
from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel

PROJECT_ROOT = Path("/Users/mac/PycharmProjects/CSE-2231-FinalReviewWeb")
load_dotenv(PROJECT_ROOT / ".env")

HW_DIR = PROJECT_ROOT / "raw_hw"
PROBLEMS_DB_PATH = PROJECT_ROOT / "data" / "problems_db.json"
LECTURES_DB_PATH = PROJECT_ROOT / "data" / "lectures_db.json"
MAX_WORKERS = 8


class ExtractedHWProblem(BaseModel):
    title: str
    conceptTag: str
    difficulty: Literal["Easy", "Medium", "Hard"]
    statement: str
    referenceSolution: str


class HWExtractionBatch(BaseModel):
    problems: List[ExtractedHWProblem]


def infer_tag_from_filename(filename: str) -> str:
    name = filename.lower()
    if "asy" in name or "loo" in name:
        return "Asymptotic Notation"
    if "bin" in name:
        return "Binary Search Trees"
    if "mst" in name or "minimum_spanning" in name:
        return "Minimum Spanning Trees"
    if "gra" in name:
        return "Graph Traversal"
    if "has" in name:
        return "Hash Tables"
    if "heap" in name:
        return "Priority Queues"
    if "np" in name:
        return "Graph Reductions"
    if "pro" in name or "qui" in name:
        return "Randomized Algorithms"
    if "rec" in name:
        return "Recurrence Relations"
    return "CSE 2331 Core Concepts"


def match_lecture_citations(lectures: list, concept_tag: str, limit: int = 2) -> list:
    matched = [
        {
            "id": lec["id"],
            "sourceFile": lec.get("source_file") or lec.get("sourceFile", ""),
            "pageNumber": lec.get("page_number") or lec.get("pageNumber", 1),
            "topic": lec.get("topic", concept_tag),
            "snippet": lec.get("snippet", ""),
        }
        for lec in lectures
        if lec.get("topic", "").lower() == concept_tag.lower()
    ]
    return matched[:limit]


def process_hw_pdf(api_key: str, pdf_path: str, lectures: list) -> List[dict]:
    client = genai.Client(api_key=api_key)
    filename = os.path.basename(pdf_path)
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", filename.replace(".pdf", "")).strip("-").lower()
    default_tag = infer_tag_from_filename(filename)

    doc = pymupdf.open(pdf_path)
    full_text = "\n\n".join(page.get_text("text") for page in doc)

    prompt = f"""You are building a structured final exam review bank for CSE 2331 (Foundations II: Data Structures & Algorithms).
Extract high-yield homework problems from this Homework Solutions PDF.

Source File: {filename}
Default Concept Tag: {default_tag}

Strict Rules:
1. Extract 4 to 8 self-contained problems suitable for text-based reasoning, asymptotic complexity proofs, summation/recurrence solving, expected runtime analysis, pseudocode design, or NP-completeness reductions.
2. SKIP problems that rely on an unreadable diagram or strictly ask the student to draw a tree/graph coloring picture.
3. Separate the problem prompt (`statement`) from the solution (`referenceSolution`). NEVER leak the answer inside `statement`. Include full pseudocode inside `statement` if the problem asks to analyze a function.
4. Fix PDF OCR/symbol glitches (e.g., broken inequalities, missing <= or !=, Theta(eta) -> $\\Theta(n)$, LHR -> L'Hopital's Rule).
5. Wrap ALL mathematical expressions, recurrences, big-O/Theta/Omega bounds, and code variables in standard inline LaTeX `$ ... $` (e.g., $T(n) = 2T(n/2) + n \\log n$, $\\Theta(n^2)$, $O(h)$). Do NOT repeat formulas.
6. Set `conceptTag` to "{default_tag}".

PDF Text:
{full_text[:32000]}
"""
    for attempt in range(3):
        try:
            response = client.models.generate_content(
                model="gemini-3.5-flash-lite",
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=HWExtractionBatch,
                    temperature=0.1,
                    max_output_tokens=4096,
                ),
            )
            if not response.text:
                return []
            parsed = HWExtractionBatch.model_validate_json(response.text)
            citations = match_lecture_citations(lectures, default_tag, limit=2)

            items = []
            for idx, p in enumerate(parsed.problems, start=1):
                items.append(
                    {
                        "id": f"{slug}-p{idx}",
                        "title": p.title,
                        "conceptTag": p.conceptTag,
                        "difficulty": p.difficulty,
                        "statement": p.statement,
                        "referenceSolution": p.referenceSolution,
                        "relatedCitations": citations,
                    }
                )
            return items
        except Exception as e:
            if attempt == 2:
                print(f"  [跳过] {filename} 提取失败: {e}")
                return []
    return []


def main():
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("未找到 GEMINI_API_KEY，请检查 .env 文件")

    HW_DIR.mkdir(parents=True, exist_ok=True)
    pdf_files = sorted(glob.glob(str(HW_DIR / "*.pdf")))
    if not pdf_files:
        print(f"未在 {HW_DIR} 找到 PDF 文件，请将作业 PDF 放入该目录。")
        return

    problems = json.loads(PROBLEMS_DB_PATH.read_text(encoding="utf-8")) if PROBLEMS_DB_PATH.exists() else []
    lectures = json.loads(LECTURES_DB_PATH.read_text(encoding="utf-8")) if LECTURES_DB_PATH.exists() else []
    existing_ids = {p["id"] for p in problems}

    print(f"开始并发扫描 {HW_DIR} 下的 {len(pdf_files)} 份作业 PDF...")
    added = 0
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = {
            executor.submit(process_hw_pdf, api_key, path, lectures): path
            for path in pdf_files
        }
        for future in as_completed(futures):
            path = futures[future]
            items = future.result()
            file_added = 0
            for item in items:
                if item["id"] not in existing_ids:
                    problems.append(item)
                    existing_ids.add(item["id"])
                    file_added += 1
                    added += 1
            print(f"  -> {os.path.basename(path)}: 新增 {file_added} 道母题")

    PROBLEMS_DB_PATH.write_text(
        json.dumps(problems, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"\n全部完成！新增 {added} 道母题，data/problems_db.json 总计 {len(problems)} 题。")


if __name__ == "__main__":
    main()
