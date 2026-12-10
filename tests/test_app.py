import json

import httpx
from fastapi.testclient import TestClient

from eaaf_work.app import create_app


def test_general_assistant_has_family_role_and_honest_action_boundaries():
    def upstream(request):
        assert request.url.path == '/chat/global/completions'
        assert request.headers['authorization'] == 'Bearer global-key'
        assert 'cookie' not in request.headers
        messages = json.loads(request.content)['messages']
        assert messages[0]['role'] == 'system'
        role = messages[0]['content']
        assert 'personal and family assistant' in role
        assert 'cannot read or modify saved app records' in role
        assert 'Do not claim' in role
        assert messages[-1] == {'role': 'user', 'content': 'Organise ma semaine'}
        return httpx.Response(200, json={'object': 'chat.completion'})
    with TestClient(create_app(transport=httpx.MockTransport(upstream))) as client:
        response = client.post('/chat/global/completions', json={'model': 'eaaf-mock-global', 'messages': [{'role': 'user', 'content': 'Organise ma semaine'}]}, headers={'Authorization': 'Bearer global-key', 'Cookie': 'ignored=yes'})
        assert response.status_code == 200


def test_chat_pages_and_assets():
    with TestClient(create_app()) as client:
        home = client.get("/", follow_redirects=False)
        assert home.status_code == 200 and 'Home · EAAF Everyday' in home.text
        assert '/applications/general' in home.text
        assert client.get("/chat/HR", follow_redirects=False).headers["location"] == "/applications/employees"
        redirected = client.get('/chat/global?conversation=example', follow_redirects=False)
        assert redirected.status_code == 308
        assert redirected.headers['location'] == '/applications/general?conversation=example'
        assert client.get("/chat/unknown").status_code == 404
        page = client.get("/applications/hr")
        assert "/assets/work.css" in page.text
        assert 'Gateway settings' not in page.text and 'Model access depends' not in page.text
        assert "connect-src 'self'" in page.headers["content-security-policy"]
        assert client.get("/chat-assets/chat.css").status_code == 200
        assert client.get('/assets/home.js').status_code == 200
        assert client.get('/applications/it', follow_redirects=False).headers['location'] == '/applications/rentals'
        assert client.get('/applications/marketing', follow_redirects=False).headers['location'] == '/applications/groceries'
        assert 'My Rentals' in home.text and 'My Groceries' in home.text


def test_gateway_denial_stops_before_document_retrieval(monkeypatch):
    def forbidden_retrieval(*args):
        raise AssertionError("Cross-department request reached retrieval")

    monkeypatch.setattr("eaaf_work.app.retrieve", forbidden_retrieval)

    def upstream(request):
        assert request.url.path == "/chat/hr/authorize"
        assert request.headers["authorization"] == "Bearer it-key"
        assert "cookie" not in request.headers
        assert json.loads(request.content) == {"model": "eaaf-mock-hr"}
        return httpx.Response(403, json={"detail": "Application key is not allowed in this chat space"})

    with TestClient(create_app(transport=httpx.MockTransport(upstream))) as client:
        response = client.post(
            "/chat/hr/completions",
            json={"model": "eaaf-mock-hr", "messages": [{"role": "user", "content": "conges"}], "use_knowledge": True},
            headers={"Authorization": "Bearer it-key", "Cookie": "ignored=yes"},
        )
    assert response.status_code == 403
    assert response.headers["cache-control"] == "no-store"


def test_keyword_and_semantic_search_keep_department_scope():
    embedding_inputs = []

    def upstream(request):
        payload = json.loads(request.content)
        assert request.headers["authorization"] == "Bearer hr-key"
        if request.url.path == "/chat/hr/authorize":
            return httpx.Response(204)
        if request.url.path == "/chat/hr/embeddings":
            texts = payload["input"]
            assert all("VPN" not in text for text in texts)
            embedding_inputs.append(texts)
            return httpx.Response(200, json={"data": [
                {"index": i, "embedding": vector}
                for i, vector in enumerate([[1, 0], [1, 0], [0, 1]][:len(texts)])
            ]})
        assert request.url.path == "/chat/hr/completions"
        assert "use_knowledge" not in payload
        instructions = payload["messages"][0]["content"]
        assert "latest user message" in instructions
        assert "For a French question, answer in French" in instructions
        assert "review by the employer" in instructions
        assert "VPN" not in payload["messages"][0]["content"]
        return httpx.Response(200, json={"object": "chat.completion"})

    with TestClient(create_app(transport=httpx.MockTransport(upstream))) as client:
        for mode, question in [("keyword", "conges"), ("semantic", "voyage"), ("semantic", "vacances")]:
            response = client.post(
                "/chat/hr/completions",
                json={"model": "eaaf-mock-hr", "messages": [{"role": "user", "content": question}],
                      "use_knowledge": True, "retrieval": mode},
                headers={"Authorization": "Bearer hr-key"},
            )
            assert response.status_code == 200
            assert [source["id"] for source in response.json()["sources"]] == ["hr-leave"]
    assert [len(texts) for texts in embedding_inputs] == [3, 1]


def test_gateway_timeout_is_reported_without_exposing_url():
    def upstream(request):
        raise httpx.ReadTimeout("private upstream details", request=request)

    with TestClient(create_app(transport=httpx.MockTransport(upstream))) as client:
        response = client.get("/chat/it/options")
    assert response.status_code == 504
    assert response.json() == {"detail": "Gateway request timed out"}


def test_health_reports_work_process_without_contacting_core():
    def unexpected_request(request):
        raise AssertionError("Work health check contacted Core")

    with TestClient(create_app(transport=httpx.MockTransport(unexpected_request))) as client:
        assert client.get("/healthz").json() == {"status": "ok"}


def test_readiness_checks_core_without_sending_application_credentials():
    def upstream(request):
        assert request.url.path == "/readyz"
        assert "authorization" not in request.headers
        return httpx.Response(200, json={"status": "ready"})

    with TestClient(create_app(transport=httpx.MockTransport(upstream))) as client:
        assert client.get("/readyz").json() == {"status": "ready"}


def test_readiness_fails_when_core_storage_is_unavailable():
    with TestClient(create_app(transport=httpx.MockTransport(lambda request: httpx.Response(503)))) as client:
        assert client.get("/readyz").status_code == 503
        assert client.get("/healthz").status_code == 200


def test_readiness_connection_error_hides_private_details():
    def upstream(request):
        raise httpx.ConnectError("private host details", request=request)

    with TestClient(create_app(transport=httpx.MockTransport(upstream))) as client:
        result = client.get("/readyz")
        assert result.status_code == 503
        assert result.json() == {"detail": "Gateway unavailable"}


def test_invalid_private_core_certificate_fails_startup(monkeypatch, tmp_path):
    import pytest
    monkeypatch.setenv("EAAF_GATEWAY_CA_FILE", str(tmp_path / "missing.pem"))
    with pytest.raises(FileNotFoundError):
        with TestClient(create_app()):
            pass
