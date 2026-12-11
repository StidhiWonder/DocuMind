import logging
import re
from pathlib import PureWindowsPath
from threading import RLock
from time import perf_counter

from documind.evidence import EvidenceSelector

from documind.ingest import Chunker, DocumentReader
from documind.models import Answer, DocuMindError
from documind.retrieval import Retriever
from documind.store import Library

LOG = logging.getLogger(__name__)


class DocuMind:
    def __init__(self, path, embedder=None, generator=None):
        self.library = Library(path)
        self.retriever = Retriever(embedder)
        self.generator = generator
        self.lock = RLock()

    def ingest(self, name, data, ocr=False, language="eng"):
        name = PureWindowsPath(name.replace("/", "\\")).name
        if not name or len(name)>240 or any(ord(c)<32 for c in name):
            raise DocuMindError("Invalid document name.")
        return self.library.add(name, data, Chunker.split(DocumentReader.read(name,data,ocr,language)))

    def import_file(self, path, ocr=False, language="eng"):
        name, data, passages = DocumentReader.read_file(path,ocr,language)
        return self.library.add(name,data,Chunker.split(passages))

    def search(self, question, top=5, document_id=None, relative_min=0.0, mode="auto"):
        with self.lock:
            return self.retriever.search(self.library.chunks(document_id),question,top,relative_min,mode)

    def ask(self, question, top=5, document_id=None, relative_min=0.0, mode="auto", compact=False):
        started = perf_counter()
        with self.lock:
            hits = self.search(question,top,document_id,relative_min,mode)
            sources = [{"number":i+1,"chunk_id":h.chunk.id,"document_id":h.chunk.document_id,
                        "filename":h.chunk.filename,"location":h.chunk.location,"text":h.chunk.text,"score":h.score}
                       for i,h in enumerate(hits)]
            retrieval = "hybrid" if self.retriever.embedder and mode != "lexical" else "lexical"
            def elapsed():
                return round((perf_counter() - started) * 1000, 2)
            if not sources:
                LOG.info("Question answered mode=no_evidence")
                return Answer(question,"No matching evidence found in the selected documents.","no_evidence",retrieval,[],elapsed_ms=elapsed())
            if compact:
                for source in sources:
                    source["snippet"] = EvidenceSelector.snippet(question, source["text"], self.retriever.embedder if retrieval == "hybrid" else None)
            extract = "\n\n".join(f'[{s["number"]}] {s.get("snippet", s["text"])}' for s in sources)
            warning = "Extractive evidence, not a generated answer."
            if self.generator:
                try:
                    answer = self.generator.generate(question,sources)
                    refs = {int(x) for x in re.findall(r"\[(\d+)\]",answer)} if isinstance(answer,str) else set()
                    if not refs or not refs.issubset(set(range(1,len(sources)+1))) or len(answer)>12000:
                        raise DocuMindError("Generated citations missing or invalid.")
                    LOG.info("Question answered mode=ollama sources=%d",len(sources))
                    return Answer(question,answer,"ollama",retrieval,sources,
                                  "Generated answer; verify claims against cited evidence. Citation IDs are checked, not factual entailment.",elapsed())
                except Exception as exc:
                    warning = f"Local generation unavailable or invalid ({type(exc).__name__}); showing evidence instead."
            LOG.info("Question answered mode=extractive sources=%d",len(sources))
            return Answer(question,extract,"extractive",retrieval,sources,warning,elapsed())
