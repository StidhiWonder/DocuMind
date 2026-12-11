from dataclasses import dataclass


class DocuMindError(Exception):
    pass


@dataclass(frozen=True)
class Passage:
    location: str
    text: str


@dataclass(frozen=True)
class Chunk:
    id: int
    document_id: str
    filename: str
    location: str
    text: str


@dataclass(frozen=True)
class Hit:
    chunk: Chunk
    score: float


@dataclass(frozen=True)
class Answer:
    question: str
    answer: str
    mode: str
    retrieval: str
    sources: list[dict]
    warning: str = ""
    elapsed_ms: float = 0.0
