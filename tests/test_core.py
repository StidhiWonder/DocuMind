import io
from concurrent.futures import ThreadPoolExecutor

import pytest
from docx import Document
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from documind.ingest import Chunker, DocumentReader
from documind.models import DocuMindError, Passage
from documind.retrieval import Retriever, tokens
from documind.service import DocuMind
from documind.evaluation import Evaluation


@pytest.fixture
def app(tmp_path):
    return DocuMind(tmp_path / "library.db")


def test_text_source(app):
    result=app.ingest("policy.txt",b"Backup retention period is 30 days.")
    answer=app.ask("backup retention")
    assert result["chunks"]==1 and answer.mode=="extractive"
    assert answer.sources[0]["location"]=="lines 1–1" and "30 days" in answer.answer


def test_docx(app):
    # Συνθετικό αρχείο για έλεγχο παραγράφων και πινάκων.
    doc=Document()
    doc.add_paragraph("Annual leave is 25 days.")
    doc.add_table(rows=1,cols=1).cell(0,0).text="Equipment limit: 3 hours"
    buf=io.BytesIO()
    doc.save(buf)
    app.ingest("manual.docx",buf.getvalue())
    assert app.search("annual leave")[0].chunk.location=="paragraph 1"
    assert app.search("equipment limit")[0].chunk.location=="table 1, row 1"


def pdf_bytes(text=None):
    writer=PdfWriter()
    page=writer.add_blank_page(width=612,height=792)
    if text:
        font=DictionaryObject({NameObject("/Type"):NameObject("/Font"),NameObject("/Subtype"):NameObject("/Type1"),NameObject("/BaseFont"):NameObject("/Helvetica")})
        page[NameObject("/Resources")]=DictionaryObject({NameObject("/Font"):DictionaryObject({NameObject("/F1"):font})})
        stream=DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 72 700 Td ({text}) Tj ET".encode())
        page[NameObject("/Contents")]=writer._add_object(stream)
    buf=io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def test_pdf(app):
    app.ingest("backup.pdf",pdf_bytes("Backup retention 30 days"))
    hit=app.search("retention")[0]
    assert hit.chunk.location=="page 1" and "30 days" in hit.chunk.text


def test_blank_pdf():
    with pytest.raises(DocuMindError,match="No readable text"):
        DocumentReader.read("blank.pdf",pdf_bytes())


def test_ocr_hook(monkeypatch):
    monkeypatch.setattr(DocumentReader,"ocr_page",lambda *args:"Scanned invoice total 123")
    p=DocumentReader.read("scan.pdf",pdf_bytes(),ocr=True)
    assert "123" in p[0].text


@pytest.mark.parametrize("name,data",[("x.exe",b"x"),("x.txt",b""),("x.pdf",b"not a PDF"),("x.docx",b"not zip"),("x.txt",b"\xff"),("x.txt",b"   ")])
def test_invalid_document(name,data):
    with pytest.raises(DocuMindError):
        DocumentReader.read(name,data)


def test_overlap():
    p=list(Chunker.split([Passage("page 2"," ".join(map(str,range(20))))],size=8,overlap=2))
    assert p[0].text.split()[-2:]==p[1].text.split()[:2]
    assert p[-1].text.endswith("19") and all(x.location=="page 2" for x in p)


def test_duplicate(app):
    app.ingest("a.txt",b"duplicate text")
    assert app.ingest("b.txt",b"duplicate text")["duplicate"]
    assert len(app.library.list())==1


def test_concurrent_duplicate(app):
    with ThreadPoolExecutor(4) as pool:
        results=list(pool.map(lambda i:app.ingest(f"{i}.txt",b"same content"),range(8)))
    assert sum(not r["duplicate"] for r in results)==1


def test_delete_persistence(app):
    doc=app.ingest("a.txt",b"equipment inventory")
    other=DocuMind(app.library.path)
    assert other.search("inventory")
    assert other.library.remove(doc["id"])
    assert not app.library.chunks() and not app.library.remove(doc["id"])


