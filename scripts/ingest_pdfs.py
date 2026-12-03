import glob
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import List, Tuple
import pymupdf
from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel

PROJECT_ROOT = Path("/Users/mac/PycharmProjects/CSE-2231-FinalReviewWeb")
load_dotenv(PROJECT_ROOT / ".env")

PDF_DIR = PROJECT_ROOT / "raw_lectures"
LECTURES_DB_PATH = PROJECT_ROOT / "data" / "lectures_db.json"
MAX_WORKERS = 10


class LectureChunkDraft(BaseModel):
    topic: str
    snippet: str


class PageExtractionResult(BaseModel):
    chunks: List[LectureChunkDraft]


def infer_topic_from_filename(filename: str) -> str:
    name = filename.lower()
    if "asymptotic" in name or "loop" in name:
        return "Asymptotic Notation"
    if "recurrence" in name or "master" in name:
        return "Recurrence Relations"
    if "quicksort" in name or "probabilistic" in name:
        return "Randomized Algorithms"
    if "hash" in name:
        return "Hash Tables"
    if "table_doubling" in name or "amortized" in name:
        return "Amortized Analysis"
    if "heap" in name:
        return "Priority Queues"
    if "binary_search" in name or "red_black" in name:
        return "Binary Search Trees"
    if "union_find" in name:
        return "Disjoint Sets"
    if "minimum_spanning" in name:
        return "Minimum Spanning Trees"
    if "shortest_path" in name:
        return "Shortest Paths"
    if "graph" in name:
        return "Graph Traversal"
    if "np_completeness" in name:
        return "Graph Reductions"
    return "CSE 2331 Core Concepts"


def process_single_page(
    api_key: str, filename: str, slug: str, page_num: int, raw_text: str, default_topic: str
) -> Tuple[int, List[dict]]:
    client = genai.Client(api_key=api_key)
    prompt = f"""You are building a high-precision retrieval knowledge base for CSE 2331 (Foundations II: Data Structures & Algorithms).
Extract 1 to 2 self-contained, high-yield conceptual knowledge chunks from this lecture slide/note page.

Source File: {filename} (Page {page_num})
Default Topic: {default_topic}

Rules:
1. Fix any PDF text extraction artifacts (e.g., broken inequalities, missing <= or !=, Theta(eta) -> $\\Theta(n)$).
2. Wrap ALL mathematical expressions, recurrences, big-O/Theta/Omega bounds, and code variables in standard inline LaTeX `$ ... $` (e.g., $T(n) = 2T(n/2) + n \\log n$, $O(h)$, $x.key \\le y.key$).
3. Each chunk should start with a clear concept title followed by the formal definition, theorem, time complexity, or common pitfall (40 to 120 words). Do NOT repeat formulas.
4. Skip pages that are purely cover pages, empty, or trivial transition diagrams with no standalone conceptual content (return empty chunks).
5. Set `topic` to "{default_topic}" (or a specific standard topic if this is from the Final Exam Review Guide).

Raw Page Text:
{raw_text[:8000]}
"""
    for attempt in range(3):
        try:
            response = client.models.generate_content(
                model="gemini-3.5-flash-lite",
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=PageExtractionResult,
                    temperature=0.1,
                    max_output_tokens=2048,
                ),
            )
            if not response.text:
                return page_num, []
            parsed = PageExtractionResult.model_validate_json(response.text)
            results = []
            for c_idx, chunk in enumerate(parsed.chunks, start=1):
                results.append(
                    {
                        "id": f"{slug}-p{page_num:02d}-c{c_idx}",
                        "source_file": filename,
                        "page_number": page_num,
                        "topic": chunk.topic,
                        "snippet": chunk.snippet,
                    }
                )
            return page_num, results
        except Exception as e:
            if attempt == 2:
                print(f"  [跳过] {filename} 第 {page_num} 页解析失败: {e}")
                return page_num, []
    return page_num, []


def main():
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("未找到 GEMINI_API_KEY，请检查 .env 文件或先运行 export GEMINI_API_KEY=...")

    pdf_files = sorted(glob.glob(str(PDF_DIR / "*.pdf")))
    existing_lectures = json.loads(LECTURES_DB_PATH.read_text(encoding="utf-8")) if LECTURES_DB_PATH.exists() else []
    existing_ids = {item["id"] for item in existing_lectures}
    total_added = 0

    for pdf_path in pdf_files:
        filename = os.path.basename(pdf_path)
        slug = re.sub(r"[^a-zA-Z0-9]+", "_", filename.replace(".pdf", "")).strip("_").lower()
        default_topic = infer_topic_from_filename(filename)

        # 如果该 PDF 第1页或任意页已存在于 existing_ids，跳过已完成的整本 PDF
        if any(eid.startswith(f"{slug}-p") for eid in existing_ids):
            print(f"跳过已入库讲义: {filename}")
            continue

        doc = pymupdf.open(pdf_path)
        tasks = []
        for page_idx in range(len(doc)):
            raw_text = doc[page_idx].get_text("text").strip()
            if len(raw_text) >= 40:
                tasks.append((page_idx + 1, raw_text))

        print(f"正在并发处理: {filename} ({len(tasks)} 有效页)...")
        page_results = {}
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
            futures = {
                executor.submit(
                    process_single_page, api_key, filename, slug, p_num, text, default_topic
                ): p_num
                for p_num, text in tasks
            }
            for future in as_completed(futures):
                p_num, chunks = future.result()
                page_results[p_num] = chunks

        file_added = 0
        for p_num in sorted(page_results.keys()):
            for chunk_dict in page_results[p_num]:
                if chunk_dict["id"] not in existing_ids:
                    existing_lectures.append(chunk_dict)
                    existing_ids.add(chunk_dict["id"])
                    file_added += 1
                    total_added += 1

        LECTURES_DB_PATH.write_text(
            json.dumps(existing_lectures, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        print(f"  -> {filename} 完成，新增 {file_added} 条切片。")

    print(f"\n全部 16 份讲义处理完成！本次新增 {total_added} 条切片，lectures_db.json 总计 {len(existing_lectures)} 条。")


if __name__ == "__main__":
    main()
