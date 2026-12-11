import base64
import binascii
import hmac
import logging
from dataclasses import asdict
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field

from documind import __version__
from documind.models import DocuMindError

LOG = logging.getLogger(__name__)


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    top: int = Field(default=5, ge=1, le=10)
    document_id: str | None = Field(default=None, max_length=64)
    relative_min: float = Field(default=0, ge=0, le=1)
    mode: Literal["auto", "lexical", "hybrid"] = "auto"
    compact: bool = False


class Upload(BaseModel):
    filename: str = Field(min_length=1, max_length=240)
    content_base64: str = Field(max_length=28_000_000)
    ocr: bool = False
    language: str = Field(default="eng", max_length=16)


class BodyLimit:
    def __init__(self, app, limit=29_000_000):
        self.app, self.limit = app, limit

    async def __call__(self, scope, receive, send):
        # Περιορισμός πραγματικών bytes ακόμα και χωρίς Content-Length.
        if scope["type"] != "http" or scope["method"] not in ("POST", "PUT", "PATCH"):
            return await self.app(scope, receive, send)
        body = bytearray()
        while True:
            msg = await receive()
            if msg["type"] == "http.disconnect":
                return
            body.extend(msg.get("body", b""))
            if len(body) > self.limit:
                return await JSONResponse({"detail":"Request too large."},413)(scope,receive,send)
            if not msg.get("more_body"):
                break
        async def replay():
            return {"type":"http.request","body":bytes(body),"more_body":False}
        return await self.app(scope,replay,send)


def create_app(service, key):
    if not key or len(key)<16:
        raise DocuMindError("DOCUMIND_API_KEY must contain at least 16 characters.")
    app = FastAPI(title="DocuMind",version=__version__,redoc_url=None)
    app.add_middleware(BodyLimit)

    def authorize(x_api_key: str = Header(default="")):
        if not hmac.compare_digest(x_api_key.encode(),key.encode()):
            raise HTTPException(401,"Unauthorized")

    protected = [Depends(authorize)]

    @app.exception_handler(DocuMindError)
    async def safe_error(request: Request, exc: DocuMindError):
        LOG.warning("Request rejected type=%s",type(exc).__name__)
        return JSONResponse({"detail":str(exc)},400)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError):
        return JSONResponse({"detail":"Invalid request fields or size."},422)

    @app.get("/health")
    def health():
        return {"status":"ok","version":__version__}

    @app.get("/documents",dependencies=protected)
    def documents():
        return service.library.list()

    @app.post("/documents",dependencies=protected,status_code=201)
    def ingest(item: Upload):
        try:
            data = base64.b64decode(item.content_base64,validate=True)
        except (ValueError,binascii.Error):
            raise DocuMindError("Invalid base64 document.") from None
        return service.ingest(item.filename,data,item.ocr,item.language)

    @app.delete("/documents/{document_id}",dependencies=protected)
    def remove(document_id: str):
        if not service.library.remove(document_id):
            raise HTTPException(404,"Document not found")
        return {"removed":True}

    @app.post("/search",dependencies=protected)
    def search(item: Question):
        return [asdict(h) for h in service.search(item.question,item.top,item.document_id,item.relative_min,item.mode)]

    @app.post("/ask",dependencies=protected)
    def ask(item: Question):
        return asdict(service.ask(item.question,item.top,item.document_id,item.relative_min,item.mode,item.compact))

    return app
