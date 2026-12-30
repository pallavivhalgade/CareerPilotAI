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
    result = extract_requirements("Python, RAG, LangGraph and FastAPI experience")
    assert {"python", "rag", "langgraph", "fastapi"}.issubset(set(result["skills"]))
