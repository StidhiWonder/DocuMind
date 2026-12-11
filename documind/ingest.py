import io
import re
import zipfile
from pathlib import Path

from documind.models import DocuMindError, Passage

MAX_BYTES = 20 * 1024 * 1024
MAX_TEXT = 2_000_000
MAX_PAGES = 300


class DocumentReader:
    @staticmethod
    def read_file(path, ocr=False, language="eng"):
        p = Path(path)
        with p.open("rb") as handle:
            data = handle.read(MAX_BYTES + 1)
        return p.name, data, DocumentReader.read(p.name, data, ocr, language)

    @staticmethod
    def read(name, data, ocr=False, language="eng"):
        if not data or len(data) > MAX_BYTES:
            raise DocuMindError("Document must contain 1 byte to 20 MiB.")
        suffix = Path(name).suffix.lower()
        try:
            if suffix in (".txt", ".md"):
                text = data.decode("utf-8-sig")
                passages = [Passage(f"lines {i+1}–{min(i+30, len(lines))}", "\n".join(lines[i:i+30]))
                            for lines in [text.splitlines()] for i in range(0, len(lines), 30)]
            elif suffix == ".pdf":
                from pypdf import PdfReader
                pdf = PdfReader(io.BytesIO(data))
                if pdf.is_encrypted or len(pdf.pages) > MAX_PAGES:
                    raise DocuMindError("Encrypted PDFs and PDFs over 300 pages are not supported.")
                passages = []
                for i, page in enumerate(pdf.pages):
                    text = page.extract_text() or ""
                    if ocr and not text.strip():
                        text = DocumentReader.ocr_page(data, i, language)
                    passages.append(Passage(f"page {i+1}", text))
            elif suffix == ".docx":
                # Έλεγχος μεγέθους αποσυμπιεσμένου περιεχομένου πριν την ανάγνωση.
                with zipfile.ZipFile(io.BytesIO(data)) as archive:
                    if sum(x.file_size for x in archive.infolist()) > 60 * 1024 * 1024:
                        raise DocuMindError("DOCX expanded size exceeds limit.")
                from docx import Document
                doc = Document(io.BytesIO(data))
                passages = [Passage(f"paragraph {i+1}", p.text) for i, p in enumerate(doc.paragraphs)]
                for i, table in enumerate(doc.tables):
                    for j, row in enumerate(table.rows):
                        passages.append(Passage(f"table {i+1}, row {j+1}", " | ".join(c.text for c in row.cells)))
            else:
                raise DocuMindError("Supported formats: PDF, DOCX, TXT, MD.")
        except DocuMindError:
            raise
        except Exception as exc:
            raise DocuMindError(f"Document extraction failed ({type(exc).__name__}).") from None
        result = [p for p in passages if p.text.strip()]
        if not result:
            raise DocuMindError("No readable text. For scanned PDFs enable optional OCR.")
        if sum(len(p.text) for p in result) > MAX_TEXT:
            raise DocuMindError("Extracted text exceeds the 2 million character limit.")
        return result

    @staticmethod
    def ocr_page(data, index, language):
        import fitz
        import pytesseract
        from PIL import Image
        if not re.fullmatch(r"[a-z]{3}(\+[a-z]{3}){0,3}", language):
            raise DocuMindError("Invalid OCR language code.")
        with fitz.open(stream=data, filetype="pdf") as pdf:
            page = pdf[index]
            scale = min(2, 2400 / max(page.rect.width, page.rect.height))
            pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
            return pytesseract.image_to_string(Image.frombytes("RGB", (pix.width, pix.height), pix.samples),
                                               lang=language, timeout=30)


class Chunker:
    @staticmethod
    def split(passages, size=180, overlap=35):
        if not 0 <= overlap < size <= 500:
            raise ValueError("Invalid chunk settings.")
        for p in passages:
            words = [piece for word in p.text.split() for piece in (word[i:i+100] for i in range(0, len(word), 100))]
            for start in range(0, len(words), size-overlap):
                text = " ".join(words[start:start+size])
                # Περιορισμός μεγέθους κάθε αποσπάσματος για τα μοντέλα.
                if len(text) <= 1800:
                    yield Passage(p.location, text)
                else:
                    for i in range(0, len(text), 1500):
                        yield Passage(p.location, text[i:i+1800])
                if start + size >= len(words):
                    break
