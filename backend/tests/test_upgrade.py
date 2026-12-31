"""Offline tests: no LLM, database, or downloaded embedding model required."""
import io
import shutil
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import patch

from docx import Document
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfWriter

from app.services.parsing import DocumentError, chunks, extract_document, extract_requirements
from app.services.plan_validation import valid_plan
from app.services.retrieval import reciprocal_rank_fusion, visible, tokens
from app.services.retrieval_eval import ranking_metrics


class UpgradeTests(unittest.TestCase):
    def test_text_and_concurrent_docx(self):
        self.assertEqual(extract_document('resume.txt', b'Python developer')['text'], 'Python developer')

        def read_doc(text):
            doc = Document()
            doc.add_paragraph(text)
            buf = io.BytesIO()
            doc.save(buf)
            return extract_document('resume.docx', buf.getvalue())['text']

        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(list(pool.map(read_doc, ['Python', 'SQL', 'FastAPI', 'Docker'])),
                             ['Python', 'SQL', 'FastAPI', 'Docker'])

    def test_bad_uploads(self):
        for name, data in [('bad.exe', b'bad'), ('bad.pdf', b'bad'), ('blank.txt', b' '), ('huge.txt', b'x' * (5 * 1024 * 1024 + 1))]:
            with self.subTest(name=name), self.assertRaises(DocumentError):
                extract_document(name, data)

    def test_page_limit(self):
        writer = PdfWriter()
        for _ in range(13):
            writer.add_blank_page(width=600, height=800)
        buf = io.BytesIO()
        writer.write(buf)
        with self.assertRaisesRegex(DocumentError, 'at most'):
            extract_document('long.pdf', buf.getvalue())

    def test_ocr_unavailable(self):
        image = Image.new('RGB', (100, 100), 'white')
        buffer = io.BytesIO()
        image.save(buffer, format='PNG')
        with patch('app.services.parsing.shutil.which', return_value=None):
            with self.assertRaisesRegex(DocumentError, 'Tesseract'):
                extract_document('scan.png', buffer.getvalue())

    @unittest.skipUnless(shutil.which('tesseract'), 'Tesseract not installed')
    def test_real_image_and_scanned_pdf_ocr(self):
        try:
            font = ImageFont.truetype('DejaVuSans.ttf', 46)
        except OSError:
            self.skipTest('Readable test font is unavailable')
        image = Image.new('RGB', (1100, 450), 'white')
        ImageDraw.Draw(image).text((50, 50), 'Python developer SQL', font=font, fill='black')
        for ext, image_format in [('png', 'PNG'), ('pdf', 'PDF')]:
            with self.subTest(ext=ext):
                buffer = io.BytesIO()
                image.save(buffer, format=image_format)
                result = extract_document('scan.' + ext, buffer.getvalue())
                self.assertEqual(result['method'], 'ocr')
                self.assertEqual(result['ocr_pages'], [1])
                self.assertIn('Python developer SQL', result['text'])

    def test_chunk_boundaries_and_invalid_options(self):
        result = chunks('a word ' * 150, size=70, overlap=10)
        self.assertTrue(all(len(piece) <= 70 for piece in result))
        self.assertTrue(all(piece for piece in result))
        with self.assertRaises(ValueError):
            chunks('test', size=10, overlap=10)

    def test_skill_word_boundaries(self):
        self.assertEqual(extract_requirements('PostgreSQL and confidential storage')['skills'], ['postgresql'])
        self.assertEqual(tokens('Python, C++, SQL'), ['python', 'c++', 'sql'])

    def test_fusion_promotes_agreement(self):
        a, b, c = (SimpleNamespace(page_content=x) for x in 'abc')
        fused = reciprocal_rank_fusion([[a, b], [c, b]])
        self.assertEqual(fused[0], b)
        self.assertEqual(len(fused), 3)

    def test_public_source_cannot_be_spoofed(self):
        document = lambda **meta: SimpleNamespace(metadata=meta)
        self.assertFalse(visible(document(owner='22', source='built-in career knowledge'), '11'))
        self.assertTrue(visible(document(source='built-in career knowledge'), '11'))
        self.assertTrue(visible(document(owner='11', source='resume'), '11'))
        self.assertFalse(visible(document(owner='11', source='resume'), None))

    def test_plan_validation(self):
        day = {'focus':'SQL','why':'Job requirement','deliverable':'Query','interview_prompt':'Explain joins','tasks':['Read','Practice']}
        self.assertTrue(valid_plan([day] * 7))
        self.assertFalse(valid_plan([{'focus': 'SQL'}] * 7))
        self.assertFalse(valid_plan([{**day, 'tasks': 'oops'}] * 7))

    def test_ranking_metrics(self):
        self.assertEqual(ranking_metrics(['wrong', 'right', 'other'], ['right', 'missing'], 2),
                         {'recall_at_k': .5, 'reciprocal_rank': .5})
        self.assertEqual(ranking_metrics(['wrong'], ['right'])['reciprocal_rank'], 0)


if __name__ == '__main__':
    unittest.main()
