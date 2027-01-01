# CareerPilot AI 2.0

**GenAI-powered career assistant with resume intelligence, hybrid retrieval, and agent-driven preparation workflows.**

Compare a resume with a job description, identify skill gaps, practice interviews, and generate personalized preparation plans. The hosted path uses Groq and Neon; the full local Python stack supports LangGraph, ChromaDB, BM25, semantic embeddings, reciprocal rank fusion and cross-encoder reranking.

**[View Live Demo](https://careerpilot-ai-three-virid.vercel.app)**

![CareerPilot AI preview](docs/images/careerpilot-preview.png)

<a id="system-architecture"></a>
## 🏗️ System Architecture

The hosted Vercel application and the separate Python backend are two supported execution paths. They share the career-assistant interface, but use different retrieval and model services. Sample-data browsing is explicitly separate from live AI inference.

```mermaid
flowchart TD
    U["Resume, job description and practice answers"] --> UI["React / Vite workspace"]
    UI --> DEMO["Sample-data browsing mode"]
    UI -->|Default hosted API| OCR["Browser document extraction: PDF.js / Tesseract.js"]
    OCR --> HOST["Vercel API: auth, validation and rate limiting"]
    UI --> HOST
    HOST --> NEON[("Neon PostgreSQL: owner-scoped records")]
    HOST --> LEX["BM25 + TF-IDF cosine rank fusion"]
    NEON --> LEX
    LEX --> GROQ["Groq LLM: structured plans and answers"]
    GROQ --> UI
    UI -. "VITE_API_URL for local service" .-> API["FastAPI: document parsing and auth"]
    API --> SQL[("Application database")]
    API --> GRAPH["LangGraph: ATS, gaps, evidence, plan, validation"]
    GRAPH --> RAG["Chroma embeddings + per-user BM25"]
    RAG --> FUSE["Reciprocal rank fusion + cross-encoder"]
    FUSE --> OLLAMA["Ollama via LangChain"]
    OLLAMA --> GRAPH
    GRAPH --> API
    API --> UI
    class U entry
    class UI,OCR,HOST,LEX,API,GRAPH,RAG,FUSE process
    class SQL,NEON,GROQ,OLLAMA system
    class DEMO output
    classDef entry fill:#EAF2FF,stroke:#5275AD,color:#1E3556
    classDef process fill:#F0EBFA,stroke:#8870B2,color:#3B2856
    classDef system fill:#FFF2DA,stroke:#AA8440,color:#51401E
    classDef output fill:#E3F4EC,stroke:#4C8A72,color:#234C3B
```

<details>
<summary><strong>Follow the implementation</strong></summary>

| Stage | Source |
| --- | --- |
| Frontend API routing | [frontend/src/lib/api.js](frontend/src/lib/api.js) |
| Browser document extraction | [frontend/src/lib/document.js](frontend/src/lib/document.js) |
| Hosted authentication and throttling | [frontend/server/auth.js](frontend/server/auth.js) |
| Hosted lexical retrieval and Groq workflows | [frontend/server/cloud-ai.js](frontend/server/cloud-ai.js) |
| Hosted owner-scoped storage | [frontend/server/database.js](frontend/server/database.js) |
| Local AI endpoints | [backend/app/routers/core.py](backend/app/routers/core.py) |
| Local agent workflow | [backend/app/services/agents.py](backend/app/services/agents.py) |
| Local hybrid retrieval | [backend/app/services/rag.py](backend/app/services/rag.py) · [fusion helpers](backend/app/services/retrieval.py) |
| Local model integration | [backend/app/services/llm.py](backend/app/services/llm.py) |

</details>

## Features

- **Resume analysis** — Compare your experience with a job description and identify skill gaps.
- **Preparation plans** — Get a focused seven-day learning plan.
- **Interview practice** — Answer role-specific questions and review feedback.
- **Career coach** — Ask questions using your resume and target role as context.

## CareerPilot AI 2.0 upgrade

- **Document intelligence:** accepts PDF, DOCX, TXT, PNG, JPEG and WebP. Scanned PDF pages and images use local English Tesseract OCR; digital pages use embedded text. Review OCR results before analysis. Uploads are limited to 5 MB, PDFs to 12 pages and extracted text to 50,000 characters.
- **Advanced hybrid RAG:** word-aware chunking, Chroma vector search, per-user BM25 indices, reciprocal rank fusion, and cross-encoder reranking. Retrieved results are filtered by owner before use, including during fallback. Existing indexed chunks remain readable; re-index a document to apply new chunk boundaries.
- **Grounded coaching:** numbered retrieved passages and source excerpts appear in chat. The existing evidence-overlap indicator remains a lexical heuristic, not a guarantee of factual accuracy.
- **Resilient agent workflow:** validates the seven-day plan schema and explicitly identifies a deterministic template fallback when the LLM is unavailable or returns invalid output.
- **Evaluation:** the offline tests exercise real local OCR when installed, concurrent DOCX uploads, limits, fusion, tenant visibility, schema validation, and labeled Recall@k / reciprocal rank metrics. They do not measure live embedding quality or guarantee hallucination prevention.

### Release verification

The [2.0 release PR](https://github.com/pallavivhalgade/CareerPilotAI/pull/2) was merged on 31 December 2026 and records these checks: 18 backend tests, 8 hosted auth tests, 4 cloud workflow tests, 16 browser workspace tests and an actual scanned-image OCR check passed. Four neural retrieval/reranking samples passed. The release report also records live Groq/Neon preview and production smoke tests covering sign-in, ingestion, source-grounded chat, planning, interviews, persistence and cross-user denial.

These are recorded release checks, not fresh test results from the documentation edit. The repository currently has no GitHub Actions run on main; the reported local/browser tests and deployment smoke checks are separate evidence. Model quality across real-world inputs has not been comprehensively benchmarked.

### OCR setup and offline checks

The Docker backend installs Tesseract and English language data. For local Windows setup, install Tesseract OCR and put its installation directory on PATH; confirm with `tesseract --version`. Installing Tesseract is optional for digital documents, but required for scanned PDFs and images. No external OCR service or paid key is needed.

From `backend/`, after installing `requirements.txt`:

```bash
python -m unittest discover -s tests -p test_upgrade.py -v
python -m pytest tests
```

### Hosted AI and local neural RAG

The Vercel deployment now supports real Groq responses with Neon-backed user accounts, knowledge passages, resume analyses and interview sessions. The hosted path extracts TXT, DOCX, PDF and scanned documents in the browser with PDF.js and Tesseract.js; only submitted text is sent to the API. Resume analysis, interview scoring and career chat use the configured Groq model. The hosted RAG path uses BM25 and TF-IDF cosine rank fusion with numbered excerpts; it is **lexical**, not the neural embedding/cross-encoder retrieval available in the full Python stack. Grounding scores are heuristic.

Set `GROQ_API_KEY` as a sensitive server-only Vercel variable for Preview and Production (never `VITE_*`); optionally set `GROQ_MODEL` (default `openai/gpt-oss-20b`). Redeploy after changing environment variables. The database must have `DATABASE_URL` and a strong `SECRET_KEY`. The `/api/health` route checks database reachability and whether the configured Groq model appears in the provider's model list. A successful actual chat or analysis request is still required to prove inference; missing keys and provider failures are reported explicitly. Model routes require sign-in and are rate limited. User-submitted text may be sent to Groq for inference.

The Python backend remains the full local option for neural hybrid retrieval, cross-encoder reranking, Ollama and Chroma. To use it on a separate authorized host, set `VITE_API_URL`, server-side `SECRET_KEY`, allowed frontend CORS origins, `OLLAMA_BASE_URL` and persistent database/Chroma storage. Do not expose Ollama directly.

Local verification: `npm run test:auth`, `npm run test:cloud`, and `npm test` (Playwright). The cloud workflow tests use deterministic model doubles. The browser OCR test uses an actual scanned-image fixture and verifies no file upload to the backend. These tests do not establish live model quality.


## Tech Stack

**Hosted:** React · Vite · Vercel · Neon PostgreSQL · Groq · BM25/TF-IDF · browser OCR

**Full local Python stack:** FastAPI · SQLite · Ollama · LangChain · LangGraph · ChromaDB · semantic embeddings · BM25 · cross-encoder reranking · Tesseract OCR

## Project Structure

```text
CareerPilotAI/
├── frontend/             # React interface, Vercel account API, and tests
├── backend/              # API, AI workflows, and backend tests
├── docs/                 # Preview image
├── fine_tuning/          # Optional experiment notes
├── setup_windows.ps1     # Install dependencies
├── run_windows.ps1       # Start local services
└── docker-compose.yml    # Local Docker configuration
```

## Run Locally

Requires **Python 3.12**, **Node.js 22.12+**, and **Ollama**. Keep Ollama running.

```powershell
git clone https://github.com/pallavivhalgade/CareerPilotAI.git
cd CareerPilotAI
powershell -ExecutionPolicy Bypass -File .\setup_windows.ps1
ollama pull llama3.2:3b
powershell -ExecutionPolicy Bypass -File .\run_windows.ps1
```

**App:** http://localhost:5173 · **API docs:** http://localhost:8000/docs

Configuration examples: [backend](backend/.env.example) · [frontend](frontend/.env.example).

## Deployment

The frontend is hosted on **Vercel**. Use `frontend` as the root directory, `npm run build` as the build command, and `dist` as the output directory.

Hosted accounts use Neon Postgres (`DATABASE_URL`) and a server-only `SECRET_KEY`. Add `GROQ_API_KEY` to enable hosted AI, or configure a separate Python API for the full local neural RAG stack. Demo mode uses sample data.

---

## About the developer

Built by **Pallavi Vholgade**. Explore my AI / ML projects, experience, and skills in my [portfolio](https://pallavi-portfolio-preview.vercel.app).

[LinkedIn](https://www.linkedin.com/in/pallavi-vholgade-05565b24b) · [Email](mailto:vhalgadepallavi45@gmail.com)
