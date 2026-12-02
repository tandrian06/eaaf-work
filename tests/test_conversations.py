"""Private history and concurrency checks against CI's isolated PostgreSQL service."""
import json
import os
import secrets
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fastapi.testclient import TestClient

from eaaf_work.app import create_app
from eaaf_work.conversations import Conversations, ConversationError
from eaaf_work.identity import IdentitySettings, SESSION_COOKIE
from eaaf_work.sessions import PostgresSessions

pytestmark = pytest.mark.skipif(not os.getenv('TEST_WORK_DATABASE_URL'), reason='Requires the isolated CI PostgreSQL service')


@pytest.fixture
def saved_browser(monkeypatch):
    for space in ('GLOBAL', 'HR', 'IT', 'MARKETING'):
        monkeypatch.setenv('EAAF_' + space + '_API_KEY', 'server-' + space.lower())
    store = PostgresSessions(os.environ['TEST_WORK_DATABASE_URL'])
    store.initialize()
    history = Conversations(store)
    history.initialize()
    state = {'calls': [], 'fail': False}

    def upstream(request):
        assert request.headers['authorization'] == 'Bearer server-hr'
        assert 'cookie' not in request.headers
        if request.url.path.endswith('/authorize'):
            return httpx.Response(204)
        state['calls'].append(json.loads(request.content))
        if state['fail']:
            return httpx.Response(502, json={'detail': 'Provider unavailable'})
        return httpx.Response(200, json={'object': 'chat.completion', 'choices': [{'message': {'content': 'Saved answer'}}]})

    def issuer(request):
        return httpx.Response(200, json=dict(issuer='https://identity.test',
            authorization_endpoint='https://identity.test/authorize', token_endpoint='https://identity.test/token',
            jwks_uri='https://identity.test/jwks', id_token_signing_alg_values_supported=['RS256']))

    settings = IdentitySettings('https://identity.test', 'client', 'https://work.test', 'test')
    app = create_app(identity_settings=settings, session_store=store,
                     transport=httpx.MockTransport(upstream), oidc_transport=httpx.MockTransport(issuer))
    with TestClient(app, base_url='https://work.test') as client:
        users = []

        def sign_in(groups=None):
            token = secrets.token_urlsafe(32)
            profile = dict(issuer='https://identity.test', subject=str(uuid.uuid4()), display_name='Test user',
                           groups=['work-hr'] if groups is None else groups, is_admin=False)
            profile = store.create_session(token, profile, 'csrf', int(time.time()) + 600)
            users.append(profile['id'])
            client.cookies.clear()
            client.cookies.set(SESSION_COOKIE, token, domain='work.test', path='/')
            return profile['id'], token

        user, token = sign_in()
        state.update(user=user, token=token)
        yield client, state, history, sign_in
        # Delete only this fixture's synthetic users and their history.
        with store.connect() as db:
            for user in users:
                db.execute('DELETE FROM work_conversations WHERE user_id=%s', (user,))
                db.execute('DELETE FROM work_sessions WHERE user_id=%s', (user,))
                db.execute('DELETE FROM work_users WHERE id=%s', (user,))


HEADERS = {'Origin': 'https://work.test', 'X-CSRF-Token': 'csrf'}


def create(client, knowledge=False):
    response = client.post('/chat/hr/conversations', headers=HEADERS,
        json={'model': 'eaaf-mock-hr', 'use_knowledge': knowledge})
    assert response.status_code == 201
    return response.json()['id']


def test_saved_turn_restores_sources_and_server_owned_context(saved_browser):
    client, state, _, _ = saved_browser
    conversation = create(client, knowledge=True)
    path = '/chat/hr/conversations/' + conversation
    turn = dict(request_id=str(uuid.uuid4()), revision=0, content='Comment poser des conges ?')
    response = client.post(path + '/turns', headers=HEADERS, json=turn)
    assert response.status_code == 200
    assert response.json()['sources'][0]['id'] == 'hr-leave'
    assert client.post(path + '/turns', headers=HEADERS, json=turn).json() == response.json()
    assert len(state['calls']) == 1  # Lost response retry does not invoke the provider twice.
    restored = client.get(path).json()
    assert restored['revision'] == 1 and len(restored['messages']) == 2
    assert restored['messages'][1]['sources'][0]['id'] == 'hr-leave'
    assert 'Comment poser' in restored['title']
    following = dict(request_id=str(uuid.uuid4()), revision=1, content='Et les conges ?')
    assert client.post(path + '/turns', headers=HEADERS, json=following).status_code == 200
    messages = state['calls'][-1]['messages']
    assert [message['role'] for message in messages] == ['system', 'user', 'assistant', 'user']
    assert messages[1]['content'] == turn['content']
    assert client.get('/chat/hr/conversations').json()['conversations'][0]['id'] == conversation
    assert client.get('/applications/hr/conversations/' + conversation).json()['id'] == conversation
    assert client.get('/applications/hr/conversations').json()['conversations'][0]['id'] == conversation
    assert client.get(path).headers['cache-control'] == 'no-store'


