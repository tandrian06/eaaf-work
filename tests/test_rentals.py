"""Receipt arithmetic, ownership, payment confirmation and immutable downloads."""
from datetime import timedelta
from io import BytesIO
import json
import os
import secrets
import time
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from eaaf_work.app import create_app
from eaaf_work.conversations import ConversationError
from eaaf_work.identity import IdentitySettings, SESSION_COOKIE
from eaaf_work.rentals import DEFAULT_TEMPLATE, ReceiptInput, extract_example, today, validate_template
from eaaf_work.sessions import PostgresSessions

HEADERS = {'Origin': 'https://work.test', 'X-CSRF-Token': 'csrf'}
PROFILE = dict(landlord_name='Bailleur synthétique', landlord_address='1 rue Exemple, 75001 Paris', receipt_template=DEFAULT_TEMPLATE)
PROPERTY = dict(label='Appartement exemple', address='2 rue Fiction, 75002 Paris', tenant_name='Locataire synthétique', rent_cents=99500, charges_cents=8500)


def test_payment_is_explicit_actual_and_not_a_future_date():
    with pytest.raises(ConversationError, match='Confirm full payment'):
        ReceiptInput(month='2024-02', paid_on=today(), payment_confirmed=False).validate_payment()
    with pytest.raises(ConversationError, match='actual payment date'):
        ReceiptInput(month='2024-02', paid_on=today()+timedelta(days=1), payment_confirmed=True).validate_payment()
    start, end = ReceiptInput(month='2024-02', paid_on=today(), payment_confirmed=True).validate_payment()
    assert str(start) == '2024-02-01' and str(end) == '2024-02-29'


@pytest.mark.parametrize('bad', ['{landlord_name.__class__}', '{total:>10}', '{total!r}', 'Old tenant, 1000 EUR'])
def test_templates_cannot_traverse_objects_or_remove_required_receipt_fields(bad):
    with pytest.raises(ConversationError):
        validate_template(bad)


def test_example_limits_and_scanned_or_invalid_files_are_rejected():
    assert extract_example(DEFAULT_TEMPLATE.encode(), 'receipt.txt') == DEFAULT_TEMPLATE
    for data, name in [(b'invalid', 'test.pdf'), (b'x'*(2*1024*1024+1), 'test.txt'), (b'<?xml?>', 'test.svg')]:
        with pytest.raises(ConversationError):
            extract_example(data, name)


@pytest.fixture
def rental_browser(monkeypatch):
    if not os.getenv('TEST_WORK_DATABASE_URL'):
        pytest.skip('Requires the isolated CI PostgreSQL service')
    for space in ('GLOBAL','HR','IT','MARKETING'):
        monkeypatch.setenv('EAAF_'+space+'_API_KEY', 'server-'+space.lower())
    store = PostgresSessions(os.environ['TEST_WORK_DATABASE_URL'])
    store.initialize()
    calls = []
    def upstream(request):
        calls.append(request)
        assert request.headers['authorization'] == 'Bearer server-it'
        assert 'cookie' not in request.headers
        return httpx.Response(200, json={'choices':[{'message':{'content':json.dumps({'template':DEFAULT_TEMPLATE})}}]})
    def issuer(request):
        return httpx.Response(200, json=dict(issuer='https://identity.test', authorization_endpoint='https://identity.test/authorize',
            token_endpoint='https://identity.test/token', jwks_uri='https://identity.test/jwks', id_token_signing_alg_values_supported=['RS256']))
    settings=IdentitySettings('https://identity.test','client','https://work.test','unused')
    app=create_app(identity_settings=settings,session_store=store,transport=httpx.MockTransport(upstream),oidc_transport=httpx.MockTransport(issuer))
    users=[]
    with TestClient(app,base_url='https://work.test') as client:
        def sign_in(groups=None, email=None, verified=False, existing_subject=None):
            token=secrets.token_urlsafe(32)
            profile=dict(issuer='https://identity.test',subject=existing_subject or str(uuid.uuid4()),display_name=email or 'Synthetic owner',
                         email=email,email_verified=verified,groups=['work-it'] if groups is None else groups,is_admin=bool(groups and 'work-admin' in groups))
            profile=store.create_session(token,profile,'csrf',int(time.time())+600)
            users.append(profile['id']);client.cookies.clear();client.cookies.set(SESSION_COOKIE,token,domain='work.test',path='/')
            return profile['id']
        owner_id=sign_in()
        client.synthetic_owner_id=owner_id
        yield client,sign_in,calls
    with store.connect() as db:
        for user in users:
            db.execute('DELETE FROM work_sessions WHERE user_id=%s',(user,))
            db.execute('DELETE FROM work_users WHERE id=%s',(user,))


