"""Exercise the full browser code/PKCE flow against a signed mock OIDC issuer."""
import base64
import hashlib
import secrets
import time
from urllib.parse import parse_qs, urlsplit
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from joserfc import jwt
from joserfc.jwk import RSAKey

from eaaf_work.app import create_app
from eaaf_work.identity import FLOW_COOKIE, SESSION_COOKIE, IdentitySettings


class MemorySessions:
    def __init__(self):
        self.flows, self.sessions = {}, {}

    def initialize(self):
        pass

    def save_flow(self, state, binding, data, expires):
        self.flows[(state, binding)] = data

    def consume_flow(self, state, binding):
        return self.flows.pop((state, binding), None)

    def create_session(self, token, profile, csrf, expires, previous=None):
        self.sessions.pop(previous, None)
        self.sessions[token] = dict(profile=dict(profile, id='stable-user'), csrf_token=csrf, expires_at=expires)

    def get_session(self, token):
        session = self.sessions.get(token)
        return session if session and session['expires_at'] > time.time() else None

    def delete_session(self, token):
        self.sessions.pop(token, None)


@pytest.fixture
def browser(monkeypatch):
    for space in ('GLOBAL', 'HR', 'IT', 'MARKETING'):
        monkeypatch.setenv('EAAF_' + space + '_API_KEY', 'server-' + space.lower())
    key = RSAKey.generate_key(2048, parameters={'kid': 'test'})
    state = {'claims': {}, 'groups': ['work-hr'], 'calls': []}
    store = MemorySessions()

    def issuer(request):
        if request.url.path.endswith('openid-configuration'):
            return httpx.Response(200, json=dict(issuer='https://identity.test',
                authorization_endpoint='https://identity.test/authorize', token_endpoint='https://identity.test/token',
                jwks_uri='https://identity.test/jwks', id_token_signing_alg_values_supported=['RS256']))
        if request.url.path == '/jwks':
            return httpx.Response(200, json={'keys': [key.as_dict(private=False)]})
        assert request.url.path == '/token'
        form = parse_qs(request.content.decode())
        verifier = form['code_verifier'][0]
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
        assert challenge == state['challenge']
        assert form['redirect_uri'] == ['https://work.test/auth/callback']
        now = int(time.time())
        claims = dict(iss='https://identity.test', sub='subject-1', aud='client', iat=now,
                      exp=now + 1800, nonce=state['nonce'], groups=state['groups'])
        claims.update(state['claims'])
        signing_key = RSAKey.generate_key(2048) if state.get('wrong_signature') else key
        signed = jwt.encode({'alg': 'RS256', 'kid': 'test'}, claims, signing_key)
        return httpx.Response(200, json=dict(access_token='not-persisted', token_type='Bearer', id_token=signed))

    def core(request):
        state['calls'].append(request)
        assert request.headers.get('authorization') == 'Bearer server-hr'
        assert 'cookie' not in request.headers
        return httpx.Response(200, json={'choices': [{'message': {'content': 'ok'}}]})

    settings = IdentitySettings('https://identity.test', 'client', 'https://work.test', 'unused')
    app = create_app(identity_settings=settings, session_store=store,
                     conversation_store=SimpleNamespace(initialize=lambda: None),
                     oidc_transport=httpx.MockTransport(issuer), transport=httpx.MockTransport(core))
    with TestClient(app, base_url='https://work.test') as client:
        def login():
            response = client.get('/auth/login?return_to=/chat/hr', follow_redirects=False)
            query = parse_qs(urlsplit(response.headers['location']).query)
            state['nonce'], state['challenge'] = query['nonce'][0], query['code_challenge'][0]
            assert query['code_challenge_method'] == ['S256']
            assert 'HttpOnly' in response.headers['set-cookie'] and 'Secure' in response.headers['set-cookie']
            return query['state'][0]
        yield client, login, state, store


def finish(client, state):
    return client.get('/auth/callback', params={'state': state, 'code': 'code'}, follow_redirects=False)


def test_login_department_permissions_server_credentials_csrf_and_logout(browser):
    client, login, state, store = browser
    assert client.get('/chat/hr', follow_redirects=False).status_code == 303
    assert client.get('/auth/me').status_code == 401
    response = finish(client, login())
    assert response.status_code == 303 and response.headers['location'] == '/chat/hr'
    cookie = response.headers.get_list('set-cookie')[0]
    assert 'HttpOnly' in cookie and 'Secure' in cookie and 'SameSite=lax' in cookie
    me = client.get('/auth/me').json()
    assert me['departments'] == ['global', 'hr']
    assert client.get('/chat/it').status_code == 403
    payload = {'model': 'eaaf-mock-hr', 'messages': [{'role': 'user', 'content': 'Hello'}]}
    assert client.post('/chat/hr/completions', json=payload).status_code == 403
    headers = {'Origin': 'https://evil.test', 'X-CSRF-Token': me['csrf_token']}
    assert client.post('/chat/hr/completions', json=payload, headers=headers).status_code == 403
    headers.update(Origin='https://work.test', Authorization='Bearer attacker-key')
    assert client.post('/chat/it/completions', json=payload, headers=headers).status_code == 403
    assert not state['calls']
    assert client.post('/chat/hr/completions', json=payload, headers=headers).status_code == 200
    assert client.post('/auth/logout', headers=headers).status_code == 200
    assert not store.sessions
    assert client.get('/auth/me').status_code == 401


@pytest.mark.parametrize('bad_claims', [
    {'iss': 'https://other.test'}, {'aud': 'other-client'}, {'nonce': 'wrong'},
    {'exp': 1}, {'groups': 'work-admin'}, {'sub': ''},
])
def test_invalid_identity_is_rejected_without_creating_session(browser, bad_claims):
    client, login, state, store = browser
    state['claims'] = bad_claims
    assert finish(client, login()).status_code == 400
    assert not store.sessions


def test_flow_is_browser_bound_and_one_use(browser):
    client, login, state, store = browser
    flow = login()
    binding = client.cookies.get(FLOW_COOKIE)
    client.cookies.clear()
    assert finish(client, flow).status_code == 400
    client.cookies.set(FLOW_COOKIE, binding, domain='work.test', path='/')
    assert finish(client, flow).status_code == 303
    assert finish(client, flow).status_code == 400
    assert len(store.sessions) == 1


def test_session_rotation_and_admin_access(browser):
    client, login, state, store = browser
    finish(client, login())
    previous = client.cookies.get(SESSION_COOKIE)
    state['groups'] = ['work-admin']
    assert finish(client, login()).status_code == 303
    assert previous not in store.sessions
    assert len(store.sessions) == 1
    assert client.get('/auth/me').json()['departments'] == ['global', 'hr', 'it', 'marketing']


def test_external_return_target_is_not_used(browser):
    client, _, _, store = browser
    client.get('/auth/login?return_to=https://evil.test', follow_redirects=False)
    assert next(iter(store.flows.values()))['target'] == '/'


def test_invalid_signature_is_rejected(browser):
    client, login, state, store = browser
    state['wrong_signature'] = True
    assert finish(client, login()).status_code == 400
    assert not store.sessions
