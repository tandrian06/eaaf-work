import base64
from io import BytesIO
import os
from PIL import Image,ImageDraw
from pypdf import PdfReader

from test_rentals import rental_browser,HEADERS,PROFILE,PROPERTY,setup_rental
from eaaf_work.profiles import Profiles,normalize_signature
from eaaf_work.receipt_templates import BUILTINS
from eaaf_work.rentals import Rentals,DEFAULT_TEMPLATE,validate_template,pdf_filename
from eaaf_work.sessions import PostgresSessions


def signature(color='blue'):
    image=Image.new('RGB',(400,120),'white');draw=ImageDraw.Draw(image)
    draw.line([(10,80),(60,20),(90,90),(120,35),(180,70),(350,55)],fill=color,width=5)
    output=BytesIO();image.save(output,format='PNG');return output.getvalue()


def test_builtin_templates_have_required_placeholders_and_no_personal_values():
    assert len(BUILTINS)==3
    for template in BUILTINS:
        validate_template(template['content'])
        assert template['signature_enabled'] is True
        assert PROFILE['landlord_name'] not in template['content']
    assert pdf_filename('Appartement 1er étage / test\r\nInjected','2026-11','12345678-0000')=='quittance-appartement-1er-etage-test-injected-2026-11-12345678.pdf'


def test_template_proposals_are_private_until_admin_review(rental_browser):
    client,sign_in,_=rental_browser
    setup_rental(client)
    original=client.get('/api/rentals').json()['profile']['receipt_template']
    payload=dict(title='Generic receipt example',description='Reusable generic wording',content=DEFAULT_TEMPLATE,signature_enabled=True,no_personal_data_confirmed=False)
    assert client.post('/api/rentals/template-library/proposals',headers=HEADERS,json=payload).status_code==422
    payload['no_personal_data_confirmed']=True
    proposed=client.post('/api/rentals/template-library/proposals',headers=HEADERS,json=payload).json()
    assert proposed['status']=='pending'
    assert client.post('/api/rentals/template-library/proposals',headers=HEADERS,json=payload).json()['id']==proposed['id']
    review='/api/rentals/template-library/proposals/'+proposed['id']+'/review'
    assert client.post(review,headers=HEADERS,json=dict(decision='publish',no_personal_data_confirmed=True)).status_code==403
    assert client.get('/api/rentals').json()['profile']['receipt_template']==original
    sign_in()
    library=client.get('/api/rentals/template-library').json()
    assert len(library['templates'])==3 and library['proposals']==[] and library['review_queue']==[]
    sign_in(['work-admin'])
    library=client.get('/api/rentals/template-library').json()
    assert library['can_review'] and any(x['id']==proposed['id'] for x in library['review_queue'])
    assert client.post(review,headers=HEADERS,json=dict(decision='publish')).status_code==422
    assert client.post(review,headers=HEADERS,json=dict(decision='publish',no_personal_data_confirmed=True)).status_code==200
    assert any(x['id']==proposed['id'] for x in client.get('/api/rentals/template-library').json()['templates'])
    assert client.post(review,headers=HEADERS,json=dict(decision='withdraw')).status_code==200
    assert not any(x['id']==proposed['id'] for x in client.get('/api/rentals/template-library').json()['templates'])


def test_profile_signature_is_personal_and_available_outside_rentals(rental_browser):
    client,sign_in,_=rental_browser
    owner=client.synthetic_owner_id
    image=signature()
    body=dict(content_base64=base64.b64encode(image).decode(),use_for_receipts=True)
    assert client.post('/api/profile/signature',json=body).status_code==403
    assert client.post('/api/profile/signature',headers=HEADERS,json=body).status_code==200
    saved=client.get('/api/profile/signature')
    assert saved.status_code==200 and saved.headers['cache-control']=='no-store'
    assert client.get('/profile').status_code==200
    sign_in(['work-hr'])
    assert client.get('/api/profile').status_code==200
    assert client.get('/api/profile/signature?user_id='+owner).status_code==404
    assert client.get('/api/rentals/template-library').status_code==403
    assert client.post('/api/profile/signature',headers=HEADERS,json=dict(body,user_id=owner)).status_code==422
    assert client.post('/api/profile/signature',headers=HEADERS,json=dict(body,content_base64=base64.b64encode(b'<svg/>').decode())).status_code==422
    blank=Image.new('RGB',(50,50),'white');buf=BytesIO();blank.save(buf,format='PNG')
    assert client.post('/api/profile/signature',headers=HEADERS,json=dict(body,content_base64=base64.b64encode(buf.getvalue()).decode())).status_code==422


def test_receipt_uses_issuer_signature_and_keeps_old_pdf_when_signature_changes(rental_browser):
    client,sign_in,_=rental_browser
    owner=client.synthetic_owner_id;prop=setup_rental(client)
    profiles=Profiles(PostgresSessions(os.environ['TEST_WORK_DATABASE_URL']))
    profiles.save(owner,signature('blue'),True)
    invite=client.post('/api/rentals/sharing/invitations',headers=HEADERS,json=dict(email='partner@example.test')).json()['id']
    member=sign_in(email='partner@example.test',verified=True)
    assert client.post('/api/rentals/invitations/'+invite+'/accept',headers=HEADERS).status_code==200
    profiles.save(member,signature('red'),True)
    shared={**HEADERS,'X-Rental-Workspace':owner}
    result=client.post('/api/rentals/properties/'+prop+'/receipts',headers=shared,json=dict(month='2024-01',paid_on='2024-01-05',payment_confirmed=True))
    identifier=result.json()['id'];url='/api/rentals/receipts/'+identifier+'/pdf'
    pdf=client.get(url,headers=shared)
    reader=PdfReader(BytesIO(pdf.content));assert len(reader.pages[0].images)==1
    assert 'Signature du bailleur' in reader.pages[0].extract_text()
    assert 'appartement-exemple-2024-01' in pdf.headers['content-disposition']
    with profiles.sessions.connect() as db:
        snapshot=db.execute('SELECT snapshot FROM work_rental_receipts WHERE id=%s',(identifier,)).fetchone()['snapshot']
    assert snapshot['signature_user_id']==member and snapshot['signature_kind']=='saved_image'
    profiles.delete(member)
    assert client.get(url,headers=shared).content==pdf.content
    # Do not borrow the workspace owner's signature when the issuing member has none.
    result=client.post('/api/rentals/properties/'+prop+'/receipts',headers=shared,json=dict(month='2024-02',paid_on='2024-02-05',payment_confirmed=True))
    second=client.get('/api/rentals/receipts/'+result.json()['id']+'/pdf',headers=shared)
    assert len(PdfReader(BytesIO(second.content)).pages[0].images)==0
    assert client.get('/api/profile/signature?user_id='+owner).status_code==404
