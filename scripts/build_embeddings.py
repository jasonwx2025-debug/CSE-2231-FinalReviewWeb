import json
import os
from pathlib import Path
from dotenv import load_dotenv
from google import genai

PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(dotenv_path=PROJECT_ROOT / ".env", override=True)

OUTPUT_PATH = PROJECT_ROOT / "data" / "lectures_db.json"

SAMPLE_LECTURE_CHUNKS = [
    {
        "id": "lec04-p12",
        "source_file": "Lecture_04_Recurrences.pdf",
        "page_number": 12,
        "topic": "Master Theorem",
        "snippet": (
            "Extended Master Theorem Case 2: For T(n) = aT(n/b) + f(n) with a >= 1, b > 1, "
            "if f(n) = Theta(n^(log_b a) * (log n)^k) for some k >= 0, then "
            "T(n) = Theta(n^(log_b a) * (log n)^(k+1)). Standard Case 2 corresponds to k = 0."
        ),
    },
    {
        "id": "lec04-p15",
        "source_file": "Lecture_04_Recurrences.pdf",
        "page_number": 15,
        "topic": "Master Theorem",
        "snippet": (
            "Recursion Tree Verification: For T(n) = 2T(n/2) + n log n, the recursion tree has "
            "depth log_2 n and per-level work n log n, summing to Theta(n log^2 n)."
        ),
    },
    {
        "id": "lec06-p09",
        "source_file": "Lecture_06_Amortized_Analysis.pdf",
        "page_number": 9,
        "topic": "Amortized Analysis",
        "snippet": (
            "Dynamic Array Doubling (Accounting Method): When array capacity doubles from m to 2m "
            "after m insertions, storing 2 credits per insertion pays O(1) for the current push and "
            "saves 1 credit to cover future copy cost, yielding O(1) amortized cost per operation."
        ),
    },
    {
        "id": "lec08-p11",
        "source_file": "Lecture_08_Heaps_Priority_Queues.pdf",
        "page_number": 11,
        "topic": "Priority Queues",
        "snippet": (
            "Binary Heap Structure and Heap Property: A binary heap is a nearly complete binary tree "
            "stored in a 0-indexed or 1-indexed array. In a min-heap, parent key <= child key for "
            "every non-root node, giving O(1) peek min and O(log n) extract-min / insert."
        ),
    },
    {
        "id": "lec10-p06",
        "source_file": "Lecture_10_Graph_Traversal.pdf",
        "page_number": 6,
        "topic": "Graph Traversal",
        "snippet": (
            "BFS vs DFS on Unweighted Graphs: Breadth-First Search explores vertices level by level "
            "using a FIFO queue and computes shortest-path hop counts from a source in O(|V| + |E|) time "
            "on unweighted graphs; Depth-First Search uses a stack/recursion and classifies back edges "
            "to detect cycles in directed graphs."
        ),
    },
    {
        "id": "lec11-p08",
        "source_file": "Lecture_11_Shortest_Paths.pdf",
        "page_number": 8,
        "topic": "Shortest Paths",
        "snippet": (
            "Dijkstra's algorithm requires non-negative edge weights w(u, v) >= 0 so that "
            "extracting the minimum-distance vertex from the priority queue finalizes its shortest path."
        ),
    },
    {
        "id": "lec12-p14",
        "source_file": "Lecture_12_Minimum_Spanning_Trees.pdf",
        "page_number": 14,
        "topic": "Minimum Spanning Trees",
        "snippet": (
            "Cut Property and Kruskal's Algorithm: For any cut (S, V - S) respecting an edge set A, "
            "a light edge crossing the cut is safe to add to A. Kruskal's algorithm sorts edges by "
            "weight and uses a Disjoint Set with union-by-rank and path compression to add safe edges "
            "in O(|E| log |V|) time."
        ),
    },
    {
        "id": "lec15-p05",
        "source_file": "Lecture_15_Reductions.pdf",
        "page_number": 5,
        "topic": "Graph Reductions",
        "snippet": (
            "Polynomial-Time Reduction Direction (A <=_p B): To prove problem B is at least as hard "
            "as a known hard problem A, construct a polynomial-time transformation mapping any instance x "
            "of A to an instance y of B such that x is a YES-instance of A if and only if y is a "
            "YES-instance of B."
        ),
    },
    {
        "id": "lec15-p10",
        "source_file": "Lecture_15_Reductions.pdf",
        "page_number": 10,
        "topic": "Graph Reductions",
        "snippet": (
            "Independent Set and Clique Complement Equivalence: In an undirected graph G = (V, E), "
            "a subset S of V is an independent set of size k if and only if S is a clique of size k "
            "in the complement graph G_bar = (V, E_bar)."
        ),
    },
]


def main() -> None:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("Missing GEMINI_API_KEY in environment variables.")

    client = genai.Client(api_key=api_key)
    records = []

    for item in SAMPLE_LECTURE_CHUNKS:
        text_to_embed = f"Topic: {item['topic']}\nContent: {item['snippet']}"
        response = client.models.embed_content(
            model="gemini-embedding-001",
            contents=text_to_embed,
        )
        if not response.embeddings or not response.embeddings[0].values:
            raise RuntimeError(f"Failed to generate embedding for chunk {item['id']}")

        records.append(
            {
                **item,
                "embedding": response.embeddings[0].values,
            }
        )

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=2)

    print(f"Wrote {len(records)} lecture chunks to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()