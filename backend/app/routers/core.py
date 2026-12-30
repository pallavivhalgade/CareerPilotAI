import json
import time

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Analysis, InterviewSession, Event
from ..schemas import Analyze, InterviewStart, InterviewAnswer, ChatIn
from ..security import current_user
from ..services.parsing import extract_upload_details, extract_requirements
from ..services.guardrails import check_input
from ..services.agents import analyze
from ..services.interview import question, evaluate
from ..services.rag import search, add_text
from ..services.llm import ask
from ..services.hallucination import verify_answer
from ..services.monitor import event

r = APIRouter()


@r.post("/resume/extract")
def extract(file: UploadFile = File(...), user=Depends(current_user)):
    try:
        result = extract_upload_details(file.filename, file.file.read())
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(422, str(exc)) from exc
    text = result["text"]
    ok, message = check_input(text)
    if not ok:
        raise HTTPException(400, message)
    return {
        "text": text,
        "extraction_method": result["method"],
        "pages": result["pages"],
        "characters": len(text),
    }


@r.post("/knowledge/add")
def knowledge(file: UploadFile = File(...), user=Depends(current_user)):
    try:
        result = extract_upload_details(file.filename, file.file.read())
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(422, str(exc)) from exc
    text = result["text"]
    ok, message = check_input(text)
    if not ok:
        raise HTTPException(400, message)
    chunk_count = add_text(text, {"owner": str(user.id), "source": file.filename})
    return {
        "message": "indexed",
        "characters": len(text),
        "chunks": chunk_count,
        "extraction_method": result["method"],
    }


@r.post("/analysis")
def analysis(x: Analyze, db: Session = Depends(get_db), user=Depends(current_user)):
    for value in [x.resume_text, x.job_text]:
        ok, message = check_input(value)
        if not ok:
            raise HTTPException(400, message)
    start = time.perf_counter()
    result = analyze(x.resume_text, x.job_text, owner=str(user.id))
    latency = (time.perf_counter() - start) * 1000
    record = Analysis(
        user_id=user.id,
        resume_text=x.resume_text,
        job_text=x.job_text,
        result_json=json.dumps(result, default=str),
        ats_score=int(result["ats"]["score"]),
    )
    db.add(record)
    db.commit()
    event(db, user.id, "analysis", latency, {"analysis_id": record.id})
    return {"analysis_id": record.id, **result, "latency_ms": round(latency, 2)}


@r.post("/interview/start")
def start(x: InterviewStart, db: Session = Depends(get_db), user=Depends(current_user)):
    prompt = question(x.resume_text, x.job_text, x.difficulty, [], owner=str(user.id))
    session = InterviewSession(
        user_id=user.id,
        resume_text=x.resume_text,
        job_text=x.job_text,
        difficulty=x.difficulty,
        history_json=json.dumps([{"role": "interviewer", "question": prompt}]),
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return {"session_id": session.id, "question": prompt}


@r.post("/interview/answer")
def answer(x: InterviewAnswer, db: Session = Depends(get_db), user=Depends(current_user)):
    session = db.get(InterviewSession, x.session_id)
    if not session or session.user_id != user.id:
        raise HTTPException(404, "Session not found")
    start = time.perf_counter()
    evaluation, latency = evaluate(x.question, x.answer, session.resume_text, session.job_text)
    history = json.loads(session.history_json)
    history += [{"role": "candidate", "question": x.question, "answer": x.answer, "evaluation": evaluation}]
    next_question = question(session.resume_text, session.job_text, session.difficulty, history, owner=str(user.id))
    history.append({"role": "interviewer", "question": next_question})
    session.history_json = json.dumps(history)
    session.turns += 1
    session.total_score = ((session.total_score * (session.turns - 1)) + float(evaluation.get("score", 0))) / session.turns
    db.commit()
    event(db, user.id, "interview_evaluation", latency, {"session_id": session.id, "score": evaluation.get("score", 0)})
    return {"evaluation": evaluation, "next_question": next_question, "average_score": round(session.total_score, 1)}


@r.post("/chat")
def chat(x: ChatIn, user=Depends(current_user)):
    ok, message = check_input(x.query, 4000)
    if not ok:
        raise HTTPException(400, message)
    retrieved = search(x.query + " " + x.job_text[:1000], 6, owner=str(user.id))
    context = [doc.page_content for doc in retrieved]
    answer, latency = ask(
        "Act as a practical career coach. Use the candidate context, target job, and retrieved evidence to answer the question with relevant next steps. Never invent experience or credentials. If the evidence is insufficient, say what is unknown. Cite retrieved sources as [1], [2], etc. Do not invent citations.",
        "Question: {q}\nCandidate resume context: {resume}\nTarget job description: {job}\nRetrieved evidence:\n{e}",
        q=x.query,
        resume=x.resume_text[:12000] or "Not provided",
        job=x.job_text[:12000] or "Not provided",
        e="\n\n".join(f"[{index}] {doc.page_content}" for index, doc in enumerate(retrieved, start=1)) or "No relevant knowledge-base passages found.",
    )
    sources = [
        {
            "id": index,
            "source": doc.metadata.get("citation", "Knowledge base"),
            "chunk": doc.metadata.get("chunk_index"),
            "retrieval_rank": doc.metadata.get("retrieval_rank", index),
        }
        for index, doc in enumerate(retrieved, start=1)
    ]
    return {
        "answer": answer,
        "sources": sources,
        "grounding": verify_answer(answer, context),
        "latency_ms": latency,
    }


@r.get("/dashboard")
def dashboard(db: Session = Depends(get_db), user=Depends(current_user)):
    analyses = db.query(Analysis).filter_by(user_id=user.id).all()
    sessions = db.query(InterviewSession).filter_by(user_id=user.id).all()
    events = db.query(Event).filter_by(user_id=user.id).order_by(Event.id.desc()).limit(50).all()
    return {
        "analyses": len(analyses),
        "avg_ats": round(sum(item.ats_score for item in analyses) / len(analyses), 1) if analyses else 0,
        "interviews": len(sessions),
        "avg_interview": round(sum(item.total_score for item in sessions) / len(sessions), 1) if sessions else 0,
        "recent_events": [
            {"type": item.event_type, "latency_ms": item.latency_ms, "created_at": item.created_at.isoformat()}
            for item in events
        ],
    }


@r.get("/requirements")
def requirements(job: str, user=Depends(current_user)):
    return extract_requirements(job)
