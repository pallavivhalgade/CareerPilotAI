import io
import re
from pathlib import Path

from docx import Document
from PIL import Image
from pypdf import PdfReader


def _ocr_image(data):
    """Extract text from an image. Requires the Tesseract binary on PATH."""
    try:
        import pytesseract
        return pytesseract.image_to_string(Image.open(io.BytesIO(data)))
    except ImportError as exc:
        raise RuntimeError("Image OCR requires pytesseract and the Tesseract OCR application.") from exc
    except Exception as exc:
        raise ValueError("The image could not be processed. Use a PNG or JPEG image.") from exc


def _ocr_pdf(data):
    """OCR scanned PDF pages using PyMuPDF and Tesseract."""
    try:
        import fitz
        import pytesseract
    except ImportError as exc:
        raise RuntimeError("Scanned-PDF OCR requires PyMuPDF, pytesseract and the Tesseract OCR application.") from exc

    text = []
    with fitz.open(stream=data, filetype="pdf") as document:
        for page in document:
            pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
            image = Image.open(io.BytesIO(pixmap.tobytes("png")))
            text.append(pytesseract.image_to_string(image))
    return "\n".join(text)


def extract_upload_details(filename, data):
    """Extract text from digital documents and OCR image/scanned-document inputs."""
    ext = Path(filename or "").suffix.lower()
    if ext in {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}:
        return {"text": _ocr_image(data), "method": "ocr", "pages": 1}

    if ext == ".pdf":
        reader = PdfReader(io.BytesIO(data))
        pages = [(page.extract_text() or "") for page in reader.pages]
        text = "\n".join(pages).strip()
        if len(re.sub(r"\s+", "", text)) >= 40:
            return {"text": text, "method": "pdf-text", "pages": len(pages)}
        ocr_text = _ocr_pdf(data).strip()
        if ocr_text:
            return {"text": ocr_text, "method": "scanned-pdf-ocr", "pages": len(pages)}
        return {"text": text, "method": "pdf-text", "pages": len(pages)}

    if ext == ".docx":
        document = Document(io.BytesIO(data))
        text = "\n".join(paragraph.text for paragraph in document.paragraphs)
        return {"text": text, "method": "docx-text", "pages": None}

    if ext == ".txt":
        return {"text": data.decode("utf-8", "ignore"), "method": "plain-text", "pages": None}

    raise ValueError("Unsupported file type. Upload PDF, DOCX, TXT, PNG, JPEG, TIFF or BMP.")


def extract_upload(filename, data):
    return extract_upload_details(filename, data)["text"]


def chunks(text, size=900, overlap=120):
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    out = []
    step = size - overlap
    for start in range(0, len(text), step):
        out.append(text[start:start + size])
        if start + size >= len(text):
            break
    return out


def extract_requirements(job):
    # Use token boundaries so short terms such as "rag" do not match words like "storage".
    skills = [
        "python", "sql", "django", "fastapi", "machine learning", "deep learning",
        "tensorflow", "pytorch", "scikit-learn", "pandas", "numpy", "rag",
        "agentic ai", "generative ai", "large language models", "llm", "langchain",
        "langgraph", "hugging face", "openai api", "google gemini api", "gemini api",
        "chromadb", "chroma", "faiss", "vector database", "vector databases",
        "embeddings", "semantic search", "hybrid search", "reranking",
        "prompt engineering", "docker", "git", "github", "rest api", "json",
        "nlp", "computer vision", "ocr", "aws", "azure", "gcp", "postgresql", "mongodb",
        "flask", "llamaindex", "llama index", "pymupdf", "tesseract",
    ]
    low = job.lower()
    found = [
        skill for skill in skills
        if re.search(r"(?<![a-z0-9])" + re.escape(skill) + r"(?![a-z0-9])", low)
    ]
    responsibilities = [
        part.strip() for part in re.split(r"[.;]", job) if len(part.strip()) > 30
    ][:12]
    return {"skills": found, "responsibilities": responsibilities}
