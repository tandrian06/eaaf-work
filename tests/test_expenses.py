"""Expense isolation, atomic files, cent totals, retry safety and verified sharing in CI PostgreSQL."""
import base64,csv,uuid
from io import BytesIO,StringIO
from datetime import timedelta
from test_rentals import rental_browser,HEADERS
from eaaf_work.rentals import today

def value(**changes):
    return dict(day='2024-01-03',amount_cents=2490,category='Groceries',merchant='Fiction market',paid_by='Personne exemple',note='',request_id=str(uuid.uuid4()),**changes)
def photo():
    from PIL import Image
    output=BytesIO();Image.new('RGB',(20,20),'white').save(output,format='PNG')
    return dict(name='ticket.png',content_base64=base64.b64encode(output.getvalue()).decode())

def test_expense_totals_document_retries_edits_export_and_removal(rental_browser):
    c,sign_in,_=rental_browser;sign_in([],email='owner@example.test',verified=True)
    assert c.get('/applications/expenses').status_code==200
    body=value(attachment=photo())
    assert c.post('/api/expenses/records',json=body).status_code==403
    r=c.post('/api/expenses/records',headers=HEADERS,json=body);assert r.status_code==200,r.text
    identifier=r.json()['id'];base='/api/expenses/records/'+identifier
    assert c.post('/api/expenses/records',headers=HEADERS,json=body).json()['id']==identifier
    conflict=dict(body,amount_cents=100);assert c.post('/api/expenses/records',headers=HEADERS,json=conflict).status_code==409
    summary=c.get('/api/expenses?month=2024-01').json()
    assert summary['total_cents']==2490 and summary['by_category']=={'Groceries':2490} and len(summary['expenses'])==1
    assert c.get('/api/expenses?month=2024-02').json()['total_cents']==0
    file=c.get(base+'/document');assert file.status_code==200 and file.content.startswith(b'\xff\xd8')
    assert file.headers['x-content-type-options']=='nosniff' and 'attachment;' in file.headers['content-disposition']
    edited=dict(body,amount_cents=1050,merchant='=SUM(A1:A2)',attachment=None,revision=0)
    assert c.put(base,headers=HEADERS,json=edited).status_code==200
    assert c.get(base+'/document').status_code==200
    assert c.put(base,headers=HEADERS,json=edited).status_code==409
    export=c.get('/api/expenses/export?month=2024-01');assert export.status_code==200
    rows=list(csv.reader(StringIO(export.content.decode('utf-8-sig'))));assert rows[1][1]=='10.50' and rows[1][3].startswith("'=")
    assert c.put(base,headers=HEADERS,json=dict(edited,revision=1,remove_attachment=True)).status_code==200
    assert c.get(base+'/document').status_code==404
    assert c.delete(base+'?revision=1',headers=HEADERS).status_code==409
    assert c.delete(base+'?revision=2',headers=HEADERS).status_code==204
    assert c.get('/api/expenses?month=2024-01').json()['total_cents']==0
    assert c.get(base+'/document').status_code==404

def test_expense_validation_is_atomic_and_unauthenticated_access_blocked(rental_browser):
    c,_,_=rental_browser
    for changes in [dict(amount_cents=0),dict(amount_cents=1.5),dict(day=(today()+timedelta(days=1)).isoformat()),dict(category=' '),dict(attachment={'name':'x.pdf','content_base64':'not base64'}),dict(attachment={'name':'x.svg','content_base64':base64.b64encode(b'<svg/>').decode()})]:
        body=value();body.update(changes);assert c.post('/api/expenses/records',headers=HEADERS,json=body).status_code==422
    assert c.get('/api/expenses?month=2024-01').json()['expenses']==[]
    assert c.get('/api/expenses?month=2024-13').status_code==422
    assert c.get('/api/expenses?month=2024-01',headers={'X-Expense-Workspace':'invalid'}).status_code==422
    c.cookies.clear()
    assert c.get('/api/expenses?month=2024-01').status_code==401
    assert c.get('/applications/expenses',follow_redirects=False).status_code==303

def test_expense_shared_workspace_and_documents_are_independent(rental_browser):
    c,sign_in,_=rental_browser;owner=sign_in([],email='owner@example.test',verified=True)
    r=c.post('/api/expenses/records',headers=HEADERS,json=value(attachment=photo()));identifier=r.json()['id']
    invite=c.post('/api/expenses/sharing/invitations',headers=HEADERS,json={'email':'partner@example.test'}).json()['id']
    sign_in([],email='partner@example.test',verified=False)
    assert c.post('/api/expenses/invitations/'+invite+'/accept',headers=HEADERS).status_code==403
    member=sign_in([],email='partner@example.test',verified=True)
    assert c.post('/api/expenses/invitations/'+invite+'/accept',headers=HEADERS).status_code==200
    shared={**HEADERS,'X-Expense-Workspace':owner}
    assert c.get('/api/expenses?month=2024-01').json()['total_cents']==0
    assert c.get('/api/expenses?month=2024-01',headers=shared).json()['total_cents']==2490
    assert c.get('/api/expenses/records/'+identifier+'/document',headers=shared).status_code==200
    assert c.put('/api/expenses/sharing',headers=shared,json={'name':'Changed'}).status_code==403
    assert c.get('/api/rentals',headers={'X-Rental-Workspace':owner}).status_code==403
    sign_in([],email='outsider@example.test',verified=True)
    assert c.get('/api/expenses?month=2024-01',headers=shared).status_code==404
    assert c.get('/api/expenses/records/'+identifier+'/document',headers=shared).status_code==404
    assert c.get('/api/expenses/export?month=2024-01',headers=shared).status_code==404
    # Return to the original owner subject via its saved test session profile.
    from eaaf_work.sessions import PostgresSessions
    import os
    with PostgresSessions(os.environ['TEST_WORK_DATABASE_URL']).connect() as db:
        subject=db.execute('SELECT subject FROM work_users WHERE id=%s',(owner,)).fetchone()['subject']
    sign_in([],email='owner@example.test',verified=True,existing_subject=subject)
    assert c.delete('/api/expenses/sharing/members/'+member,headers=HEADERS).status_code==204
    with PostgresSessions(os.environ['TEST_WORK_DATABASE_URL']).connect() as db:
        member_subject=db.execute('SELECT subject FROM work_users WHERE id=%s',(member,)).fetchone()['subject']
    sign_in([],email='partner@example.test',verified=True,existing_subject=member_subject)
    assert c.get('/api/expenses/records/'+identifier+'/document',headers=shared).status_code==404
