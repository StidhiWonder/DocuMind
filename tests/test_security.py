import asyncio
import base64
import io
import zipfile

import pytest
from fastapi.testclient import TestClient

from documind.api import BodyLimit, create_app
from documind.models import DocuMindError
from documind.service import DocuMind
from documind.workspace import History


class LocalEmbeddings:
    def encode(self, texts):
        # Ελεγχόμενα διανύσματα για έλεγχο API, όχι μέτρηση πραγματικού μοντέλου.
        return [[1., 0.] if 'backup' in text.lower() or 'αντίγραφα' in text.lower()
                else [0., 1.] for text in texts]


@pytest.fixture
def lab(tmp_path):
    service = DocuMind(tmp_path / 'security.db', LocalEmbeddings())
    key = 'synthetic-security-test-key-2026'
    with TestClient(create_app(service, key)) as client:
        yield client, service, {'x-api-key': key}


def payload(name, content):
    return {'filename': name, 'content_base64': base64.b64encode(content).decode('ascii')}


def upload(client, headers, name, content):
    response = client.post('/documents', headers=headers, json=payload(name, content))
    assert response.status_code == 201, response.text
    return response.json()['id']


def test_sec01_unauthorized_requests_cannot_read_or_mutate(lab):
    client, service, headers = lab
    identifier = upload(client, headers, 'private.txt', b'Private backup retention 30 days.')
    operations = [('GET', '/documents', None), ('POST', '/documents', payload('new.txt', b'new')),
                  ('POST', '/search', {'question': 'backup'}), ('POST', '/ask', {'question': 'backup'}),
                  ('DELETE', '/documents/' + identifier, None)]
    for auth in ({}, {'x-api-key': 'wrong-key'}):
        for method, path, body in operations:
            response = client.request(method, path, headers=auth, json=body)
            assert response.status_code == 401
            assert 'Private backup' not in response.text
    assert [row['id'] for row in service.library.list()] == [identifier]


def test_sec02_missing_or_short_key_rejected(tmp_path):
    service = DocuMind(tmp_path / 'key.db')
    for key in (None, '', 'short'):
        with pytest.raises(DocuMindError):
            create_app(service, key)


def test_sec03_sql_metacharacters_are_data(lab):
    client, service, headers = lab
    identifier = upload(client, headers, "O'Brien.txt", b'backup evidence')
    query = "' OR 1=1 --"
    response = client.post('/search', headers=headers, json={'question': 'backup', 'document_id': query})
    assert response.status_code == 200 and response.json() == []
    assert client.delete('/documents/' + query, headers=headers).status_code == 404
    assert service.library.list()[0]['id'] == identifier
    assert service.library.list()[0]['filename'] == "O'Brien.txt"


def test_sec04_upload_names_cannot_write_paths(lab, tmp_path):
    client, service, headers = lab
    target = tmp_path / 'sentinel.txt'
    target.write_bytes(b'original')
    upload(client, headers, str(target), b'new backup evidence')
    assert target.read_bytes() == b'original'
    assert service.library.list()[0]['filename'] == 'sentinel.txt'
    upload(client, headers, r'..\..\elsewhere.txt', b'another document')
    assert {d['filename'] for d in service.library.list()} == {'sentinel.txt', 'elsewhere.txt'}


def test_sec05_rejected_uploads_are_atomic(lab):
    client, service, headers = lab
    cases = [payload('a.exe', b'not executable'), payload('bad.pdf', b'not pdf'),
             payload('bad.docx', b'not zip'), payload('bad.txt', b'\xff'),
             payload('empty.txt', b''), payload('blank.txt', b'  \n'),
             {'filename': 'bad.txt', 'content_base64': '!!!!'}]
    for body in cases:
        response = client.post('/documents', headers=headers, json=body)
        assert response.status_code == 400, response.text
    assert service.library.list() == []
    assert service.library.chunks() == []


def test_sec06_docx_expansion_limit(lab):
    client, service, headers = lab
    # Συνθετικό ZIP χαμηλού μεγέθους με υπερβολικό δηλωμένο αποσυμπιεσμένο περιεχόμενο.
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        with archive.open('word/document.xml', 'w') as entry:
            block = b' ' * (1024 * 1024)
            for _ in range(61):
                entry.write(block)
    response = client.post('/documents', headers=headers, json=payload('large.docx', buffer.getvalue()))
    assert response.status_code == 400 and 'expanded size' in response.text
    assert service.library.list() == []


