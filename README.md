# CareerPilot AI 2.0

A career-preparation workspace for resume matching, interview practice, personalized next steps, hybrid retrieval and multimodal document ingestion.

**[View Live Demo](https://careerpilot-ai-three-virid.vercel.app)**

## What's new in 2.0

- **Hybrid retrieval:** semantic vector search and BM25 keyword search are combined with reciprocal-rank fusion (RRF), then optionally reranked with a cross-encoder.
- **Document ingestion:** extract text from PDF, DOCX and TXT files; image files (PNG/JPEG/TIFF/BMP) and scanned PDFs can be processed with Tesseract OCR.
- **Source-aware chat:** retrieved passages are returned as source metadata and the answer includes a basic evidence-overlap indicator.
- **Existing career workflows:** resume/JD analysis, seven-day preparation plans, adaptive interview practice and career coaching remain part of the application.

> OCR note: the Python packages are installed from requirements.txt. The Tesseract system binary is included in the backend Docker image. Local development also requires installing Tesseract and making it available on PATH. OCR quality depends on scan quality and language packs.

## Architecture

React/Vite frontend → FastAPI backend → LangGraph workflows and LLM integration → ChromaDB embeddings + BM25 → reciprocal-rank fusion → cross-encoder reranking.

The frontend can still run in sample-data preview mode. Real AI features require the FastAPI backend, a configured LLM endpoint/model, and persistent storage. The default LLM integration uses Ollama; it is not automatically a hosted cloud model.

## Stack

React · Vite · FastAPI · SQLAlchemy · LangGraph · LangChain · Ollama · ChromaDB · Hugging Face Sentence Transformers · BM25 · Cross-Encoder · Tesseract OCR · PyMuPDF

## Local development

Requires Python 3.11+, Node.js, Ollama, and Tesseract OCR for scanned files/images.

```bash
git clone https://github.com/pallavivhalgade/CareerPilotAI.git
cd CareerPilotAI
cd backend
python -m venv .venv
# activate the virtual environment, then:
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload --port 8000
```

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Set `VITE_API_URL` in the frontend environment to the FastAPI base URL. Set `OLLAMA_BASE_URL`, `OLLAMA_MODEL`, `DATABASE_URL`, `SECRET_KEY`, and `CORS_ORIGINS` in the backend environment.

## Validation

Run backend tests with `pytest` from the backend directory and frontend tests with `npm test` from the frontend directory. No production performance or retrieval-quality claim should be made without running a representative evaluation dataset.

## Deployment

The frontend can be deployed to Vercel. The Python backend must be deployed separately to a Python-compatible host with persistent database/vector storage and an accessible LLM endpoint. Configure the frontend API URL and backend CORS origins accordingly. Do not commit secrets or model credentials.

---
Built by [Pallavi Vholgade](https://github.com/pallavivhalgade).
