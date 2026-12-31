"""Bounded, request-local text and OCR extraction for career documents."""
import io
import re
import shutil
import subprocess
import time
import zipfile
from pathlib import Path
from contextlib import closing

from docx import Document
from pypdf import PdfReader
from PIL import Image, ImageOps

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_PAGES = 12
MAX_PIXELS = 16_000_000
MAX_TEXT = 50_000
MAX_OCR_SECONDS = 45
SUPPORTED = {'.pdf', '.docx', '.txt', '.png', '.jpg', '.jpeg', '.webp'}


class DocumentError(ValueError):
    """An invalid or unreadable user document."""


def _ocr(image, deadline):
    if image.width * image.height > MAX_PIXELS:
        raise DocumentError('Image is too large. Use a smaller scan.')
    executable = shutil.which('tesseract')
    if not executable:
        raise DocumentError('Scanned document OCR is unavailable. Install Tesseract or paste the text.')
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise DocumentError('OCR time limit exceeded. Upload fewer pages.')
    image = ImageOps.exif_transpose(image).convert('RGB')
    buffer = io.BytesIO()
    image.save(buffer, format='PNG')
    try:
        result = subprocess.run(
            [executable, 'stdin', 'stdout', '-l', 'eng', '--psm', '3'],
            input=buffer.getvalue(), capture_output=True,
            timeout=min(20, remaining), check=True,
        )
    except (subprocess.SubprocessError, OSError) as exc:
        raise DocumentError('OCR could not read this scan. Try a clearer image or paste the text.') from exc
    return result.stdout.decode('utf-8', 'replace').strip()


def extract_document(filename, data):
    ext = Path(filename or '').suffix.lower()
    if ext not in SUPPORTED:
        raise DocumentError('Choose a PDF, DOCX, TXT, PNG, JPEG, or WebP file.')
    if not data or len(data) > MAX_UPLOAD_BYTES:
        raise DocumentError('Choose a non-empty document under 5 MB.')
    deadline = time.monotonic() + MAX_OCR_SECONDS
    ocr_pages = []
    pages = []
    try:
        if ext == '.pdf':
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                raise DocumentError('Password-protected PDFs are not supported.')
            if len(reader.pages) > MAX_PAGES:
                raise DocumentError(f'PDFs must contain at most {MAX_PAGES} pages.')
            # Only render pages that lack enough machine-readable text.
            for index, page in enumerate(reader.pages):
                text = page.extract_text() or ''
                if len(re.sub(r'\W', '', text)) < 20:
                    import pypdfium2 as pdfium
                    with pdfium.PdfDocument(data) as pdf:
                        with closing(pdf[index]) as scanned:
                            width, height = scanned.get_size()
                            if width <= 0 or height <= 0:
                                raise DocumentError('Invalid PDF page dimensions.')
                            scale = min(2.5, (MAX_PIXELS / (width * height)) ** .5 * .98)
                            with closing(scanned.render(scale=scale)) as bitmap:
                                text = _ocr(bitmap.to_pil(), deadline) or text
                    ocr_pages.append(index + 1)
                pages.append(text)
        elif ext == '.docx':
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                if sum(x.file_size for x in archive.infolist()) > 30 * 1024 * 1024 or len(archive.infolist()) > 2000:
                    raise DocumentError('Expanded DOCX is too large.')
            doc = Document(io.BytesIO(data))
            pages = [p.text for p in doc.paragraphs]
            pages.extend(' | '.join(cell.text for cell in row.cells)
                         for table in doc.tables for row in table.rows)
        elif ext == '.txt':
            pages = [data.decode('utf-8-sig')]
        else:
            with Image.open(io.BytesIO(data)) as image:
                if image.format not in {'PNG', 'JPEG', 'WEBP'}:
                    raise DocumentError('Unsupported image format.')
                if getattr(image, 'n_frames', 1) != 1:
                    raise DocumentError('Upload a single-page image.')
                pages = [_ocr(image, deadline)]
            ocr_pages.append(1)
    except DocumentError:
        raise
    except Exception as exc:
        raise DocumentError('Could not read this document. Check the file and try again.') from exc
    text = '\n'.join(pages).strip()
    if not text:
        raise DocumentError('No readable text found. Try a clearer scan or paste the text.')
    if len(text) > MAX_TEXT:
        raise DocumentError('Extracted text is too long. Upload a shorter document.')
    return {'text': text, 'method': 'ocr' if ocr_pages else 'text', 'ocr_pages': ocr_pages}


def extract_upload(filename, data):
    """Backwards-compatible text-only interface."""
    return extract_document(filename, data)['text']


def chunks(text, size=900, overlap=120):
    if size <= 0 or not 0 <= overlap < size:
        raise ValueError('Require 0 <= overlap < size')
    text = re.sub(r'\s+', ' ', text).strip()
    out = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            boundary = text.rfind(' ', start + size // 2, end)
            if boundary > start + overlap:
                end = boundary
        out.append(text[start:end].strip())
        if end == len(text):
            break
        start = end - overlap
    return out


def extract_requirements(job):
    skills=['python','sql','django','fastapi','machine learning','deep learning','tensorflow','pytorch','scikit-learn','pandas','numpy','rag','agentic ai','generative ai','llm','langchain','langgraph','hugging face','openai api','chromadb','docker','git','rest api','nlp','computer vision','aws','azure','gcp','postgresql','mongodb']
    found=[s for s in skills if re.search(r'(?<![\w])' + re.escape(s) + r'(?![\w])', job.lower())]
    return {'skills':found,'responsibilities':[x.strip() for x in re.split(r'[.;]',job) if len(x.strip())>30][:12]}
