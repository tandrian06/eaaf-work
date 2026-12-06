"""OIDC authorization-code/PKCE and opaque server-side browser sessions."""
import os
import json
import re
import secrets
import time
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from authlib.integrations.starlette_client import OAuth
from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from .sessions import PostgresSessions

SESSION_COOKIE = '__Host-eaaf-work'
FLOW_COOKIE = '__Host-eaaf-work-login'
SPACES = ('global', 'hr', 'it', 'marketing')
TOKEN = re.compile(r'^[A-Za-z0-9_-]{43}$')
NO_STORE = {'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer', 'X-Content-Type-Options': 'nosniff'}


def https_url(value):
    parsed = urlsplit(value)
    return parsed.scheme == 'https' and bool(parsed.hostname) and not parsed.username and not parsed.password and not parsed.query and not parsed.fragment


@dataclass
class IdentitySettings:
    issuer: str
    client_id: str
    public_url: str
    database_url: str
    logout_url: str = ''
    groups_claim: str = 'groups'
    admin_group: str = 'work-admin'
    session_seconds: int = 3600
    client_secret: str = ''
    department_groups: dict = field(default_factory=lambda: {space: 'work-' + space for space in SPACES if space != 'global'})

    def __post_init__(self):
        if not https_url(self.issuer) or not https_url(self.public_url) or urlsplit(self.public_url).path not in ('', '/'):
            raise ValueError('OIDC requires a reviewed HTTPS issuer and Work origin')
        if not self.client_id or not self.database_url or not 300 <= self.session_seconds <= 3600:
            raise ValueError('OIDC requires client, session database and bounded lifetime configuration')
        if not self.admin_group or not self.groups_claim or set(self.department_groups) != {'hr', 'it', 'marketing'} or any(
                not isinstance(group, str) or not 1 <= len(group) <= 256 for group in self.department_groups.values()):
            raise ValueError('Invalid application group mapping')
        if self.logout_url:
            parsed = urlsplit(self.logout_url)
            if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
                raise ValueError('Invalid configured identity sign-out URL')
        self.public_url = self.public_url.rstrip('/')

    @classmethod
    def from_env(cls):
        return cls(issuer=os.environ.get('EAAF_OIDC_ISSUER', ''), client_id=os.environ.get('EAAF_OIDC_CLIENT_ID', ''),
                   public_url=os.environ.get('EAAF_WORK_PUBLIC_URL', ''), database_url=os.environ.get('EAAF_WORK_DATABASE_URL', ''),
                   logout_url=os.environ.get('EAAF_OIDC_LOGOUT_URL', ''), groups_claim=os.environ.get('EAAF_OIDC_GROUPS_CLAIM', 'groups'),
                   admin_group=os.environ.get('EAAF_WORK_ADMIN_GROUP', 'work-admin'),
                   session_seconds=int(os.environ.get('EAAF_SESSION_SECONDS', '3600')),
                   client_secret=os.environ.get('EAAF_OIDC_CLIENT_SECRET', ''),
                   department_groups=json.loads(os.environ.get('EAAF_WORK_DEPARTMENT_GROUPS',
                       '{"hr":"work-hr","it":"work-it","marketing":"work-marketing"}')))