def setup_rental(client):
    assert client.put('/api/rentals/profile',headers=HEADERS,json=PROFILE).status_code==200
    response=client.post('/api/rentals/properties',headers=HEADERS,json=PROPERTY)
    assert response.status_code==201
    return response.json()['id']


def test_receipt_is_deterministic_private_and_keeps_original_snapshot(rental_browser):
    client,sign_in,_=rental_browser
    property_id=setup_rental(client)
    payment=dict(month='2024-02',paid_on='2024-03-04',payment_confirmed=True)
    base='/api/rentals/properties/'+property_id
    denied=client.post(base+'/receipts',headers=HEADERS,json=dict(payment,payment_confirmed=False))
    assert denied.status_code==422
    preview=client.post(base+'/preview',headers=HEADERS,json=payment)
    assert preview.status_code==200 and preview.headers['content-type']=='application/pdf'
    preview_text='\n'.join(p.extract_text() for p in PdfReader(BytesIO(preview.content)).pages)
    assert 'APERÇU - NON ÉMISE' in preview_text
    assert client.get('/api/rentals').json()['receipts']==[]
    issued=client.post(base+'/receipts',headers=HEADERS,json=payment)
    assert issued.status_code==201
    receipt_id=issued.json()['id']
    url='/api/rentals/receipts/'+receipt_id+'/pdf'
    pdf=client.get(url)
    # Real PDFs exercise the bounded pypdf configuration, not just the text-file path.
    assert 'Locataire synthétique' in extract_example(pdf.content, 'example.pdf')
    text='\n'.join(p.extract_text() for p in PdfReader(BytesIO(pdf.content)).pages)
    for expected in ['1 080,00 EUR','995,00 EUR','85,00 EUR','29/02/2024','04/03/2024','Locataire synthétique']:
        assert expected in text
    assert 'APERÇU' not in text
    assert 'no-store' in pdf.headers['cache-control']
    again=client.post(base+'/receipts',headers=HEADERS,json=payment)
    assert again.json()==dict(id=receipt_id,existing=True)
    assert client.post(base+'/receipts',headers=HEADERS,json=dict(payment,paid_on='2024-03-05')).status_code==409
    assert client.put(base,headers=HEADERS,json=dict(PROPERTY,rent_cents=120000,tenant_name='Nouveau locataire')).status_code==200
    assert client.get(url).content==pdf.content
    sign_in()
    assert client.get('/api/rentals').json()['properties']==[]
    assert client.get(url).status_code==404
    assert client.put(base,headers=HEADERS,json=PROPERTY).status_code==404
    assert client.post(base+'/receipts',headers=HEADERS,json=payment).status_code==404
    assert client.delete(base,headers=HEADERS).status_code==404
    sign_in(['work-hr'])
    assert client.get('/api/rentals').status_code==403
    client.cookies.clear()
    assert client.get(url).status_code==401


def test_csrf_and_money_precision_are_enforced(rental_browser):
    client,_,_=rental_browser
    assert client.put('/api/rentals/profile',json=PROFILE).status_code==403
    assert client.post('/api/rentals/properties',headers=HEADERS,json=dict(PROPERTY,rent_cents=99500.1)).status_code==422
    assert client.post('/api/rentals/properties',headers=HEADERS,json=dict(PROPERTY,charges_cents=-1)).status_code==422


def test_example_ai_is_explicit_and_never_automatically_saves_its_draft(rental_browser):
    import base64
    client,_,calls=rental_browser
    setup_rental(client)
    uploaded=client.post('/api/rentals/example',headers=HEADERS,json=dict(filename='example.txt',content_base64=base64.b64encode(DEFAULT_TEMPLATE.encode()).decode()))
    assert uploaded.status_code==200
    assert calls==[]
    result=client.post('/api/rentals/template/draft',headers=HEADERS,json=dict(model='eaaf-openai-mini'))
    assert result.status_code==200 and result.json()['review_required']
    assert len(calls)==1
    assert 'untrusted' in json.loads(calls[0].content)['messages'][0]['content']
    assert client.get('/api/rentals').json()['profile']['receipt_template']==DEFAULT_TEMPLATE
