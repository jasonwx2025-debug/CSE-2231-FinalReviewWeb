import React, { useEffect, useMemo, useState } from "react";
import { MathText } from "./MathText";

interface ProblemCitationItem {
  id: string;
  sourceFile: string;
  pageNumber: number;
  topic: string;
  snippet: string;
}

interface ReviewProblemItem {
  id: string;
  title: string;
  conceptTag: string;
  difficulty: "Easy" | "Medium" | "Hard";
  statement: string;
  relatedCitations: ProblemCitationItem[];
}

interface LectureCitation {
  id: string;
  source_file: string;
  page_number: number;
  topic: string;
  snippet: string;
  score: number;
}

interface ReviewResponse {
  feedback: string;
  is_correct: boolean;
  understanding_score: number;
  cited_ids: string[];
  citations: LectureCitation[];
  error_category: string | null;
  fallback_used: boolean;
}

type StudyMode = "final_review" | "concept_drill";

const API_BASE =
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000/api";

export default function ReviewWorkbench() {
  const [studyMode, setStudyMode] = useState<StudyMode>("final_review");
  const [problems, setProblems] = useState<ReviewProblemItem[]>([]);
  const [selectedTag, setSelectedTag] = useState<string>("All");
  const [activeProblemId, setActiveProblemId] = useState<string>("");

  const [generatedProblem, setGeneratedProblem] =
    useState<ReviewProblemItem | null>(null);
  const [recentGeneratedTitles, setRecentGeneratedTitles] = useState<string[]>(
    []
  );
  const [generating, setGenerating] = useState<boolean>(false);

  const [userStep, setUserStep] = useState<string>("");
  const [loadingProblems, setLoadingProblems] = useState<boolean>(true);
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [reviewResult, setReviewResult] = useState<ReviewResponse | null>(null);

  useEffect(() => {
    let cancelled = false;
    async function fetchProblems() {
      try {
        setLoadingProblems(true);
        setErrorMsg(null);
        const res = await fetch(`${API_BASE}/problems`);
        if (!res.ok) {
          throw new Error(`Failed to load problems (${res.status})`);
        }
        const data = await res.json();
        if (!cancelled) {
          const list: ReviewProblemItem[] = data.problems || [];
          setProblems(list);
          if (list.length > 0) {
            setActiveProblemId(list[0].id);
          }
        }
      } catch (err) {
        if (!cancelled) {
          setErrorMsg(
            err instanceof Error ? err.message : "Unable to reach backend API."
          );
        }
      } finally {
        if (!cancelled) {
          setLoadingProblems(false);
        }
      }
    }
    fetchProblems();
    return () => {
      cancelled = true;
    };
  }, []);

  const conceptTags = useMemo(() => {
    const tags = Array.from(new Set(problems.map((p) => p.conceptTag)));
    return ["All", ...tags];
  }, [problems]);

  const filteredProblems = useMemo(() => {
    if (selectedTag === "All") return problems;
    return problems.filter((p) => p.conceptTag === selectedTag);
  }, [problems, selectedTag]);

  const baseBankProblem = useMemo(() => {
    return (
      filteredProblems.find((p) => p.id === activeProblemId) ||
      filteredProblems[0] ||
      null
    );
  }, [filteredProblems, activeProblemId]);

  const activeProblem = generatedProblem || baseBankProblem;

  const handleSelectProblem = (id: string) => {
    setStudyMode("final_review");
    setGeneratedProblem(null);
    setActiveProblemId(id);
    setUserStep("");
    setReviewResult(null);
    setErrorMsg(null);
  };

  const handleGenerateProblem = async (
    genMode: "variant" | "lecture_drill",
    overrideTag?: string
  ) => {
    if (generating) return;
    try {
      setGenerating(true);
      setErrorMsg(null);
      setReviewResult(null);
      setUserStep("");

      const payload =
        genMode === "variant" && baseBankProblem
          ? {
              mode: "variant",
              concept_tag: baseBankProblem.conceptTag,
              base_problem_id: baseBankProblem.id,
              base_statement: baseBankProblem.statement,
              exclude_titles: recentGeneratedTitles,
            }
          : {
              mode: "lecture_drill",
              concept_tag: overrideTag ?? selectedTag,
              exclude_titles: recentGeneratedTitles,
            };

      const res = await fetch(`${API_BASE}/problems/generate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      if (!res.ok) {
        const errBody = await res.json().catch(() => null);
        throw new Error(
          errBody?.detail || `Failed to generate problem (${res.status})`
        );
      }

      const newProb: ReviewProblemItem = await res.json();
      setGeneratedProblem(newProb);
      setRecentGeneratedTitles((prev) => [...prev.slice(-5), newProb.title]);
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Failed to generate new problem."
      );
    } finally {
      setGenerating(false);
    }
  };

  const handleSwitchMode = (nextMode: StudyMode) => {
    if (nextMode === studyMode) return;
    setStudyMode(nextMode);
    setUserStep("");
    setReviewResult(null);
    setErrorMsg(null);
    if (nextMode === "final_review") {
      setGeneratedProblem(null);
    } else {
      handleGenerateProblem("lecture_drill", selectedTag);
    }
  };

  const handleSubmitStep = async (mode: "hint" | "explain") => {
    if (!activeProblem || !userStep.trim() || submitting) return;

    try {
      setSubmitting(true);
      setErrorMsg(null);
      const res = await fetch(`${API_BASE}/review`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          problem_id: activeProblem.id,
          statement: activeProblem.statement,
          concept_tag: activeProblem.conceptTag,
          mode,
          user_step: userStep.trim(),
        }),
      });

      if (!res.ok) {
        const errBody = await res.json().catch(() => null);
        throw new Error(
          errBody?.detail || `Review request failed (${res.status})`
        );
      }

      const data: ReviewResponse = await res.json();
      setReviewResult(data);
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Failed to submit your step."
      );
    } finally {
      setSubmitting(false);
    }
  };

  const scoreValue = reviewResult?.understanding_score ?? 0;

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white px-6 py-4">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-xl font-bold tracking-tight text-slate-900">
              CSE 2331 Final Review Workbench
            </h1>
            <p className="text-xs text-slate-500">
              Step-by-step Socratic verification grounded in course lecture slides
            </p>
          </div>

          <div className="flex items-center gap-2 rounded-xl bg-slate-100 p-1">
            <button
              onClick={() => handleSwitchMode("final_review")}
              className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold transition ${
                studyMode === "final_review"
                  ? "bg-white text-slate-900 shadow-xs"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              Mode 1: Final Review (HW & Variants)
            </button>
            <button
              onClick={() => handleSwitchMode("concept_drill")}
              className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold transition ${
                studyMode === "concept_drill"
                  ? "bg-white text-blue-700 shadow-xs"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              Mode 2: Conceptional Drill (Lectures)
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto grid max-w-6xl grid-cols-1 gap-6 px-6 py-6 lg:grid-cols-12">
        <aside className="space-y-4 lg:col-span-4">
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
            <label className="mb-2 block text-xs font-semibold uppercase tracking-wider text-slate-500">
              Filter by Concept
            </label>
            <div className="flex flex-wrap gap-1.5">
              {conceptTags.map((tag) => (
                <button
                  key={tag}
                  onClick={() => {
                    setSelectedTag(tag);
                    if (studyMode === "concept_drill") {
                      handleGenerateProblem("lecture_drill", tag);
                    }
                  }}
                  className={`rounded-lg px-2.5 py-1 text-xs font-medium transition ${
                    selectedTag === tag
                      ? "bg-slate-900 text-white"
                      : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                  }`}
                >
                  {tag}
                </button>
              ))}
            </div>
          </div>

          {studyMode === "final_review" ? (
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
              <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-500">
                HW & Review Bank ({filteredProblems.length})
              </h2>

              {loadingProblems ? (
                <p className="text-sm text-slate-500">Loading problems...</p>
              ) : filteredProblems.length === 0 ? (
                <p className="text-sm text-slate-500">No problems found.</p>
              ) : (
                <div className="max-h-[62vh] space-y-2 overflow-y-auto pr-1">
                  {filteredProblems.map((prob) => {
                    const isActive = baseBankProblem?.id === prob.id;
                    return (
                      <button
                        key={prob.id}
                        onClick={() => handleSelectProblem(prob.id)}
                        className={`w-full rounded-lg border p-3 text-left transition ${
                          isActive
                            ? "border-blue-600 bg-blue-50/60"
                            : "border-slate-200 hover:border-slate-300 hover:bg-slate-50"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-xs font-medium text-blue-700">
                            {prob.conceptTag}
                          </span>
                          <span className="rounded bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
                            {prob.difficulty}
                          </span>
                        </div>
                        <p className="mt-1 text-sm font-semibold text-slate-900">
                          {prob.title}
                        </p>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
          ) : (
            <div className="rounded-xl border border-blue-100 bg-blue-50/50 p-4 shadow-xs">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-blue-800">
                Lecture Concept Drill
              </h2>
              <p className="mt-2 text-xs leading-relaxed text-slate-600">
                Questions are synthesized directly from your ingested CSE 2331
                lecture slide decks. Select any concept tag above to focus on a
                specific topic, or drill across the entire syllabus.
              </p>
              <button
                disabled={generating}
                onClick={() => handleGenerateProblem("lecture_drill")}
                className="mt-4 w-full rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white transition hover:bg-blue-700 disabled:opacity-50"
              >
                {generating
                  ? "Generating from Lectures..."
                  : "Draw Random Concept Question"}
              </button>
            </div>
          )}
        </aside>

        <section className="space-y-4 lg:col-span-8">
          {errorMsg && (
            <div className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">
              {errorMsg}
            </div>
          )}

          {generating ? (
            <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500 shadow-xs">
              Synthesizing a fresh CSE 2331 problem grounded in course material...
            </div>
          ) : activeProblem ? (
            <>
              <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="rounded-md bg-blue-50 px-2.5 py-0.5 text-xs font-semibold text-blue-700">
                      {activeProblem.conceptTag}
                    </span>
                    <span className="rounded bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-600">
                      {activeProblem.difficulty}
                    </span>
                    {generatedProblem && (
                      <span className="rounded-md bg-purple-50 px-2 py-0.5 text-xs font-semibold text-purple-700">
                        {studyMode === "variant" ||
                        generatedProblem.id.startsWith("var-")
                          ? "AI Exam Variant"
                          : "AI Lecture Drill"}
                      </span>
                    )}
                  </div>

                  <div className="flex items-center gap-2">
                    {studyMode === "final_review" && generatedProblem && (
                      <button
                        onClick={() => {
                          setGeneratedProblem(null);
                          setUserStep("");
                          setReviewResult(null);
                        }}
                        className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                      >
                        Back to Original HW
                      </button>
                    )}

                    {studyMode === "final_review" ? (
                      <button
                        disabled={generating || !baseBankProblem}
                        onClick={() => handleGenerateProblem("variant")}
                        className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-slate-800 disabled:opacity-50"
                      >
                        Generate Similar Variant
                      </button>
                    ) : (
                      <button
                        disabled={generating}
                        onClick={() => handleGenerateProblem("lecture_drill")}
                        className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-slate-800 disabled:opacity-50"
                      >
                        Next Concept Question
                      </button>
                    )}
                  </div>
                </div>

                <h2 className="text-lg font-bold text-slate-900">
                  {activeProblem.title}
                </h2>
                <MathText
                  content={activeProblem.statement}
                  className="mt-3 leading-relaxed text-slate-700"
                />
              </div>

              <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
                <div className="mb-2 flex items-center justify-between">
                  <label
                    htmlFor="user-step"
                    className="text-sm font-semibold text-slate-800"
                  >
                    Your Reasoning Step
                  </label>
                  <span className="text-xs text-slate-400">
                    {userStep.length} / 500
                  </span>
                </div>
                <textarea
                  id="user-step"
                  rows={4}
                  maxLength={500}
                  value={userStep}
                  onChange={(e) => setUserStep(e.target.value)}
                  placeholder="Write your current derivation, recurrence case choice, or complexity argument..."
                  className="w-full rounded-lg border border-slate-300 p-3 text-sm text-slate-900 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
                />

                <div className="mt-4 flex flex-wrap items-center gap-3">
                  <button
                    disabled={submitting || !userStep.trim()}
                    onClick={() => handleSubmitStep("hint")}
                    className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white transition hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    {submitting ? "Evaluating..." : "Get Step Hint"}
                  </button>
                  <button
                    disabled={submitting || !userStep.trim()}
                    onClick={() => handleSubmitStep("explain")}
                    className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-700 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    Explain Full Solution
                  </button>
                </div>
              </div>

              {reviewResult && (
                <div className="space-y-4 rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        className={`rounded-full px-3 py-1 text-xs font-semibold ${
                          reviewResult.is_correct
                            ? "bg-emerald-100 text-emerald-800"
                            : "bg-amber-100 text-amber-800"
                        }`}
                      >
                        {reviewResult.is_correct
                          ? "Step Verified"
                          : "Needs Revision"}
                      </span>

                      {reviewResult.error_category && (
                        <span className="rounded-full bg-rose-50 px-3 py-1 text-xs font-medium text-rose-700 ring-1 ring-rose-200">
                          {reviewResult.error_category}
                        </span>
                      )}

                      {reviewResult.fallback_used && (
                        <span className="rounded-full bg-slate-100 px-3 py-1 text-xs font-medium text-slate-600">
                          Low Lecture Match (Fallback)
                        </span>
                      )}
                    </div>

                    <div className="flex items-center gap-2">
                      <span className="text-xs font-medium text-slate-500">
                        Understanding Score
                      </span>
                      <span
                        className={`rounded-lg px-2.5 py-1 text-sm font-bold tabular-nums ${
                          scoreValue >= 80
                            ? "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200"
                            : scoreValue >= 50
                            ? "bg-amber-50 text-amber-700 ring-1 ring-amber-200"
                            : "bg-rose-50 text-rose-700 ring-1 ring-rose-200"
                        }`}
                      >
                        {scoreValue}%
                      </span>
                    </div>
                  </div>

                  <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
                    <div
                      className={`h-full transition-all duration-300 ${
                        scoreValue >= 80
                          ? "bg-emerald-500"
                          : scoreValue >= 50
                          ? "bg-amber-500"
                          : "bg-rose-500"
                      }`}
                      style={{
                        width: `${Math.max(0, Math.min(100, scoreValue))}%`,
                      }}
                    />
                  </div>

                  <MathText
                    content={reviewResult.feedback}
                    className="text-sm leading-relaxed text-slate-800"
                  />

                  {reviewResult.citations.length > 0 && (
                    <div className="border-t border-slate-100 pt-4">
                      <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">
                        Grounded Lecture Citations
                      </h3>
                      <div className="space-y-2">
                        {reviewResult.citations.map((cit) => {
                          const isHighlighted = reviewResult.cited_ids.includes(
                            cit.id
                          );
                          return (
                            <div
                              key={cit.id}
                              className={`rounded-lg border p-3 text-xs ${
                                isHighlighted
                                  ? "border-blue-300 bg-blue-50/50"
                                  : "border-slate-200 bg-slate-50"
                              }`}
                            >
                              <div className="flex items-center justify-between font-semibold text-slate-700">
                                <span>
                                  {cit.source_file} — Page {cit.page_number} (
                                  {cit.topic})
                                </span>
                                <span className="text-slate-400">
                                  Score: {cit.score.toFixed(3)}
                                </span>
                              </div>
                              <MathText
                                content={cit.snippet}
                                className="mt-1.5 leading-relaxed text-slate-600"
                              />
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  )}
                </div>
              )}
            </>
          ) : (
            !loadingProblems && (
              <div className="rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-500">
                Select a problem from the left panel to begin.
              </div>
            )
          )}
        </section>
      </main>
    </div>
  );
}
