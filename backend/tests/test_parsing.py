from app.services.ats import score
from app.services.parsing import chunks, extract_requirements


def test_chunks_respects_size_and_overlap():
    text = "a" * 2000
    result = chunks(text, size=900, overlap=120)
    assert len(result) == 3
    assert len(result[0]) == 900
    assert result[0][-120:] == result[1][:120]


def test_chunks_empty_text():
    assert chunks("   ") == []


def test_requirements_extracts_genai_terms():
    result = extract_requirements(
        "Python, RAG, LangGraph, FastAPI, prompt engineering, vector databases, OCR"
    )
    assert {
        "python", "rag", "langgraph", "fastapi", "prompt engineering",
        "vector databases", "ocr",
    }.issubset(set(result["skills"]))


def test_requirements_avoids_substring_false_positive():
    result = extract_requirements("Experience managing cloud storage systems")
    assert "rag" not in result["skills"]


def test_ats_score_uses_whole_token_matches_and_returns_evidence():
    result = score(
        "Built a Python API. Used LangGraph for an agent workflow.",
        "Required: Python, LangGraph, RAG.",
    )
    assert result["matched_skills"] == ["python", "langgraph"]
    assert result["missing_skills"] == ["rag"]
    assert "Python API" in result["skill_evidence"]["python"][0]
    assert result["score"] == 67


def test_ats_score_does_not_match_skill_inside_another_word():
    result = score("Managed storage systems.", "Experience with RAG.")
    assert result["matched_skills"] == []
    assert result["missing_skills"] == ["rag"]
    assert result["score"] == 0


def test_ats_score_handles_job_without_detected_skills():
    result = score("A resume with relevant experience.", "A general role description.")
    assert result["score"] == 0
    assert result["matched_skills"] == []
    assert result["missing_skills"] == []