def test_sec07_search_validation_and_redaction(lab):
    client, _, headers = lab
    for body in ({'question': 'secret-test-marker' * 200}, {'question': 'backup', 'top': 11},
                 {'question': 'backup', 'top': 0}, {'question': 'backup', 'relative_min': 1.01},
                 {'question': 'backup', 'relative_min': -0.01}, {'question': 'backup', 'mode': 'unknown'},
                 {'question': 'backup', 'document_id': 'x' * 65}):
        for path in ('/ask', '/search'):
            response = client.post(path, headers=headers, json=body)
            assert response.status_code == 422 and response.json() == {'detail': 'Invalid request fields or size.'}
            assert 'secret-test-marker' not in response.text
    assert client.post('/ask', headers=headers, json={'question': '   '}).status_code == 400


def test_sec08_streamed_body_limit():
    # Έλεγχος τμηματικής υπέρβασης ορίου χωρίς Content-Length.
    called, sent = [], []
    messages = iter([{'type': 'http.request', 'body': b'123456', 'more_body': True},
                     {'type': 'http.request', 'body': b'78901', 'more_body': False}])

    async def downstream(scope, receive, send):
        called.append(True)

    async def receive():
        return next(messages)

    async def send(message):
        sent.append(message)

    asyncio.run(BodyLimit(downstream, 10)({'type': 'http', 'method': 'POST'}, receive, send))
    assert not called and sent[0]['status'] == 413


def test_sec09_document_scope_and_removal(lab):
    client, service, headers = lab
    first = upload(client, headers, 'first.txt', b'backup retention 30 days')
    second = upload(client, headers, 'second.txt', b'backup retention 90 days')
    body = {'question': 'backup', 'document_id': first, 'mode': 'hybrid'}
    answer = client.post('/ask', headers=headers, json=body).json()
    assert answer['sources'] and {s['document_id'] for s in answer['sources']} == {first}
    assert '90 days' not in answer['answer']
    assert client.delete('/documents/' + first, headers=headers).status_code == 200
    assert client.post('/ask', headers=headers, json=body).json()['mode'] == 'no_evidence'
    assert [d['id'] for d in service.library.list()] == [second]
    assert all(c.document_id == second for c in service.library.chunks())


def test_sec10_hybrid_controls_and_verbatim_evidence(lab):
    client, _, headers = lab
    upload(client, headers, 'policy.txt', 'Τα αντίγραφα διατηρούνται 30 ημέρες. Άσχετο κείμενο.'.encode())
    body = {'question': 'backup', 'mode': 'hybrid', 'top': 1, 'relative_min': 1, 'compact': True}
    response = client.post('/ask', headers=headers, json=body)
    assert response.status_code == 200
    answer = response.json()
    assert answer['retrieval'] == 'hybrid' and answer['mode'] == 'extractive'
    assert len(answer['sources']) == 1 and '30 ημέρες' in answer['answer']
    assert answer['sources'][0]['snippet'] in answer['sources'][0]['text']
    assert answer['elapsed_ms'] >= 0
    body['mode'] = 'lexical'
    assert client.post('/ask', headers=headers, json=body).json()['mode'] == 'no_evidence'


def test_sec11_history_and_log_privacy(lab, caplog):
    client, service, headers = lab
    marker = 'confidential-test-marker'
    upload(client, headers, 'private.txt', ('backup ' + marker).encode())
    caplog.set_level('INFO', logger='documind')
    assert client.post('/ask', headers=headers, json={'question': 'backup ' + marker}).status_code == 200
    assert History(service.library).list() == []
    assert marker not in caplog.text and headers['x-api-key'] not in caplog.text


def test_sec12_persistence_duplicate_and_public_health(lab):
    client, service, headers = lab
    identifier = upload(client, headers, 'a.txt', b'backup 30 days')
    duplicate = client.post('/documents', headers=headers, json=payload('b.txt', b'backup 30 days')).json()
    assert duplicate['duplicate'] and duplicate['id'] == identifier
    reopened = DocuMind(service.library.path)
    assert len(reopened.library.list()) == 1
    assert '30 days' in reopened.ask('backup').answer
    health = client.get('/health')
    assert health.status_code == 200 and health.json() == {'status': 'ok', 'version': '1.1.0'}
    assert client.get('/openapi.json').json()['info']['version'] == '1.1.0'