def test_other_users_and_departments_cannot_read_or_append(saved_browser):
    client, state, _, sign_in = saved_browser
    conversation = create(client)
    path = '/chat/hr/conversations/' + conversation
    sign_in()
    assert client.get('/chat/hr/conversations').json()['conversations'] == []
    assert client.get(path).status_code == 404
    turn = dict(request_id=str(uuid.uuid4()), revision=0, content='Private')
    assert client.post(path + '/turns', headers=HEADERS, json=turn).status_code == 404
    assert not state['calls']
    client.cookies.clear()
    client.cookies.set(SESSION_COOKIE, state['token'], domain='work.test', path='/')
    assert client.get('/chat/global/conversations/' + conversation).status_code == 404
    assert client.get('/chat/it/conversations/' + conversation).status_code == 403
    sign_in(groups=[])
    assert client.get(path).status_code == 403


def test_failed_generation_does_not_save_partial_turn_and_csrf_is_required(saved_browser):
    client, state, _, _ = saved_browser
    conversation = create(client)
    path = '/chat/hr/conversations/' + conversation
    turn = dict(request_id=str(uuid.uuid4()), revision=0, content='Hello')
    assert client.post(path + '/turns', json=turn).status_code == 403
    state['fail'] = True
    assert client.post(path + '/turns', headers=HEADERS, json=turn).status_code == 502
    restored = client.get(path).json()
    assert restored['messages'] == [] and restored['revision'] == 0 and not restored['generating']
    state['fail'] = False
    assert client.post(path + '/turns', headers=HEADERS, json=turn).status_code == 200
    client.cookies.clear()
    assert client.get(path).status_code == 401


def test_concurrent_turns_and_stale_tabs_are_rejected(saved_browser):
    client, state, history, _ = saved_browser
    conversation = create(client)
    requests = [str(uuid.uuid4()), str(uuid.uuid4())]

    def reserve(request_id):
        try:
            return request_id, history.begin(state['user'], 'hr', conversation, request_id, 0, 'Hello')
        except ConversationError as error:
            assert error.status == 409
            return request_id, None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(reserve, requests))
    winners = [(request, result) for request, result in results if result]
    assert len(winners) == 1
    request, _ = winners[0]
    history.finish(state['user'], 'hr', conversation, request, 'Hello', 'Answer', [])
    with pytest.raises(ConversationError) as error:
        history.begin(state['user'], 'hr', conversation, str(uuid.uuid4()), 0, 'Stale message')
    assert error.value.status == 409
    assert len(history.get(state['user'], 'hr', conversation)['messages']) == 2


def test_saved_history_survives_new_work_instance_and_session(saved_browser):
    client, state, history, _ = saved_browser
    conversation = create(client)
    request = str(uuid.uuid4())
    history.begin(state['user'], 'hr', conversation, request, 0, 'Remember this')
    history.finish(state['user'], 'hr', conversation, request, 'Remember this', 'Retained answer', [])
    other = Conversations(PostgresSessions(os.environ['TEST_WORK_DATABASE_URL']))
    other.initialize()
    assert other.get(state['user'], 'hr', conversation)['messages'][1]['content'] == 'Retained answer'
    assert client.post('/auth/logout', headers=HEADERS).status_code == 200
    # A new app session for the same stable OIDC user retains their conversation.
    token = secrets.token_urlsafe(32)
    profile = dict(issuer='https://identity.test', subject='', display_name='User', groups=['work-hr'], is_admin=False)
    with history.sessions.connect() as db:
        profile['subject'] = db.execute('SELECT subject FROM work_users WHERE id=%s', (state['user'],)).fetchone()['subject']
    again = history.sessions.create_session(token, profile, 'csrf', int(time.time()) + 600)
    assert again['id'] == state['user']
    client.cookies.set(SESSION_COOKIE, token, domain='work.test', path='/')
    assert client.get('/chat/hr/conversations/' + conversation).status_code == 200
