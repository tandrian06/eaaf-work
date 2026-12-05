"""Shared quick capture, explicit bought state, retries and membership in CI PostgreSQL."""
from uuid import uuid4
from test_rentals import rental_browser,HEADERS

def item(name='Toilet paper',request=None):return dict(name=name,request_id=request or str(uuid4()))
def test_quick_add_bought_buy_again_and_safe_retries(rental_browser):
    c,sign_in,_=rental_browser;sign_in(['work-marketing'])
    body=item();assert c.post('/api/groceries/items',json=body).status_code==403
    r=c.post('/api/groceries/items',headers=HEADERS,json=body);assert r.status_code==200,r.text
    first=r.json();base='/api/groceries/items/'+first['id']
    assert c.post('/api/groceries/items',headers=HEADERS,json=body).json()['id']==first['id']
    assert c.post('/api/groceries/items',headers=HEADERS,json=item('  TOILET   PAPER ')).json()['id']==first['id']
    assert len(c.get('/api/groceries').json()['items'])==1
    bought=c.put(base,headers=HEADERS,json={'bought':True,'revision':0});assert bought.status_code==200 and bought.json()['bought'] is True
    assert c.put(base,headers=HEADERS,json={'bought':False,'revision':0}).status_code==409
    # A network retry of the original add cannot undo a later purchase.
    assert c.post('/api/groceries/items',headers=HEADERS,json=body).json()['bought'] is True
    again=c.post('/api/groceries/items',headers=HEADERS,json=item('Toilet paper')).json();assert again['id']==first['id'] and again['bought'] is False
    assert c.post('/api/groceries/items',headers=HEADERS,json=item('Milk',body['request_id'])).status_code==409
    assert c.delete(base+'?revision=0',headers=HEADERS).status_code==409
    assert c.delete(base+'?revision='+str(again['revision']),headers=HEADERS).status_code==204
    assert c.get('/api/groceries').json()['items']==[]
    assert c.post('/api/groceries/items',headers=HEADERS,json=item()).json()['id']!=first['id']

def test_grocery_validation_and_access(rental_browser):
    c,sign_in,_=rental_browser;sign_in(['work-marketing'])
    for name in [' ','x'*151,'Milk\x00']:
        assert c.post('/api/groceries/items',headers=HEADERS,json=item(name)).status_code==422
    assert c.get('/api/groceries',headers={'X-Grocery-Workspace':'invalid'}).status_code==422
    sign_in(['work-hr']);assert c.get('/api/groceries').status_code==403
    c.cookies.clear();assert c.get('/api/groceries').status_code==401

def test_grocery_sharing_is_separate_and_revocation_applies(rental_browser):
    c,sign_in,_=rental_browser;owner=sign_in(['work-marketing'],email='owner@example.test',verified=True)
    product=c.post('/api/groceries/items',headers=HEADERS,json=item()).json()
    invite=c.post('/api/groceries/sharing/invitations',headers=HEADERS,json={'email':'partner@example.test'}).json()['id']
    sign_in(['work-marketing'],email='partner@example.test',verified=False)
    assert c.post('/api/groceries/invitations/'+invite+'/accept',headers=HEADERS).status_code==403
    member=sign_in(['work-marketing'],email='partner@example.test',verified=True)
    assert c.post('/api/groceries/invitations/'+invite+'/accept',headers=HEADERS).status_code==200
    shared={**HEADERS,'X-Grocery-Workspace':owner}
    assert c.get('/api/groceries').json()['items']==[]
    assert c.get('/api/groceries',headers=shared).json()['items'][0]['name']=='Toilet paper'
    assert c.put('/api/groceries/items/'+product['id'],headers=shared,json={'bought':True,'revision':0}).status_code==200
    assert c.post('/api/groceries/sharing/invitations',headers=shared,json={'email':'other@example.test'}).status_code==403
    assert c.get('/api/expenses?month=2024-01',headers={'X-Expense-Workspace':owner}).status_code==404
    import os
    from eaaf_work.sessions import PostgresSessions
    with PostgresSessions(os.environ['TEST_WORK_DATABASE_URL']).connect() as db:
        subject=db.execute('SELECT subject FROM work_users WHERE id=%s',(owner,)).fetchone()['subject']
        member_subject=db.execute('SELECT subject FROM work_users WHERE id=%s',(member,)).fetchone()['subject']
    sign_in(['work-marketing'],email='owner@example.test',verified=True,existing_subject=subject)
    assert c.delete('/api/groceries/sharing/members/'+member,headers=HEADERS).status_code==204
    sign_in(['work-marketing'],email='partner@example.test',verified=True,existing_subject=member_subject)
    assert c.get('/api/groceries',headers=shared).status_code==404
    assert c.put('/api/groceries/items/'+product['id'],headers=shared,json={'bought':False,'revision':1}).status_code==404