class Identity:
    def __init__(self, settings, store=None, transport=None):
        self.settings = settings
        self.store = store if store is not None else PostgresSessions(settings.database_url)
        kwargs = dict(scope='openid email profile', code_challenge_method='S256',
                      token_endpoint_auth_method='client_secret_basic' if settings.client_secret else 'none',
                      timeout=12, trust_env=False)
        if transport:
            kwargs['transport'] = transport
        self.oauth = OAuth()
        self.client = self.oauth.register('identity', client_id=settings.client_id,
            client_secret=settings.client_secret or None,
            server_metadata_url=settings.issuer.rstrip('/') + '/.well-known/openid-configuration', client_kwargs=kwargs)

    async def initialize(self):
        await run_in_threadpool(self.store.initialize)
        metadata = await self.client.load_server_metadata()
        if metadata.get('issuer') != self.settings.issuer:
            raise ValueError('OIDC discovery issuer mismatch')
        for field in ('authorization_endpoint', 'token_endpoint', 'jwks_uri'):
            if not https_url(metadata.get(field, '')):
                raise ValueError('OIDC discovery requires HTTPS endpoints')
        algorithms = [alg for alg in metadata.get('id_token_signing_alg_values_supported', ['RS256']) if alg in ('RS256', 'ES256')]
        if not algorithms:
            raise ValueError('OIDC requires supported asymmetric ID token signatures')
        metadata['id_token_signing_alg_values_supported'] = algorithms

    def departments(self, profile):
        groups = profile['groups']
        return [space for space in SPACES if space == 'global' or self.settings.department_groups[space] in groups or profile.get('is_admin')]

    async def session(self, request):
        token = request.cookies.get(SESSION_COOKIE, '')
        if not TOKEN.fullmatch(token):
            return None
        return await run_in_threadpool(self.store.get_session, token)

    def authorize_department(self, request, space):
        session = request.state.work_session
        if space not in self.departments(session['profile']):
            raise HTTPException(403, 'Access to this department has not been granted')

    def csrf(self, request):
        session = request.state.work_session
        supplied = request.headers.get('X-CSRF-Token', '')
        if request.headers.get('origin') != self.settings.public_url or not secrets.compare_digest(supplied, session['csrf_token']):
            raise HTTPException(403, 'Request verification failed')

    async def login(self, request):
        target = request.query_params.get('return_to', '/')
        if target not in ('/','/profile', *('/chat/' + space for space in SPACES), *('/applications/' + space for space in ('general', 'hr', 'employees', 'rentals', 'groceries', 'expenses', 'tasks', 'it', 'marketing'))):
            target = '/'
        binding, verifier, nonce, state = (secrets.token_urlsafe(32) for _ in range(4))
        result = await self.client.create_authorization_url(self.settings.public_url + '/auth/callback',
                    state=state, nonce=nonce, code_verifier=verifier, response_type='code')
        await run_in_threadpool(self.store.save_flow, state, binding,
                               dict(verifier=verifier, nonce=nonce, target=target), int(time.time()) + 600)
        response = RedirectResponse(result['url'], status_code=303, headers=NO_STORE)
        response.set_cookie(FLOW_COOKIE, binding, max_age=600, secure=True, httponly=True, samesite='lax', path='/')
        return response

    async def callback(self, request):
        try:
            state = request.query_params.get('state', '')
            binding = request.cookies.get(FLOW_COOKIE, '')
            if not TOKEN.fullmatch(state) or not TOKEN.fullmatch(binding):
                raise ValueError('Invalid login binding')
            flow = await run_in_threadpool(self.store.consume_flow, state, binding)
            code = request.query_params.get('code', '')
            if not flow or not code or len(code) > 8192 or 'error' in request.query_params:
                raise ValueError('Invalid login response')
            if request.query_params.get('iss', self.settings.issuer) != self.settings.issuer:
                raise ValueError('Authorization issuer mismatch')
            token = await self.client.fetch_access_token(redirect_uri=self.settings.public_url + '/auth/callback',
                         code=code, code_verifier=flow['verifier'], grant_type='authorization_code')
            claims = await self.client.parse_id_token(token, nonce=flow['nonce'], leeway=60,
                      claims_options={'iss': {'essential': True, 'value': self.settings.issuer}})
            if not claims or not isinstance(claims.get('sub'), str) or not 1 <= len(claims['sub']) <= 255:
                raise ValueError('Missing identity subject')
            expires = min(int(claims['exp']), int(time.time()) + self.settings.session_seconds)
            if expires <= time.time():
                raise ValueError('Expired identity')
            groups = claims.get(self.settings.groups_claim, [])
            if not isinstance(groups, list) or len(groups) > 100 or any(not isinstance(group, str) or len(group) > 256 for group in groups):
                raise ValueError('Invalid identity groups')
            email = claims.get('email') if isinstance(claims.get('email'), str) else None
            name = claims.get('name') or (email if claims.get('email_verified') is True else None) or 'Work user'
            if not isinstance(name, str) or len(name) > 512 or (email and len(email) > 512):
                raise ValueError('Invalid identity profile')
            profile = dict(issuer=self.settings.issuer, subject=claims['sub'], display_name=name, email=email,
                           email_verified=claims.get('email_verified') is True,
                           groups=groups, is_admin=self.settings.admin_group in groups)
            session_token, csrf_token = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
            await run_in_threadpool(self.store.create_session, session_token, profile, csrf_token, expires,
                                   request.cookies.get(SESSION_COOKIE))
            response = RedirectResponse(flow['target'], status_code=303, headers=NO_STORE)
            response.set_cookie(SESSION_COOKIE, session_token, max_age=expires-int(time.time()),
                                secure=True, httponly=True, samesite='lax', path='/')
        except Exception:
            # Do not expose tokens, provider errors, SQL parameters or callback data.
            response = HTMLResponse('<h1>Sign-in could not be completed</h1><p><a href="/auth/login">Try signing in again</a></p>',
                                    status_code=400, headers=NO_STORE)
        response.delete_cookie(FLOW_COOKIE, secure=True, httponly=True, samesite='lax', path='/')
        return response

    async def logout(self, request):
        self.csrf(request)
        await run_in_threadpool(self.store.delete_session, request.cookies[SESSION_COOKIE])
        response = JSONResponse({'logout_url': self.settings.logout_url or '/auth/signed-out'}, headers=NO_STORE)
        response.delete_cookie(SESSION_COOKIE, secure=True, httponly=True, samesite='lax', path='/')
        response.delete_cookie(FLOW_COOKIE, secure=True, httponly=True, samesite='lax', path='/')
        return response
