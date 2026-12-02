import httpx
from fastapi.testclient import TestClient
from eaaf_work.app import create_app
from eaaf_work.knowledge import load_knowledge
from pathlib import Path


def test_new_application_routes_use_existing_isolated_core_scope():
    calls = []
    def upstream(request):
        calls.append(request.url.path)
        return httpx.Response(200, json={'models': [{'id': 'eaaf-mock-it', 'external': False}]})
    with TestClient(create_app(transport=httpx.MockTransport(upstream))) as client:
        assert client.get('/applications/rentals/options').status_code == 200
        assert client.get('/applications/groceries/options').status_code == 200
    assert calls == ['/chat/it/options', '/chat/marketing/options']


def test_new_corpora_replace_retired_it_and_marketing_samples():
    corpus = load_knowledge(Path(__file__).parents[1] / 'config/knowledge.yaml')
    assert {source.id for source in corpus['it']} == {'rentals-receipts', 'rentals-payments'}
    assert {source.id for source in corpus['marketing']} == {'groceries-list', 'groceries-budget'}
    assert 'no connected retailer price API' in corpus['marketing'][1].excerpt
