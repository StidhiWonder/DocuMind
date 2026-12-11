import base64

import pytest
from fastapi.testclient import TestClient

from documind.api import create_app
from documind.local_ai import OllamaClient
from documind.models import DocuMindError
from documind.service import DocuMind

KEY="local-test-key-1234567890"


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(DocuMind(tmp_path/"api.db"),KEY))


def test_health(client):
    assert client.get("/health").json()=={"status":"ok","version":"1.1.0"}


@pytest.mark.parametrize("method,path",[("GET","/documents"),("POST","/documents"),("POST","/search"),("POST","/ask"),("DELETE","/documents/missing")])
def test_auth(client,method,path):
    assert client.request(method,path).status_code==401
    assert client.request(method,path,headers={"x-api-key":"invalid"}).status_code==401


def test_workflow(client):
    h={"x-api-key":KEY}
    r=client.post("/documents",headers=h,json={"filename":"a.txt","content_base64":base64.b64encode(b"Backup retention 30 days").decode()})
    assert r.status_code==201
    doc=r.json()["id"]
    assert len(client.get("/documents",headers=h).json())==1
    answer=client.post("/ask",headers=h,json={"question":"retention"}).json()
    assert answer["mode"]=="extractive" and "30 days" in answer["answer"]
    assert client.post("/search",headers=h,json={"question":"retention"}).json()[0]["chunk"]["document_id"]==doc
    assert client.delete("/documents/"+doc,headers=h).status_code==200
    assert client.delete("/documents/"+doc,headers=h).status_code==404


def test_invalid_upload(client):
    assert client.post("/documents",headers={"x-api-key":KEY},json={"filename":"x.txt","content_base64":"????"}).status_code==400


def test_question_limit(client):
    assert client.post("/ask",headers={"x-api-key":KEY},json={"question":"a"*2001}).status_code==422


def test_short_key(tmp_path):
    with pytest.raises(DocuMindError):
        create_app(DocuMind(tmp_path/"a.db"),"short")


def test_cloud_rejected():
    with pytest.raises(DocuMindError):
        OllamaClient("model:cloud")


def test_ollama_mock(monkeypatch):
    client=OllamaClient("local:1b")
    monkeypatch.setattr(client,"post",lambda *args:{"embeddings":[[1,2]]})
    assert client.encode(["test"])==[[1.,2.]]
    monkeypatch.setattr(client,"post",lambda *args:{"response":'{"answer":"answer [1]"}'})
    assert client.generate("q",[])=="answer [1]"


def test_validation_redaction(client):
    response=client.post("/ask",headers={"x-api-key":KEY},json={"question":"private-text"*300})
    assert response.status_code==422 and "private-text" not in response.text


def test_body_limit(tmp_path):
    import asyncio
    from documind.api import BodyLimit
    called=[]
    async def downstream(scope,receive,send):
        called.append(True)
    async def receive():
        return {"type":"http.request","body":b"x"*11,"more_body":False}
    sent=[]
    async def send(message):
        sent.append(message)
    asyncio.run(BodyLimit(downstream,10)({"type":"http","method":"POST"},receive,send))
    assert not called and sent[0]["status"]==413