def test_scope(app):
    d=app.ingest("a.txt",b"annual leave days 25")
    app.ingest("b.txt",b"annual leave days 15")
    assert len(app.search("annual leave",document_id=d["id"]))==1
    assert "25" in app.ask("annual leave",document_id=d["id"]).answer


def test_no_evidence(app):
    app.ingest("a.txt",b"backup retention")
    assert app.ask("volcano").mode=="no_evidence"


def test_empty_library(app):
    assert app.ask("backup").sources==[]


@pytest.mark.parametrize("question,top",[("",5),("x"*2001,5),("abc",0),("abc",11)])
def test_invalid_question(app,question,top):
    with pytest.raises(DocuMindError):
        app.ask(question,top)


def test_greek(app):
    app.ingest("greek.txt","Η κράτηση έχει διάρκεια 3 ώρες.".encode())
    assert app.search("ΚΡΑΤΗΣΗ διάρκεια") and "κρατηση" in tokens("Κράτηση")


def test_rank(app):
    app.ingest("a.txt",b"Backup retention period is thirty days")
    app.ingest("b.txt",b"The support team handles incidents")
    assert app.search("backup retention period")[0].chunk.filename=="a.txt"


def test_eval():
    result=Evaluation.run()
    assert result["questions"]==12 and result["hit_rate"]>=0.9
    assert 0<result["mrr"]<=1


def test_demo_isolated():
    assert "30 days" in Evaluation.demo().answer


def test_filename(app):
    app.ingest("../../hidden.txt",b"safe filename")
    assert app.library.list()[0]["filename"]=="hidden.txt"


def test_sql_parameterization(app):
    app.ingest("x.txt",b"some text")
    assert not app.library.remove("' OR 1=1 --")
    assert len(app.library.list())==1


class FakeEmbedding:
    def __init__(self):
        self.calls=[]

    def encode(self,texts):
        self.calls.append(texts)
        return [[1.,0.] if any(x in t.lower() for x in ["holiday","vacation"]) else [0.,1.] for t in texts]


def test_semantic_and_cache(tmp_path):
    e=FakeEmbedding()
    app=DocuMind(tmp_path/"semantic.db",e)
    app.ingest("leave.txt",b"Vacation allowance is 25 days")
    app.ingest("backup.txt",b"Backup retention 30 days")
    assert app.search("holiday")[0].chunk.filename=="leave.txt"
    app.search("holiday")
    assert len(e.calls)==3 and app.ask("holiday").retrieval=="hybrid"


def test_invalid_vector():
    with pytest.raises(DocuMindError):
        Retriever.cosine([1.],[1.,2.])


@pytest.mark.parametrize("reply,mode",[("Retention is 30 days [1]","ollama"),("Retention is 30 days [9]","extractive"),("No citations","extractive")])
def test_citation_validation(tmp_path,reply,mode):
    class Generator:
        def generate(self,q,sources):
            return reply
    app=DocuMind(tmp_path/"a.db",generator=Generator())
    app.ingest("a.txt",b"Retention is 30 days")
    assert app.ask("retention").mode==mode


def test_generator_error(tmp_path):
    class Generator:
        def generate(self,q,sources):
            raise TimeoutError("secret")
    app=DocuMind(tmp_path/"a.db",generator=Generator())
    app.ingest("a.txt",b"Retention 30 days")
    a=app.ask("retention")
    assert a.mode=="extractive" and "secret" not in a.warning


def test_long_chunk_bound():
    p=list(Chunker.split([Passage("page 1","x"*20000)]))
    assert p and max(len(c.text) for c in p)<=1800


def test_document_limit():
    from documind.ingest import MAX_BYTES
    with pytest.raises(DocuMindError, match="20 MiB"):
        DocumentReader.read("x.txt",b"x"*(MAX_BYTES+1))
